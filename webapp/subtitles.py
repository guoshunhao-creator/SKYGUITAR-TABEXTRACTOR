"""视频配音（字幕）：英文语音识别 → 大模型翻译成中文 → 生成 srt 字幕文件。

原视频只读不改；字幕另存为单独的 .srt 文件。
- 语音识别：Groq Whisper（云端，免费额度，缺省）或 faster-whisper（本机离线）
- 翻译：Groq 上的大模型（OpenAI 兼容接口，免费额度）
- 密钥和模型写在项目根目录的 llm.local.json（不入 git），格式见 llm.example.json
"""

from __future__ import annotations

import json
import os
import re
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

DAILY_SKIP = 6 * 3600  # 当天额度用完、又不知道何时恢复时，暂停使用的时长
from typing import Any, Callable

ASR_ENGINES: dict[str, str] = {
    "groq": "Groq Whisper（推荐：云端识别，快、准，免费额度）",
    "local": "本机 faster-whisper（离线，较慢，需要另外安装）",
}
# 本机识别模型（.en 是只识别英文的版本，同样大小下更准）
LOCAL_MODELS: dict[str, str] = {
    "base.en": "base.en（最快，准确度一般，约 150MB）",
    "small.en": "small.en（速度和准确度均衡，约 500MB）",
    "medium.en": "medium.en（更准，较慢，约 1.5GB）",
    "large-v3": "large-v3（最准，最慢，约 3GB）",
}
DEFAULT_LOCAL_MODEL = "small.en"

# 字幕种类：值 -> (显示名, 文件名后缀)
SUB_MODES: dict[str, tuple[str, str]] = {
    "en": ("英文字幕", "en"),
    "zh": ("中文字幕", "zh"),
    "bi": ("中英双语字幕", "zh-en"),
}

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".m4v", ".webm", ".avi", ".flv", ".ts", ".wmv", ".mpg", ".mpeg"}
AUDIO_EXTS = {".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus"}
MEDIA_EXTS = VIDEO_EXTS | AUDIO_EXTS

DEFAULT_LLM = {
    "base_url": "https://api.groq.com/openai/v1",
    "api_key": "",
    # 依次尝试：前一个限流或出错时换下一个
    "models": [
        {"model": "openai/gpt-oss-120b", "extra_body": {"reasoning_effort": "low"}},
        {"model": "openai/gpt-oss-20b", "extra_body": {"reasoning_effort": "low"}},
        {"model": "qwen/qwen3.8-27b", "extra_body": {"reasoning_effort": "none"}, "max_tokens": 1000},
    ],
    "asr_model": "whisper-large-v3",
}

Log = Callable[[str], None]
Progress = Callable[[float], None]


class Cancelled(Exception):
    """用户点了“停止”。"""


class BatchTooBig(Exception):
    """换到的模型单次输出上限太小，这一批要拆小一点再发。"""

    def __init__(self, cap: int) -> None:
        super().__init__(cap)
        self.cap = cap


# ---------------------------------------------------------------- 配置与 HTTP


def load_llm_config(root: Path) -> dict:
    """读 llm.local.json；密钥也可以用环境变量 GROQ_API_KEY。"""
    cfg = json.loads(json.dumps(DEFAULT_LLM))
    path = Path(os.environ.get("GTE_LLM_CONFIG") or (root / "llm.local.json"))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items() if k in DEFAULT_LLM and v})
    except (OSError, ValueError):
        pass
    cfg["api_key"] = os.environ.get("GROQ_API_KEY") or cfg.get("api_key") or ""
    cfg["path"] = str(path)
    return cfg


