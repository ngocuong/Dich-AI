"""Local-only storage shared by the web UI and VideoLingo workers."""
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

from filelock import FileLock


def read_private(path):
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise ValueError("Không đọc được cấu hình API. Tệp cũ vẫn được giữ nguyên.") from None
    if not isinstance(obj, dict):
        raise ValueError("Cấu hình API không hợp lệ.")
    return obj


def change_private(path, edit):
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path) + ".lock", timeout=10):
        data = read_private(path)
        edit(data)
        temp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                           prefix=".api-", delete=False)
        try:
            with temp:
                json.dump(data, temp, ensure_ascii=False, indent=2)
                temp.write("\n")
                temp.flush()
                os.fsync(temp.fileno())
            os.replace(temp.name, path)
        finally:
            Path(temp.name).unlink(missing_ok=True)


def endpoint(value):
    value = str(value or "").strip().rstrip("/")
    url = urlsplit(value)
    if (url.scheme != "https" or not url.hostname or url.username is not None or
            url.query or url.fragment or any(c.isspace() for c in value)):
        raise ValueError("Nhập URL HTTPS không kèm thông tin đăng nhập hoặc tham số.")
    return value


def masked_tail(value):
    return value[-4:] if len(value) > 8 else "*" * min(4, len(value))


def credential(value):
    if not isinstance(value, str) or not value.strip() or any(c.isspace() for c in value.strip()):
        raise ValueError("Nhập một API key hợp lệ.")
    return value.strip()
