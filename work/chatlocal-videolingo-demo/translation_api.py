"""Optional KingOfAPI / OpenAI-compatible translation. All accounts are provided locally."""
import base64
import json
from pathlib import Path
import secrets
import threading
import time

import httpx

from api_storage import change_private, credential, endpoint, masked_tail, read_private

SETTINGS = Path(__file__).resolve().parent / "demo-data" / "deepseek.json"
USAGE = SETTINGS.with_name("deepseek-usage.json")
_cooldown = {}
_guard = threading.Lock()


def _accounts(data):
    # Read existing primary + fallback files without copying them into the release.
    for index, item in enumerate([data, *data.get("fallbacks", [])]):
        if isinstance(item, dict) and item.get("api_key"):
            yield {"id": item.get("id") or f"slot-{index}", "api_key": credential(item["api_key"]),
                   "model": str(item.get("model") or "").strip(), "base_url": endpoint(item.get("base_url"))}


def enabled():
    data = read_private(SETTINGS)
    return data.get("enabled") is True and bool(data.get("api_key"))


def public_settings():
    data = read_private(SETTINGS)
    accounts = [{"id": p["id"], "base_url": p["base_url"], "model": p["model"],
                 "key_tail": masked_tail(p["api_key"])} for p in _accounts(data)]
    try:
        usage = read_private(USAGE)
    except ValueError:
        usage = {}
    return {"enabled": data.get("enabled") is True and bool(accounts), "accounts": accounts,
            "usage": {key: usage.get(key, 0) for key in ("calls", "input", "output")}}


def update(payload):
    def edit(data):
        accounts = list(_accounts(data))
        active = data.get("enabled") is True
        action = payload.get("action")
        if action == "add":
            url = endpoint(payload.get("base_url")).removesuffix("/chat/completions")
            model = str(payload.get("model") or "").strip()
            key = credential(payload.get("api_key"))
            if not model or key in model or key in url:
                raise ValueError("Kiểm tra tên model và địa chỉ API. Chỉ dán key vào ô riêng.")
            if any(a["api_key"] == key and a["base_url"] == url and a["model"] == model for a in accounts):
                raise ValueError("Cấu hình này đã tồn tại.")
            accounts.append(dict(id=secrets.token_hex(12), base_url=url, model=model, api_key=key))
        elif action in ("delete", "primary"):
            chosen = next((a for a in accounts if a["id"] == payload.get("id")), None)
            if not chosen:
                raise ValueError("Không tìm thấy cấu hình này.")
            accounts.remove(chosen)
            if action == "primary":
                accounts.insert(0, chosen)
        elif action == "enable" and isinstance(payload.get("enabled"), bool):
            active = payload["enabled"]
            if active and not accounts:
                raise ValueError("Thêm API dịch trước khi bật.")
        else:
            raise ValueError("Thao tác API dịch không hợp lệ.")
        data.clear()
        if accounts:
            data.update(accounts[0], fallbacks=accounts[1:], enabled=active)
        else:
            data["enabled"] = False
    change_private(SETTINGS, edit)
    return public_settings()


def _record_usage(stats):
    def edit(data):
        data["calls"] = data.get("calls", 0) + 1
        for label, field in (("input", "prompt_tokens"), ("output", "completion_tokens")):
            data[label] = data.get(label, 0) + max(0, int(stats.get(field) or 0))
    try:
        change_private(USAGE, edit)
    except (OSError, TypeError, ValueError, AttributeError):
        pass  # A counter failure must never cause another charge.


def _call(provider, content, *, test=False):
    body = {"model": provider["model"], "messages": [{"role": "user", "content": content}],
            "stream": False, "temperature": 0.2, "max_tokens": 16 if test else 16384}
    try:
        response = httpx.post(provider["base_url"] + "/chat/completions", json=body,
                              headers={"Authorization": "Bearer " + provider["api_key"]},
                              timeout=30 if test else 240, follow_redirects=False)
        if response.status_code != 200:
            raise RuntimeError(f"HTTP {response.status_code}")
        result = response.json()
        text = result["choices"][0]["message"]["content"]
        if isinstance(text, list):
            text = "".join(s.get("text", "") for s in text if isinstance(s, dict))
        if not isinstance(text, str) or not text.strip():
            raise ValueError()
    except httpx.HTTPError:
        raise RuntimeError("Không kết nối được API dịch.") from None
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        raise RuntimeError("API dịch trả kết quả không hợp lệ.") from None
    _record_usage(result.get("usage") or {})
    return text.strip()


def test_connection(account_id):
    provider = next((p for p in _accounts(read_private(SETTINGS)) if p["id"] == account_id), None)
    if not provider:
        raise ValueError("Không tìm thấy cấu hình cần kiểm tra.")
    _call(provider, "Reply OK", test=True)
    with _guard:
        _cooldown.pop(provider["id"], None)
    return {"ok": True}


def answer(prompt, *, images=()):
    data = read_private(SETTINGS)
    if not data.get("enabled"):
        raise RuntimeError("API dịch đang tắt.")
    content = prompt
    if images:
        content = [{"type": "text", "text": prompt}]
        for path in images:
            mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}})
    accounts = list(_accounts(data))
    with _guard:
        ready = [p for p in accounts if _cooldown.get(p["id"], 0) <= time.monotonic()]
    errors = []
    for provider in ready or accounts:
        try:
            return _call(provider, content)
        except RuntimeError as exc:
            errors.append(str(exc))
            delay = 600 if str(exc) in ("HTTP 401", "HTTP 402", "HTTP 403", "HTTP 429") else 30
            with _guard:
                _cooldown[provider["id"]] = time.monotonic() + delay
    raise RuntimeError("Không có API dịch khả dụng. " + ", ".join(errors))
