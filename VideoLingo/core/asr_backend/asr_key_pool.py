"""Try ASR credentials in order. Use the actual clip as the first request, never a paid probe."""
import threading
import time


class ASRKeyPool:
    """One pool per recognition batch, shared by the parallel windows."""

    def __init__(self, candidates, report=print):
        self.keys = candidates
        self.report = report
        self._guard = threading.Condition()
        self._testing = set()
        self._verified = set()
        self._resume = {}

    def _claim(self, index):
        # Avoid sending all five windows to a key that may have expired.
        with self._guard:
            while index in self._testing:
                self._guard.wait()
            if self._resume.get(index, 0) > time.monotonic():
                return False
            if index not in self._verified:
                self._testing.add(index)
            return True

    def _finish(self, index, delay):
        with self._guard:
            self._testing.discard(index)
            if delay:
                self._verified.discard(index)
                self._resume[index] = max(self._resume.get(index, 0), time.monotonic() + delay)
            elif index not in self._verified and self._resume.get(index, 0) <= time.monotonic():
                self._verified.add(index)
            self._guard.notify_all()

    def run(self, transcribe, check_cancel):
        for index, (name, cfg) in enumerate(self.keys):
            check_cancel()
            if not self._claim(index):
                continue
            delay = 0
            try:
                check_cancel()
                try:
                    result = transcribe(name, cfg)
                except Exception as exc:
                    reason, delay = failure_kind(str(exc))
                    self.report(f"{name.capitalize()} · key {index + 1} · {reason}. Thử phương án tiếp theo.")
                    continue
                self.report(f"{name.capitalize()} · key {index + 1} · đã nhận dạng.")
                return result
            finally:
                self._finish(index, delay)
        return None


def failure_kind(error):
    text = error.lower()
    if any(marker in text for marker in ("http 402", "insufficient_quota", "insufficient balance",
              "freetieronly", "arrearage", "quota exceeded", "balance is zero", "insufficient credit",
              "insufficient funds", "payment required", "no credits")):
        return "hết hạn mức", 1800
    if "http 401" in text or "http 403" in text:
        return "key bị từ chối", 1800
    if "http 429" in text:
        return "vượt giới hạn lượt gọi", 60
    if any(marker in text for marker in ("connection error", "timeout", "http 5", "timed out")):
        return "lỗi kết nối hoặc máy chủ", 15
    # A malformed response or one bad audio window need not invalidate other clips.
    return "không nhận dạng được đoạn này", 0
