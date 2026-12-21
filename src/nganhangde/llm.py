"""Các mô hình AI dùng để sinh câu hỏi / biến thể / lý thuyết: Claude, Gemini, DeepSeek.

Mỗi hãng bật khi máy chủ có khoá API của hãng đó (biến môi trường). Danh sách mô hình của Gemini và DeepSeek
đổi được bằng biến môi trường (các mã cách nhau bằng dấu phẩy), vì các hãng đổi tên mô hình khá thường xuyên.
Lần sinh lưu mã mô hình; hãng được suy ra từ mã đó (gemini-... là Gemini, deepseek-... là DeepSeek, còn lại Claude).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

DEFAULT_CLAUDE = "claude-opus-5-5"
DEFAULT_GEMINI = "gemini-3.1-pro-preview,gemini-3.6-flash"
DEFAULT_DEEPSEEK = "deepseek-v4-pro,deepseek-flash"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
TIMEOUT = 900  # giây; một lần sinh có thể dài

PROVIDERS = {"claude": "Claude", "gemini": "Gemini", "deepseek": "DeepSeek"}
KEY_ENV = {"claude": ("ANTHROPIC_API_KEY",), "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"), "deepseek": ("DEEPSEEK_API_KEY",)}
MODELS_ENV = {"claude": "NHD_CLAUDE_MODELS", "gemini": "NHD_GEMINI_MODELS", "deepseek": "NHD_DEEPSEEK_MODELS"}
MODELS_DEFAULT = {"claude": DEFAULT_CLAUDE, "gemini": DEFAULT_GEMINI, "deepseek": DEFAULT_DEEPSEEK}

# Cấu hình nhập ở trang Cài đặt (bảng ai_config), ưu tiên hơn biến môi trường:
# "key:<hãng>" khoá API, "models:<hãng>" danh sách mô hình, "default" mô hình mặc định.
CONFIG: dict[str, str] = {}


def clean_key(key: str) -> str:
    """Bỏ khoảng trắng và ký tự ẩn hay dính khi chép khoá (zero-width, BOM, xuống dòng)."""
    return "".join(c for c in key if c.isascii() and c.isprintable() and not c.isspace())


def load_config(values: dict[str, str]) -> None:
    CONFIG.clear()
    CONFIG.update({k: v for k, v in values.items() if v})


def api_key(provider: str) -> str:
    """Khoá API của hãng: nhập trên web trước, không có thì lấy biến môi trường."""
    if CONFIG.get(f"key:{provider}"):
        return clean_key(CONFIG[f"key:{provider}"])
    return clean_key(next((os.environ[e] for e in KEY_ENV[provider] if os.environ.get(e)), ""))


def key_source(provider: str) -> str | None:
    if CONFIG.get(f"key:{provider}"):
        return "web"
    if any(os.environ.get(e) for e in KEY_ENV[provider]) or (
            provider == "claude" and os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        return "env"
    return None


def model_ids(provider: str) -> list[str]:
    raw = CONFIG.get(f"models:{provider}") or os.environ.get(MODELS_ENV[provider]) or MODELS_DEFAULT[provider]
    return _split(raw)


def configured_default() -> str:
    return CONFIG.get("default") or os.environ.get("NHD_MODEL") or DEFAULT_CLAUDE


class LLMError(Exception):
    """Lỗi gọi mô hình, thông báo tiếng Việt cho người dùng."""


@dataclass
class Model:
    id: str
    provider: str

    @property
    def label(self) -> str:
        return f"{PROVIDERS[self.provider]} · {self.id}"


def provider_of(model: str) -> str:
    m = model.lower()
    if m.startswith("gemini") or m.startswith("models/gemini"):
        return "gemini"
    if m.startswith("deepseek"):
        return "deepseek"
    return "claude"


def _split(v: str) -> list[str]:
    return [x.strip() for x in v.split(",") if x.strip()]


def has_key(provider: str) -> bool:
    if provider == "claude":
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False
    return key_source(provider) is not None


def all_models() -> list[Model]:
    """Mọi mô hình đã cấu hình, theo thứ tự Claude, Gemini, DeepSeek (kể cả hãng chưa có khoá)."""
    out = [Model(m, p) for p in PROVIDERS for m in model_ids(p)]
    want = configured_default()
    if want not in [m.id for m in out]:
        out.insert(0, Model(want, provider_of(want)))
    return out


def available_models() -> list[Model]:
    return [m for m in all_models() if has_key(m.provider)]


def default_model() -> str:
    """NHD_MODEL nếu hãng của nó có khoá, không thì mô hình đầu tiên dùng được."""
    want = configured_default()
    if has_key(provider_of(want)):
        return want
    avail = available_models()
    return avail[0].id if avail else want


# ---------- Gọi từng hãng ----------


def _post(url: str, body: dict, headers: dict, name: str) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        detail = raw[:500]
        try:
            err = json.loads(raw).get("error") or {}
            detail = (err.get("message") or detail)[:500]
        except (ValueError, AttributeError):
            pass
        if e.code in (401, 403) or "API_KEY_INVALID" in raw:
            raise LLMError(f"khoá {name} API không hợp lệ hoặc không có quyền: {detail}") from e
        if e.code == 404:
            raise LLMError(f"{name} không có mô hình này: {detail}") from e
        if e.code == 429:
            raise LLMError(f"{name} API đang giới hạn tần suất hoặc hết hạn mức, thử lại sau: {detail}") from e
        raise LLMError(f"{name} API lỗi {e.code}: {detail}") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise LLMError(f"không kết nối được {name} API ({e})") from e
    except UnicodeEncodeError as e:
        raise LLMError(f"khoá {name} API có ký tự lạ (thường do chép kèm ký tự ẩn), hãy dán lại khoá") from e
    except ValueError as e:  # trả về không phải JSON
        raise LLMError(f"{name} API trả về dữ liệu không đọc được ({e})") from e
    except Exception as e:  # noqa: BLE001  (lỗi mạng khác: ngắt kết nối giữa chừng…)
        raise LLMError(f"gọi {name} API lỗi: {type(e).__name__}: {e}") from e


def call_gemini(system: str, user: str, model: str) -> tuple[str, dict]:
    key = api_key("gemini")
    m = model.removeprefix("models/")
    data = _post(
        GEMINI_URL.format(model=m),
        {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"maxOutputTokens": 65536},
        },
        {"x-goog-api-key": key},
        "Gemini",
    )
    cands = data.get("candidates") or []
    if not cands:
        reason = (data.get("promptFeedback") or {}).get("blockReason")
        raise LLMError(f"Gemini không trả kết quả{f' (chặn: {reason})' if reason else ''}")
    c = cands[0]
    text = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []) if not p.get("thought"))
    finish = c.get("finishReason")
    if not text.strip():
        raise LLMError(f"Gemini trả về rỗng (lý do dừng: {finish})")
    u = data.get("usageMetadata") or {}
    return text, {
        "input_tokens": u.get("promptTokenCount", 0),
        "output_tokens": (u.get("candidatesTokenCount") or 0) + (u.get("thoughtsTokenCount") or 0),
        "cache_read_input_tokens": u.get("cachedContentTokenCount", 0),
        "stop_reason": "max_tokens" if finish == "MAX_TOKENS" else finish,
        "model": data.get("modelVersion") or m,
    }


def call_deepseek(system: str, user: str, model: str) -> tuple[str, dict]:
    key = api_key("deepseek")
    data = _post(
        DEEPSEEK_URL,
        {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": 64000,
            "stream": False,
        },
        {"Authorization": f"Bearer {key}"},
        "DeepSeek",
    )
    choices = data.get("choices") or []
    if not choices:
        raise LLMError("DeepSeek không trả kết quả")
    msg = choices[0].get("message") or {}
    text = msg.get("content") or ""
    finish = choices[0].get("finish_reason")
    if not text.strip():
        raise LLMError(f"DeepSeek trả về rỗng (lý do dừng: {finish})")
    u = data.get("usage") or {}
    return text, {
        "input_tokens": u.get("prompt_tokens", 0),
        "output_tokens": u.get("completion_tokens", 0),
        "cache_read_input_tokens": u.get("prompt_cache_hit_tokens", 0),
        "stop_reason": "max_tokens" if finish == "length" else finish,
        "model": data.get("model") or model,
    }
