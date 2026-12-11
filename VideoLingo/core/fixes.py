"""Sửa dịch qua máy chủ giấy phép.

Luật thuật ngữ, sửa lỗi nghe nhầm, năm, giới tính và hướng dẫn đọc lá số không nằm trong repo này.
Chúng chạy trên máy chủ của chủ dự án; máy khách gửi câu cần sửa kèm key và nhận câu đã sửa.

- Key: biến VIDEOLINGO_LICENSE_KEY hoặc file license.key ở gốc repo.
- Địa chỉ máy chủ: biến VIDEOLINGO_LICENSE_URL hoặc file license-server.txt ở gốc repo.
"""
import hashlib
import json
import os
import platform
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MESSAGES = {
    "invalid": "Key không đúng.",
    "revoked": "Key đã bị thu hồi.",
    "expired": "Key đã hết hạn.",
    "device_limit": "Key này đã dùng đủ số máy cho phép.",
}


class FixError(RuntimeError):
    """Không dùng được máy chủ sửa dịch (thiếu key, key hết hạn, mất mạng...)."""


def _setting(env_name, filename):
    value = os.environ.get(env_name, "").strip()
    if value:
        return value
    path = ROOT / filename
    return path.read_text(encoding="utf-8").strip() if path.is_file() else ""


@lru_cache(maxsize=1)
def machine_id():
    raw = ""
    if platform.system() == "Darwin":
        try:
            out = subprocess.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                                 capture_output=True, text=True, timeout=5).stdout
            raw = next((line.split('"')[-2] for line in out.splitlines() if "IOPlatformUUID" in line), "")
        except (OSError, subprocess.SubprocessError, IndexError):
            raw = ""
    return hashlib.sha256((raw or str(uuid.getnode())).encode()).hexdigest()[:32]


def _call(route, payload, attempts=3):
    key = _setting("VIDEOLINGO_LICENSE_KEY", "license.key")
    server = _setting("VIDEOLINGO_LICENSE_URL", "license-server.txt")
    if not key or not server:
        raise FixError("Chưa có key. Đặt key vào file license.key và địa chỉ máy chủ vào license-server.txt "
                       "(hoặc biến VIDEOLINGO_LICENSE_KEY, VIDEOLINGO_LICENSE_URL).")
    body = json.dumps(payload, ensure_ascii=False).encode()
    headers = {"content-type": "application/json", "authorization": "Bearer " + key, "x-machine": machine_id()}
    last = None
    for attempt in range(attempts):
        request = urllib.request.Request(server.rstrip("/") + route, body, headers)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as err:
            try:
                code = json.load(err).get("error", "")
            except ValueError:
                code = ""
            if code in MESSAGES:
                raise FixError(MESSAGES[code]) from None
            last = f"máy chủ trả lỗi {err.code}"
            if err.code < 500:
                break
        except (urllib.error.URLError, OSError, ValueError) as err:
            last = str(err)
        time.sleep(1 + attempt)
    raise FixError(f"Không kết nối được máy chủ sửa dịch ({last}).")


_warned = set()


def _soft(route, payload, default, attempts=3):
    """Gọi máy chủ; không có key hợp lệ hoặc mất mạng thì trả `default` (chế độ cơ bản, vẫn chạy bình thường)."""
    try:
        return _call(route, payload, attempts=attempts)
    except FixError as exc:
        if str(exc) not in _warned:
            _warned.add(str(exc))
            print(f"[Chế độ cơ bản] {exc} Các luật dịch chuyên biệt không được áp dụng.", flush=True)
        return default


def fix_asr(text):
    return prepare(text, None)[0]


def prepare(chunk, gender):
    """(chunk đã sửa chữ nghe nhầm, danh sách ghi chú năm/giới tính cho model)."""
    reply = _soft("/v1/prepare", {"chunk": chunk, "gender": gender}, None)
    return (reply["chunk"], reply["notes"]) if reply else (chunk, [])


@lru_cache(maxsize=4)
def subject_gender(transcript_path=""):
    """'female', 'male' hoặc None, máy chủ đọc toàn văn bài giảng."""
    try:
        text = open(transcript_path, encoding="utf-8").read() if transcript_path else ""
    except OSError:
        text = ""
    return (_soft("/v1/gender", {"transcript": text}, {}) or {}).get("gender") if text else None


def postfix(pairs):
    """Sửa thuật ngữ, năm, giới tính trong các cặp (câu gốc, bản dịch)."""
    reply = _soft("/v1/postfix", {"pairs": [list(p) for p in pairs]}, None)
    return reply["fixed"] if reply else [b for _, b in pairs]


def split_guard(text):
    """Vị trí ký tự nằm giữa một thuật ngữ nhiều từ (không được cắt dòng ở đó)."""
    reply = _soft("/v1/split_guard", {"text": text}, None, attempts=1)
    return set(reply["inside"]) if reply else set()


def custom_terms(text):
    """Các thuật ngữ [{src, tgt, note}] xuất hiện trong bài."""
    return (_soft("/v1/terms_for", {"text": text}, {}) or {}).get("terms", [])


@lru_cache(maxsize=1)
def asr_terms():
    """(hotwords, {nghe nhầm: đúng}) cho nhận dạng giọng nói; chỉ giữ trong bộ nhớ."""
    reply = _soft("/v1/asr_terms", {}, None)
    return (reply["hotwords"], reply["term_fixes"]) if reply else ([], {})


@lru_cache(maxsize=1)
def chart_guide():
    """Hướng dẫn đọc lá số; chỉ giữ trong bộ nhớ, không ghi ra đĩa."""
    return (_soft("/v1/chart_guide", {}, {}) or {}).get("text", "")


_PACK = {}


def _pack():
    if not _PACK:  # không nhớ kết quả rỗng: nhập key xong là dùng được ngay
        _PACK.update(_soft("/v1/pack", {}, {}) or {})
    return _PACK


def pack(name, default=None):
    """Đoạn prompt/bảng dữ liệu chuyên biệt từ máy chủ; không có key thì dùng `default`."""
    value = _pack().get(name)
    return default if value is None else value


def fix_vi(items, profile):
    """items: [(bản dịch, câu gốc)] -> bản dịch đã sửa theo luật Phi Tinh."""
    reply = _soft("/v1/fix_vi", {"items": [list(i) for i in items], "profile": profile}, None)
    return reply["texts"] if reply else [text for text, _ in items]


def check_lines(pairs):
    """pairs: [(câu Trung, câu Việt)] -> danh sách lỗi nghi ngờ cho từng cặp."""
    reply = _soft("/v1/check_lines", {"pairs": [list(p) for p in pairs]}, None)
    return reply["issues"] if reply else [[] for _ in pairs]


def check_report(rows, title=""):
    reply = _soft("/v1/report", {"rows": [list(r) for r in rows], "title": title}, None)
    return reply["text"] if reply else ""


def verified_star(data):
    reply = _soft("/v1/verified_star", {"data": data}, None)
    return bool(reply and reply.get("ok"))


def fix_bazi(zh, vi, source, charts):
    """zh, vi: {(số câu, timing): chữ}. Trả {key: chữ} đã sửa thuật ngữ Bát Tự."""
    payload = {"zh": [[n, t, text] for (n, t), text in zh.items()],
               "vi": [[n, t, text] for (n, t), text in vi.items()],
               "source": source, "charts": [[a, b, sorted(c)] for a, b, c in charts]}
    reply = _soft("/v1/fix_bazi", payload, None)
    return {(n, t): text for n, t, text in reply["vi"]} if reply else vi