def save_api_key(root: Path, key: str | None) -> None:
    """把 Groq API Key 写进 llm.local.json（key 为 None 或空时清除），其余配置保留；文件只有本人可读。"""
    path = Path(os.environ.get("GTE_LLM_CONFIG") or (root / "llm.local.json"))
    data: dict = {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        try:  # 第一次：以样例为模板
            data = json.loads((root / "llm.example.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {k: v for k, v in DEFAULT_LLM.items()}
    if not isinstance(data, dict):
        data = {}
    data["api_key"] = (key or "").strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def llm_status(cfg: dict) -> dict:
    key = cfg.get("api_key") or ""
    return {
        "configured": bool(key),
        "key_hint": f"{key[:4]}…{key[-4:]}" if len(key) > 12 else ("已设置" if key else ""),
        "key_from_env": bool(os.environ.get("GROQ_API_KEY")),
        "base_url": cfg.get("base_url"),
        "models": [m.get("model") for m in cfg.get("models") or []],
        "asr_model": cfg.get("asr_model"),
        "config_file": cfg.get("path"),
    }


def _ssl_ctx() -> ssl.SSLContext:
    # 从 python.org 安装的 Python 在 macOS 上可能没有根证书：有 certifi 就用它
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class ApiError(RuntimeError):
    def __init__(self, msg: str, status: int = 0, retry_after: float | None = None) -> None:
        super().__init__(msg)
        self.status = status
        self.retry_after = retry_after


def _dur(text: str | None) -> float | None:
    """解析 Groq 的时长写法：922ms、7.5s、1m2.5s、17h31m12s。"""
    if not text:
        return None
    m = re.fullmatch(r"\s*(?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)s)?(?:([\d.]+)ms)?\s*", text)
    if not m or not any(m.groups()):
        return None
    h, mi, sec, ms = (float(x) if x else 0.0 for x in m.groups())
    return h * 3600 + mi * 60 + sec + ms / 1000


# 每个模型最近一次返回的额度：tok_limit / tok_left / tok_reset_at（每分钟 token）、req_left / req_reset_at（每天请求数）
_quota: dict[str, dict] = {}


def _note_quota(model: str | None, headers) -> None:
    if not model or headers is None:
        return
    now = time.time()
    q = _quota.setdefault(model, {})
    try:
        if headers.get("x-ratelimit-limit-tokens"):
            q["tok_limit"] = int(headers["x-ratelimit-limit-tokens"])
        if headers.get("x-ratelimit-remaining-tokens"):
            q["tok_left"] = int(headers["x-ratelimit-remaining-tokens"])
            q["tok_reset_at"] = now + (_dur(headers.get("x-ratelimit-reset-tokens")) or 60)
        if headers.get("x-ratelimit-remaining-requests"):
            q["req_left"] = int(headers["x-ratelimit-remaining-requests"])
            q["req_reset_at"] = now + (_dur(headers.get("x-ratelimit-reset-requests")) or DAILY_SKIP)
    except (TypeError, ValueError):
        pass


def quota_text(model: str) -> str:
    q = _quota.get(model) or {}
    parts = []
    if "tok_left" in q:
        parts.append(f"本分钟还剩 {q['tok_left']} token")
    if "req_left" in q:
        parts.append(f"今天还能请求 {q['req_left']} 次")
    return "，".join(parts)


def _post(cfg: dict, path: str, body: bytes, content_type: str, timeout: float = 180, model: str | None = None) -> dict:
    if not cfg.get("api_key"):
        raise ApiError("没有设置 Groq API Key：请在右上角“设置”里填写后重试")
    req = urllib.request.Request(
        cfg["base_url"].rstrip("/") + path,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {cfg['api_key']}",
            "Content-Type": content_type,
            "User-Agent": "GuitarTabExtract",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx()) as resp:
            _note_quota(model, resp.headers)
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        _note_quota(model, exc.headers)
        text = exc.read().decode("utf-8", "replace")[:500]
        try:
            text = json.loads(text).get("error", {}).get("message") or text
        except (ValueError, AttributeError):
            pass
        ra = exc.headers.get("retry-after")
        try:
            ra_s = float(ra) if ra else None
        except ValueError:
            ra_s = None
        if exc.code == 401:
            raise ApiError(f"Groq API Key 无效（401），请在“设置”里重新填写：{text}", 401) from exc
        raise ApiError(f"Groq 接口出错（{exc.code}）：{text}", exc.code, ra_s) from exc
    except urllib.error.URLError as exc:
        raise ApiError(f"连不上 Groq（{cfg['base_url']}），请检查网络 / 代理：{exc.reason}") from exc
    except TimeoutError as exc:
        raise ApiError("Groq 接口响应超时") from exc


# 各模型的冷却：Groq 的免费额度按模型分别计算，一个被限流时先换别的，冷却结束再用回来
_cooldown: dict[str, float] = {}  # 模型 -> 每分钟额度恢复的时间
_daily_out: dict[str, float] = {}  # 模型 -> 当天额度恢复的时间


def _retry_seconds(exc: ApiError) -> float:
    """限流时要等多久：优先用 retry-after 头，其次解析“Please try again in 1m2.5s”。"""
    if exc.retry_after:
        return exc.retry_after
    m = re.search(r"try again in\s+(?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?", str(exc))
    if m and any(m.groups()):
        h, mi, sec = (float(x) if x else 0.0 for x in m.groups())
        return h * 3600 + mi * 60 + sec
    return 20.0


def _is_daily(exc: ApiError) -> bool:
    low = str(exc).lower()
    return "per day" in low or "(tpd)" in low or "(rpd)" in low or "(ash)" in low or "(asd)" in low


def _ok_today(name: str, now: float) -> bool:
    return _daily_out.get(name, 0) <= now


def _usable(cfg: dict) -> list[dict]:
    now = time.time()
    return [m for m in cfg.get("models") or [] if _ok_today(m["model"], now) and _cooldown.get(m["model"], 0) <= now]


def next_model(cfg: dict) -> dict | None:
    usable = _usable(cfg)
    return usable[0] if usable else None


def _daily_until(name: str) -> float:
    q = _quota.get(name) or {}
    return q.get("req_reset_at") or time.time() + DAILY_SKIP


def _fmt_wait(sec: float) -> str:
    sec = max(1, int(sec))
    return f"{sec // 3600} 小时 {sec // 60 % 60} 分钟" if sec >= 3600 else (f"{sec // 60} 分 {sec % 60} 秒" if sec >= 60 else f"{sec} 秒")


def chat(
    cfg: dict, system: str, user: str, log: Log, cancelled: Callable[[], bool], max_tokens: int = 4000,
    need_tokens: int = 0, shrinkable: bool = False, label: str = "", out_tokens: int | None = None,
) -> str:
    """按 cfg["models"] 的顺序找一个当前额度够用的模型，返回回复文本。

    need_tokens：这次请求预计用掉的 token（输入 + max_tokens）。上次返回的剩余额度不够时，先不发、换下一个模型，
    额度恢复后再用回来；所有模型都不够时，等最早恢复的那个。被限流（429）的模型同样处理。
    shrinkable：模型的单次输出上限（llm.local.json 里的 max_tokens）比这次需要的小时，抛 BatchTooBig 让调用方拆小。
    out_tokens：预计的正文输出 token；给了时 max_tokens 按所选模型重新算（加上该模型的思考余量）。
    """
    models = cfg.get("models") or []
    if not models:
        raise RuntimeError("llm.local.json 里没有配置翻译模型（models）")
    errors: dict[str, str] = {}
    while True:
        if cancelled():
            raise Cancelled()
        usable = _usable(cfg)
        if not usable:
            now = time.time()
            waiting = [(_cooldown[m["model"]], m["model"]) for m in models
                       if _ok_today(m["model"], now) and _cooldown.get(m["model"], 0) > now]
            if not waiting:
                soonest = min(_daily_out.get(m["model"], now) for m in models)
                raise RuntimeError(
                    f"所有翻译模型今天的免费额度都用完了（约 {_fmt_wait(soonest - now)}后恢复）。"
                    "已完成的部分已保存，到时再点“生成字幕”会接着翻译。"
                    + (f"（最后的错误：{list(errors.values())[-1]}）" if errors else "")
                )
            until, name = min(waiting)
            log(f"所有翻译模型这一分钟的额度都不够，{_fmt_wait(until - now)}后用 {name} 继续……")
            while time.time() < until:
                if cancelled():
                    raise Cancelled()
                time.sleep(0.5)
            continue
        m = usable[0]
        name = m["model"]
        cap = int(m.get("max_tokens") or 0)
        want = out_tokens + _slack(m) if out_tokens is not None else max_tokens
        if shrinkable and cap and want > cap:
            raise BatchTooBig(cap - _slack(m))
        if out_tokens is not None and need_tokens:
            need_tokens = need_tokens - max_tokens + want
        # 上次返回的额度：今天的请求次数用完了，或这一分钟剩的 token 不够这次用
        q = _quota.get(name) or {}
        now = time.time()
        if q.get("req_left") == 0 and q.get("req_reset_at", 0) > now:
            _daily_out[name] = q["req_reset_at"]
            log(f"{name} 今天的请求次数用完了（约 {_fmt_wait(q['req_reset_at'] - now)}后恢复），换下一个模型……")
            continue
        if need_tokens and q.get("tok_left") is not None and q["tok_left"] < need_tokens and q.get("tok_reset_at", 0) > now:
            _cooldown[name] = q["tok_reset_at"] + 0.5
            q.pop("tok_left", None)  # 恢复后按新的返回值再算
            continue
        body = {
            "model": name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.2,
            # 不写时 Groq 按较大的值预占“每分钟输出 token”额度，免费额度小的模型会直接拒绝
            "max_tokens": min(want, cap) if cap else want,
            **(m.get("extra_body") or {}),
        }
        try:
            data = _post(cfg, "/chat/completions", json.dumps(body).encode(), "application/json", model=name)
            used = (data.get("usage") or {}).get("total_tokens")
            info = "，".join(x for x in (f"用了 {used} token" if used else "", quota_text(name)) if x)
            log(f"{name}：{label or '请求'}完成" + (f"（{info}）" if info else ""))
            return data["choices"][0]["message"].get("content") or ""
        except ApiError as exc:
            if exc.status == 401 or not exc.status and "API Key" in str(exc):
                raise
            errors[name] = str(exc)
            nxt = next((x["model"] for x in usable[1:]), None)
            then = f"换 {nxt} 继续" if nxt else "等它恢复"
            if exc.status == 429 and _is_daily(exc):
                _daily_out[name] = _daily_until(name)
                log(f"{name} 今天的免费额度用完了（约 {_fmt_wait(_daily_out[name] - time.time())}后恢复），{then}……")
            elif exc.status == 429 and "request too large" in str(exc).lower():
                # 一次请求就超过这个模型每分钟的额度：这一批对它太大，先跳过它
                _cooldown[name] = time.time() + 60
                log(f"{name} 每分钟额度装不下这么大的一批，{then}……")
            elif exc.status == 429:
                wait = min(_retry_seconds(exc), 3600)
                _cooldown[name] = time.time() + wait
                log(f"{name} 被限流（约 {wait:.0f} 秒后恢复），{then}……")
            elif exc.status in (500, 502, 503, 504) or not exc.status:
                _cooldown[name] = time.time() + 15
                log(f"{name} 暂时出错（{exc}），{then}……")
            else:
                _cooldown[name] = time.time() + 300
                log(f"{name} 不可用（{exc}），{then}……")


# ---------------------------------------------------------------- 语音识别


def _ffmpeg_chunks(ffmpeg: str, src: Path, out_dir: Path, seconds: int = 600) -> list[Path]:
    """抽出音轨，压成 16kHz 单声道 mp3，按 10 分钟切段（Groq 单个文件上限 25MB）。"""
    cmd = [
        ffmpeg, "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
        "-c:a", "libmp3lame", "-b:a", "48k", "-f", "segment", "-segment_time", str(seconds),
        "-reset_timestamps", "1", str(out_dir / "part_%03d.mp3"),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"抽取音轨失败（视频可能没有声音）：{r.stderr.strip()[-400:]}")
    parts = sorted(out_dir.glob("part_*.mp3"))
    if not parts:
        raise RuntimeError("抽取音轨失败：没有得到音频")
    return parts


def _probe_duration(ffprobe: str | None, path: Path) -> float:
    if not ffprobe:
        return 0.0
    r = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True,
    )
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _multipart(fields: list[tuple[str, str]], file_field: str, file_path: Path) -> tuple[bytes, str]:
    boundary = "----gte" + uuid.uuid4().hex
    out = bytearray()
    for k, v in fields:
        out += f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    out += (
        f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{file_path.name}"\r\n'
        "Content-Type: audio/mpeg\r\n\r\n"
    ).encode()
    out += file_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


def _punct_words(seg_text: str, words: list[tuple[float, float, str]]) -> list[tuple[float, float, str]] | None:
    """Groq 返回的词不带标点：用这一段的文字把标点补回去（词数对不上时返回 None）。"""
    tokens: list[str] = []
    for t in seg_text.split():
        if tokens and not re.search(r"\w", t):  # 单独的标点并到前一个词
            tokens[-1] += t
        else:
            tokens.append(t)
    words = [w for w in words if re.search(r"\w", w[2])]
    if not words or len(tokens) != len(words):
        return None
    return [(s, e, " " + t) for (s, e, _), t in zip(words, tokens)]


def _split_by_text(start: float, end: float, text: str, max_chars: int = 84) -> list[dict]:
    """没有逐词时间时：按标点切开，时间按字数比例分配。"""
    text = text.strip()
    if len(text) <= max_chars:
        return [{"start": start, "end": end, "en": text}]
    pieces = [p.strip() for p in re.split(r"(?<=[.?!,;])\s+", text) if p.strip()]
    merged: list[str] = []
    for p in pieces:
        if merged and len(merged[-1]) + 1 + len(p) <= max_chars:
            merged[-1] += " " + p
        else:
            merged.append(p)
    total = sum(len(p) for p in merged) or 1
    out, t = [], start
    for p in merged:
        d = (end - start) * len(p) / total
        out.append({"start": t, "end": t + d, "en": p})
        t += d
    return out


def _asr_request(cfg: dict, part: Path, log: Log, cancelled: Callable[[], bool]) -> dict:
    """识别一段音频：主模型被限流时换 whisper-large-v3-turbo（额度分开算），都被限流时等最早恢复的那个。"""
    main = cfg.get("asr_model") or "whisper-large-v3"
    names = [main] + [x for x in ("whisper-large-v3", "whisper-large-v3-turbo") if x != main]
    for _ in range(8):
        now = time.time()
        usable = [n for n in names if _ok_today(n, now) and _cooldown.get(n, 0) <= now]
        if not usable:
            waiting = [(_cooldown[n], n) for n in names if _ok_today(n, now) and _cooldown.get(n, 0) > now]
            if not waiting:
                raise RuntimeError("Groq 语音识别今天的免费额度用完了。可以明天再试，或在“设置”里改用本机识别。")
            until, name = min(waiting)
            log(f"语音识别被限流，{max(1, until - now):.0f} 秒后用 {name} 继续……")
            while time.time() < until:
                if cancelled():
                    raise Cancelled()
                time.sleep(0.5)
            continue
        name = usable[0]
        fields = [
            ("model", name), ("language", "en"), ("response_format", "verbose_json"), ("temperature", "0"),
            ("timestamp_granularities[]", "word"), ("timestamp_granularities[]", "segment"),
        ]
        body, ctype = _multipart(fields, "file", part)
        try:
            return _post(cfg, "/audio/transcriptions", body, ctype, timeout=300, model=name)
        except ApiError as exc:
            if exc.status == 429:
                if _is_daily(exc):
                    _daily_out[name] = _daily_until(name)
                    log(f"{name} 今天的免费额度用完了，换下一个……")
                else:
                    _cooldown[name] = time.time() + min(_retry_seconds(exc), 3600)
                    log(f"{name} 被限流，换下一个……")
            elif exc.status in (500, 502, 503, 504) or not exc.status and "API Key" not in str(exc):
                _cooldown[name] = time.time() + 10
                log(f"{name} 暂时出错（{exc}），稍后重试……")
            else:
                raise
    raise RuntimeError("Groq 语音识别多次失败，请稍后再试")


def transcribe_groq(
    cfg: dict, ffmpeg: str, ffprobe: str | None, src: Path, log: Log, progress: Progress, cancelled: Callable[[], bool],
) -> list[dict]:
    with tempfile.TemporaryDirectory(prefix="gte_asr_") as tmp:
        log("正在抽取音轨……")
        parts = _ffmpeg_chunks(ffmpeg, src, Path(tmp))
        cues: list[dict] = []
        offset = 0.0
        for n, part in enumerate(parts, 1):
            if cancelled():
                raise Cancelled()
            log(f"正在识别英文语音（Groq {cfg.get('asr_model')}）：第 {n} / {len(parts)} 段")
            data = _asr_request(cfg, part, log, cancelled)
            words = [(float(w["start"]) + offset, float(w["end"]) + offset, w["word"]) for w in data.get("words") or []]
            for seg in data.get("segments") or []:
                s, e = float(seg["start"]) + offset, float(seg["end"]) + offset
                text = (seg.get("text") or "").strip()
                # 纯音乐段落 Whisper 常会凭空输出“Thank you.”之类的短句：没把握是人声的短句丢掉
                if not re.search(r"[A-Za-z0-9]", text) or seg.get("no_speech_prob", 0) > 0.6 and len(text) < 40:
                    continue
                inside = [w for w in words if w[0] >= s - 0.05 and w[1] <= e + 0.05]
                pw = _punct_words(text, inside) if inside else None
                cues.extend(split_words(pw) if pw else _split_by_text(s, e, text))
            offset += float(data.get("duration") or 0) or _probe_duration(ffprobe, part) or 600
            progress(n / len(parts))
    if not cues:
        raise RuntimeError("没有识别到英文语音（视频可能没有人声，或不是英文）")
    return cues


def transcribe_local(path: Path, model_name: str, log: Log, progress: Progress, cancelled: Callable[[], bool]) -> list[dict]:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "没有安装本机语音识别组件 faster-whisper：在项目目录执行 .venv/bin/pip install faster-whisper 后重启服务；"
            "或在“设置”里把语音识别改成 Groq Whisper"
        ) from exc
    log(f"加载本机语音识别模型 {model_name}（第一次使用要先下载，请耐心等待）……")
    try:
        model = WhisperModel(model_name, device="auto", compute_type="int8")
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            f"加载语音识别模型失败：{exc}\n下载模型时网络不通的话，可以设置镜像后重启服务：export HF_ENDPOINT=https://hf-mirror.com"
        ) from exc
    log("正在识别英文语音……")
    segments, info = model.transcribe(
        str(path), language="en", vad_filter=True, word_timestamps=True, beam_size=5, condition_on_previous_text=False,
    )
    duration = float(getattr(info, "duration", 0) or 0)
    cues: list[dict] = []
    for seg in segments:
        if cancelled():
            raise Cancelled()
        words = [(float(w.start), float(w.end), w.word) for w in (seg.words or []) if w.word.strip()]
        if words:
            cues.extend(split_words(words))
        elif seg.text.strip():
            cues.extend(_split_by_text(float(seg.start), float(seg.end), seg.text))
        if duration:
            progress(min(1.0, float(seg.end) / duration))
            log(f"正在识别英文语音：{fmt_clock(seg.end)} / {fmt_clock(duration)}")
    if not cues:
        raise RuntimeError("没有识别到英文语音（视频可能没有人声，或不是英文）")
    return cues


