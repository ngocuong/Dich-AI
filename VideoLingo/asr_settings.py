"""ASR keys stay on this installation. The order is identical in the UI and worker."""
from pathlib import Path
import secrets

from api_storage import change_private, credential, endpoint, masked_tail, read_private

CONFIG_PATH = Path(__file__).resolve().with_name("asr_api.json")
PROVIDERS = ("alibaba",)


def _keys(item):
    # Read the two original slots without migrating or overwriting the file.
    for field, key_id, label_field in (("api_key", "free", "key_label"),
                                        ("paid_api_key", "paid", "paid_key_label")):
        if item.get(field):
            yield dict(id=key_id, paid=key_id == "paid", label=item.get(label_field) or "",
                       api_key=item[field])
    for key in item.get("extra_keys", []):
        if isinstance(key, dict) and key.get("id") and key.get("api_key"):
            yield key


def _ordered(item):
    return sorted(_keys(item), key=lambda k: bool(k.get("paid")))


def public_keys():
    data = read_private(CONFIG_PATH)
    result = []
    for name in PROVIDERS:
        item = data.get(name, {})
        keys = [{"id": k["id"], "label": k.get("label", ""), "paid": bool(k.get("paid")),
                 "key_tail": masked_tail(k["api_key"])} for k in _ordered(item)]
        result.append({"name": name, "model": item.get("model", ""), "url": item.get("url", ""),
                       "keys": keys})
    return result


def reveal_keys():
    data = read_private(CONFIG_PATH)
    return [{"name": name, "id": k["id"], "value": k["api_key"]}
            for name in PROVIDERS for k in _ordered(data.get(name, {}))]


def _configure(item, patch):
    url = endpoint(patch.get("url") or item.get("url"))
    model = str(patch.get("model") or item.get("model") or "").strip()
    if not model:
        raise ValueError("Nhập tên model ASR.")
    if item.get("url") and url != item["url"].rstrip("/") and list(_keys(item)):
        raise ValueError("Xóa key của dịch vụ trước khi thay endpoint để tránh chuyển key sang máy chủ khác.")
    item.update(url=url, model=model)


def add_key(payload):
    name = payload.get("name")
    paid = payload.get("paid")
    label = str(payload.get("label") or "").strip()
    value = credential(payload.get("api_key"))
    if name not in PROVIDERS or not isinstance(paid, bool) or len(label) > 60 or value in label:
        raise ValueError("Kiểm tra nhà cung cấp, loại key và tên gợi nhớ.")

    def edit(data):
        item = data.setdefault(name, {})
        _configure(item, payload)
        if any(key["api_key"] == value for key in _keys(item)):
            raise ValueError("Key này đã được lưu.")
        item.setdefault("extra_keys", []).append(dict(id=secrets.token_hex(12), label=label,
                                                       paid=paid, api_key=value))
    change_private(CONFIG_PATH, edit)


def delete_key(payload):
    name, key_id = payload.get("name"), payload.get("id")
    if name not in PROVIDERS or not isinstance(key_id, str):
        raise ValueError("Không xác định được key cần xóa.")

    def edit(data):
        item = data.get(name, {})
        if not any(k["id"] == key_id for k in _keys(item)):
            raise ValueError("Key không còn tồn tại.")
        if key_id in ("free", "paid"):
            field, label = ("api_key", "key_label") if key_id == "free" else ("paid_api_key", "paid_key_label")
            item.pop(field, None)
            item.pop(label, None)
        else:
            item["extra_keys"] = [k for k in item["extra_keys"] if k["id"] != key_id]
    change_private(CONFIG_PATH, edit)


def save(payload):
    def edit(data):
        for name, patch in payload.items():
            if name not in PROVIDERS or not isinstance(patch, dict):
                raise ValueError("Cấu hình ASR không hợp lệ.")
            _configure(data.setdefault(name, {}), patch)
    change_private(CONFIG_PATH, edit)


def automatic_keys():
    try:
        data = read_private(CONFIG_PATH)
    except ValueError:
        return []
    ordered = []
    for name in PROVIDERS:
        item = data.get(name, {})
        seen = set()
        try:
            url = endpoint(item.get("url"))
            model = item.get("model", "").strip()
            if not model:
                continue
            for key in _ordered(item):
                value = credential(key["api_key"])
                if value not in seen:
                    seen.add(value)
                    ordered.append((name, dict(api_key=value, tail=masked_tail(value), url=url, model=model)))
        except (ValueError, TypeError, AttributeError):
            continue
    return ordered
