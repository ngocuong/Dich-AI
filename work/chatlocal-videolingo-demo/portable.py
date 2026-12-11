"""Khác biệt giữa macOS, Linux và Windows gom về một chỗ."""
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

WINDOWS = os.name == "nt"
MAC = sys.platform == "darwin"

if WINDOWS:
    import msvcrt
else:
    import fcntl


def flock(handle, blocking=True):
    """Khóa file độc quyền. Không khóa được ngay khi blocking=False thì ném BlockingIOError."""
    if WINDOWS:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise BlockingIOError(str(exc)) from exc
    else:
        fcntl.flock(handle, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))


def spawn_options(lock=None):
    """Tham số Popen để tiến trình con nằm trong nhóm riêng (và giữ khóa nếu có)."""
    if WINDOWS:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    options = {"start_new_session": True}
    if lock is not None:
        options["pass_fds"] = (lock.fileno(),)
    return options


def kill_group(pid, sig=signal.SIGTERM):
    """Dừng tiến trình và các tiến trình con của nó."""
    if WINDOWS:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
    else:
        os.killpg(pid, sig)


def venv_python(root):
    """Python của môi trường ảo VideoLingo (đang chạy trong đó thì dùng chính nó)."""
    candidate = Path(root) / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")
    return str(candidate if candidate.exists() else sys.executable)


def is_local_path(text):
    text = str(text)
    return text.startswith("/") or (len(text) > 2 and text[1] == ":" and text[2] in "\\/") or text.startswith("\\\\")


def find_tool(name, *extra):
    """Tìm công cụ dòng lệnh trong PATH rồi tới các chỗ cài thường gặp của từng hệ điều hành."""
    found = shutil.which(name)
    if found:
        return found
    home = Path.home()
    places = list(extra)
    if WINDOWS:
        base = os.environ.get("LOCALAPPDATA", "")
        roaming = os.environ.get("APPDATA", "")
        places += [Path(roaming) / "npm" / f"{name}.cmd", Path(base) / "Programs" / name / f"{name}.exe",
                   home / ".local" / "bin" / f"{name}.exe"]
    else:
        places += [Path("/opt/homebrew/bin") / name, Path("/usr/local/bin") / name, home / ".local" / "bin" / name]
    for place in places:
        if Path(place).is_file():
            return str(place)
    return str(extra[0]) if extra else name


def pick_folders():
    """Hộp chọn nhiều folder: Finder trên Mac, hộp chọn của Windows/Tk ở nơi khác. Trả về danh sách đường dẫn."""
    if MAC:
        script = ('tell application "Finder" to activate\n'
                  'set picked to choose folder with prompt "Chọn một hoặc nhiều folder (giữ ⌘ để chọn nhiều)" with multiple selections\n'
                  'set out to ""\nrepeat with f in picked\nset out to out & POSIX path of f & linefeed\nend repeat\nreturn out')
        result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=600)
        if result.returncode:
            raise ValueError("Chưa chọn folder." if "-128" in result.stderr else "Không mở được hộp chọn folder: " + result.stderr[:200])
        return [line for line in result.stdout.splitlines() if line.strip()]
    code = ("import tkinter as tk\nfrom tkinter import filedialog\nroot = tk.Tk()\nroot.withdraw()\n"
            "root.attributes('-topmost', True)\nprint(filedialog.askdirectory(title='Chọn folder chứa video') or '')")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600)
    path = result.stdout.strip()
    if not path:
        raise ValueError("Chưa chọn folder." if result.returncode == 0 else "Không mở được hộp chọn folder: " + result.stderr[:200])
    return [path]