def split_words(words: list[tuple[float, float, str]], max_chars: int = 84, max_dur: float = 7.0, gap: float = 0.9) -> list[dict]:
    """把一段话按词的时间切成适合字幕显示的短句：句末标点、停顿、过长时断开。词要带前导空格。"""
    out: list[dict] = []
    cur: list[tuple[float, float, str]] = []

    def text_of(ws) -> str:
        return "".join(w[2] for w in ws).strip()

    def flush() -> None:
        if cur:
            out.append({"start": cur[0][0], "end": cur[-1][1], "en": text_of(cur)})
            cur.clear()

    for w in words:
        if cur and (w[0] - cur[-1][1] > gap or len(text_of(cur + [w])) > max_chars or w[1] - cur[0][0] > max_dur):
            # 过长时尽量在最后一个逗号处断开
            cut = next((j for j in range(len(cur) - 1, 0, -1) if re.search(r"[,;:]$", cur[j][2].strip())), None)
            if cut is not None and w[0] - cur[-1][1] <= gap and len(text_of(cur[: cut + 1])) >= 20:
                rest = cur[cut + 1 :]
                del cur[cut + 1 :]
                flush()
                cur.extend(rest)
            else:
                flush()
        cur.append(w)
        if re.search(r"[.?!]$", w[2].strip()) and len(text_of(cur)) >= 12:
            flush()
    flush()
    return out


# ---------------------------------------------------------------- 翻译

TRANSLATE_SYSTEM = """你是专业的视频字幕翻译。把编号的英文句子逐句翻译成简体中文。
要求：
- 口语化、简洁自然，适合字幕阅读；不要逐词硬译，也不要添加原文没有的内容。
- 每个编号单独翻译成一句，编号必须与输入完全一致，不得合并、拆分或遗漏编号；句子不完整时也照样翻译这一部分。
- 译文里正常使用中文标点（，。？！），程序会按标点把长句断成几行字幕。
- 人名、品牌、曲名等专有名词可保留英文；音乐、吉他术语用中文通用说法。
- 只输出一个 JSON 对象，键是编号（字符串），值是译文，例如 {"1": "……", "2": "……"}；不要输出任何其他文字。"""


def _parse_json_obj(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("返回的不是 JSON")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("返回的不是 JSON 对象")
    return data


# ---- 按句子分组：字幕条常把一句话拆成几条，合成整句再翻译，译文更通顺、条数也更少

_SENT_END = re.compile(r"[.?!…][\"'”’)\]]*$")


def group_sentences(cues: list[dict], max_chars: int = 320, max_cues: int = 6, gap: float = 1.5) -> list[list[int]]:
    """返回句子列表，每个句子是若干相邻字幕条的下标：遇到句末标点、较长停顿、过长时断开。"""
    groups: list[list[int]] = []
    cur: list[int] = []
    for i, c in enumerate(cues):
        if cur and (
            c["start"] - cues[cur[-1]]["end"] > gap
            or len(cur) >= max_cues
            or sum(len(cues[j]["en"]) for j in cur) + len(c["en"]) > max_chars
        ):
            groups.append(cur)
            cur = []
        cur.append(i)
        if _SENT_END.search(c["en"].strip()):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups


# ---- token 估算（偏保守）：英文约 4 字符 1 token；中文译文约为英文字符数的 0.45 倍 token
SYS_TOKENS = 500
REASON_SLACK = 600  # 会“思考”的模型（gpt-oss）的 reasoning 和 JSON 外壳的余量


def _slack(m: dict | None) -> int:
    """不思考的模型（reasoning_effort 为 none，如 qwen）只留 JSON 外壳的余量。"""
    if m and (m.get("extra_body") or {}).get("reasoning_effort") == "none":
        return 150
    return REASON_SLACK


def _est_in(text: str) -> int:
    return len(text) // 4 + 8


def _est_out(text: str) -> int:
    return int(len(text) * 0.45) + 10


def _pack(sentences: list[str], budget: int, out_cap: int | None, max_n: int = 150, slack: int = REASON_SLACK) -> int:
    """从头开始，最多能放几句：输入 + 输出不超过每分钟额度 budget，正文输出不超过 out_cap。"""
    tot_in, tot_out, n = SYS_TOKENS, slack, 0
    for t in sentences[:max_n]:
        i, o = _est_in(t), _est_out(t)
        if n and (tot_in + tot_out + i + o > budget or out_cap and tot_out - slack + o > out_cap):
            break
        tot_in, tot_out, n = tot_in + i, tot_out + o, n + 1
    return max(1, n)


def _need(sentences: list[str]) -> tuple[int, int, int]:
    """(正文输出估算, 按默认余量的 max_tokens, 预计总 token)"""
    body = sum(_est_out(t) for t in sentences)
    out = REASON_SLACK + body
    return body, out, SYS_TOKENS + sum(_est_in(t) for t in sentences) + out


def translate_batch(
    cfg: dict, lines: list[str], context: list[str], title: str, log: Log, cancelled, shrinkable: bool = False,
    label: str = "",
) -> list[str | None]:
    payload = {
        "video_title": title,
        "previous_sentences": context,
        "sentences": {str(i + 1): t for i, t in enumerate(lines)},
    }
    user = "请逐句翻译 sentences 里的每一句（previous_sentences 是前文，只用来理解语境，不要翻译）：\n" + json.dumps(payload, ensure_ascii=False)
    body, max_tokens, need = _need(lines)
    data = _parse_json_obj(chat(
        cfg, TRANSLATE_SYSTEM, user, log, cancelled, max_tokens=max_tokens, need_tokens=need,
        shrinkable=shrinkable and len(lines) > 1, label=label, out_tokens=body,
    ))
    out: list[str | None] = []
    for i in range(len(lines)):
        v = data.get(str(i + 1))
        out.append(v.strip() if isinstance(v, str) and v.strip() else None)
    return out


# ---- 不用 LLM 的对齐：把一句中文按对应几条英文字幕的长度比例切开，尽量在标点处断开

_ZH_PUNCT = "，。！？；：、,.!?;:…"
_TRIM_END = "，。、；：,;:"  # 字幕行末一般不留逗号、句号


_NO_BREAK = re.compile(r"《[^》]{0,40}》|[A-Za-z0-9][A-Za-z0-9 '’\-.&/+#]*[A-Za-z0-9#+]")


# 没有标点时，次选的断开位置：助词之后，或连词、介词之前（不做分词，只是避免把词切成两半）
_AFTER = set("的了着过吗呢吧啊呀嘛")
_BEFORE = ("如果", "但是", "可是", "然后", "接着", "而且", "所以", "因为", "或者", "还是", "就是", "只要", "不过",
           "有没有", "是不是", "能不能", "这样", "那样", "这个", "那个", "我们", "你们", "他们", "一下", "就", "再", "还", "也",
           "并", "而", "和", "跟", "把", "让", "在", "从", "到", "给", "对", "用", "往", "向", "别", "要", "会", "可以")


def _soft_break(zh: str, pos: int) -> bool:
    return zh[pos - 1] in _AFTER or zh.startswith(_BEFORE, pos)


def _breakable(zh: str) -> list[bool]:
    """ok[p] 为 True 表示可以在第 p 个字符前断开（不在英文短语、数字、《》书名中间）。"""
    ok = [True] * (len(zh) + 1)
    for m in _NO_BREAK.finditer(zh):
        for p in range(m.start() + 1, m.end()):
            ok[p] = False
    return ok


def split_zh(zh: str, weights: list[int]) -> list[str | None]:
    """返回与 weights 等长的列表；None 表示这一条太短分不到字，显示时与前一条合并。"""
    zh = zh.strip()
    n = len(weights)
    if n == 1:
        return [zh.rstrip(_TRIM_END) or zh]
    L = len(zh)
    if L < 4 * n:  # 太短，不切
        return [zh.rstrip(_TRIM_END) or zh] + [None] * (n - 1)
    total = sum(max(1, w) for w in weights)
    ok = _breakable(zh)
    cuts: list[int] = []
    prev, acc = 0, 0
    for k, w in enumerate(weights[:-1]):
        acc += max(1, w)
        target = round(L * acc / total)
        window = max(2, int(L / n * 0.45))
        best = None
        for d in range(window + 1):
            for pos in (target + d, target - d):
                if prev < pos < L and zh[pos - 1] in _ZH_PUNCT and ok[pos]:
                    best = pos
                    break
            if best is not None:
                break
        remaining = n - k - 1  # 后面至少还要留给几条
        lo, hi = prev + 1, L - remaining
        if best is None:
            # 没有合适的标点：先找附近助词之后 / 连词之前的位置，再退到离比例位置最近、不在英文短语 / 书名中间的位置
            soft = [p for p in range(max(lo, target - window), min(hi, target + window) + 1) if ok[p] and _soft_break(zh, p)]
            cand = soft or [p for p in range(lo, hi + 1) if ok[p]] or [min(max(target, lo), hi)]
            best = min(cand, key=lambda p: abs(p - target))
        best = max(lo, min(best, hi))
        cuts.append(best)
        prev = best
    pieces: list[str | None] = []
    for a, b in zip([0] + cuts, cuts + [L]):
        t = zh[a:b].strip().lstrip(_TRIM_END).strip()
        t = t.rstrip(_TRIM_END).strip() if len(t) > 1 else t
        pieces.append(t or None)
    if pieces[0] is None:
        pieces[0] = next((p for p in pieces if p), zh)
    return pieces


def apply_zh(cues: list[dict], group: list[int], zh: str) -> None:
    for i, piece in zip(group, split_zh(zh, [len(cues[j]["en"]) for j in group])):
        cues[i].pop("zh_merge", None)
        if piece:
            cues[i]["zh"] = piece
        else:
            cues[i].pop("zh", None)
            cues[i]["zh_merge"] = True


def is_translated(c: dict) -> bool:
    return bool(c.get("zh") or c.get("zh_merge"))


def translate(
    cues: list[dict], cfg: dict, title: str, log: Log, progress: Progress, cancelled: Callable[[], bool],
    save: Callable[[], None],
) -> None:
    """把还没翻译的句子翻译成中文，再按比例切回各条字幕（写入 cue["zh"] / cue["zh_merge"]），每批完成后 save()。"""
    groups = [g for g in group_sentences(cues) if not all(is_translated(cues[i]) for i in g)]
    if not groups:
        return
    sents = [" ".join(cues[i]["en"].strip() for i in g) for g in groups]
    log(f"开始翻译：{sum(len(g) for g in groups)} 条字幕合并成 {len(groups)} 句，按每分钟额度分批")
    pos, batch_no = 0, 0
    while pos < len(groups):
        if cancelled():
            raise Cancelled()
        m = next_model(cfg)
        q = _quota.get(m["model"]) if m else None
        budget = int(((q or {}).get("tok_limit") or 8000) * 0.8)
        cap = int(m.get("max_tokens") or 0) if m else 0
        n = _pack(sents[pos:], budget, (cap - _slack(m)) if cap else None, slack=_slack(m))
        idx = list(range(pos, pos + n))
        ctx = sents[max(0, pos - 2) : pos]
        batch_no += 1
        result: dict[int, str] = {}
        tries = 0
        while tries < 2:
            todo = [k for k in idx if k not in result]
            try:
                out = translate_batch(
                    cfg, [sents[k] for k in todo], ctx, title, log, cancelled, shrinkable=True,
                    label=f"第 {batch_no} 批 {len(todo)} 句",
                )
                tries += 1
                for k, zh in zip(todo, out):
                    if zh:
                        result[k] = zh
                if len(result) == len(idx):
                    break
                log(f"这一批有 {len(idx) - len(result)} 句没有译文，补译一次……")
            except BatchTooBig as exc:  # 换到了单次输出上限小的模型：按它的上限重新装这一批（不算一次尝试）
                n = _pack(sents[pos:], budget, exc.cap, slack=_slack(next_model(cfg)))
                idx = [k for k in range(pos, pos + n)]
                result = {k: v for k, v in result.items() if k in idx}
                log(f"换到单次输出上限较小的模型，这一批改为 {n} 句")
            except ValueError as exc:
                tries += 1
                log(f"这一批返回格式不对（{exc}），重试一次……")
        for k, zh in result.items():
            apply_zh(cues, groups[k], zh)
        missing = len(idx) - len(result)
        if missing:
            log(f"警告：有 {missing} 句没有译文，中文字幕里先显示英文；再点一次“生成字幕”会补译")
        pos += len(idx)
        save()
        progress(pos / len(groups))
        log(f"已翻译 {pos} / {len(groups)} 句")


# ---------------------------------------------------------------- 字幕文件


def fmt_clock(sec: float) -> str:
    sec = int(sec or 0)
    return f"{sec // 3600}:{sec // 60 % 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


def _ts(sec: float, sep: str = ",") -> str:
    ms = max(0, int(round(sec * 1000)))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{sep}{ms % 1000:03d}"


def to_srt(cues: list[dict], mode: str) -> str:
    """mode：en / zh / bi。中文字幕里标了 zh_merge 的条（一句太短没分到字）并到前一条，延长显示时间。"""
    items: list[list] = []  # [start, end, text]
    last_zh = ""
    for c in cues:
        if c.get("zh"):
            last_zh = c["zh"]
        if mode == "zh" and c.get("zh_merge") and items:
            items[-1][1] = c["end"]
            continue
        if mode == "en":
            text = c["en"]
        elif mode == "zh":
            text = c.get("zh") or c["en"]
        else:
            zh = c.get("zh") or (last_zh if c.get("zh_merge") else "")
            text = f"{zh}\n{c['en']}" if zh else c["en"]
        items.append([c["start"], c["end"], text])
    blocks = []
    for n, (st, en, text) in enumerate(items, 1):
        blocks.append(f"{n}\n{_ts(st)} --> {_ts(max(en, st + 0.3))}\n{text}\n")
    return "\n".join(blocks)


def srt_to_vtt(srt: str) -> str:
    body = re.sub(r"(\d\d:\d\d:\d\d),(\d{3})", r"\1.\2", srt.replace("\r\n", "\n"))
    return "WEBVTT\n\n" + body
