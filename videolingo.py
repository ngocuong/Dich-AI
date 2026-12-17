"""Mở / tắt VideoLingo × Chatlocal, chạy được trên macOS, Linux và Windows.

  python videolingo.py            # cài lần đầu (nếu cần), bật dịch vụ, mở web nhập key
  python videolingo.py --no-browser
  python videolingo.py --stop
Chỉ dùng thư viện chuẩn của Python 3.10+.
"""
import os
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
LOGS = ROOT / "logs"
VL = ROOT / "VideoLingo"
VENV = VL / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")
DEMO = ROOT / "work" / "chatlocal-videolingo-demo" / "demo.py"
PORT = int(os.environ.get("VIDEOLINGO_DEMO_PORT") or 8786)
URL = f"http://127.0.0.1:{PORT}/"
CHATLOCAL = ROOT.parent / "chatlocal"


def environment():
    """Mọi thư mục dữ liệu nằm trong thư mục này; không đụng tới phần còn lại của máy."""
    env = dict(os.environ)
    for name, value in {
        "VIDEOLINGO_LOCAL_ROOT": ROOT, "HF_HOME": ROOT / "models/huggingface",
        "HF_HUB_CACHE": ROOT / "models/huggingface/hub", "XDG_CACHE_HOME": ROOT / "cache",
        "OLLAMA_MODELS": ROOT / "models/ollama", "NLTK_DATA": ROOT / "models/nltk",
    }.items():
        env.setdefault(name, str(value))
    env.update({"OLLAMA_HOST": "127.0.0.1:11435", "OLLAMA_NO_CLOUD": "true", "OLLAMA_NUM_PARALLEL": "1",
                "OLLAMA_MAX_LOADED_MODELS": "1", "OLLAMA_CONTEXT_LENGTH": "8192", "OLLAMA_KEEP_ALIVE": "2m",
                "STREAMLIT_BROWSER_GATHER_USAGE_STATS": "false", "HF_HUB_DISABLE_TELEMETRY": "1",
                "DO_NOT_TRACK": "1", "PYTHONUTF8": "1", "VIDEOLINGO_DEMO_PORT": str(PORT)})
    return env


def up(url, timeout=2):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.status < 500
    except Exception:
        return False


SUPPORTED = ((3, 10), (3, 12))  # torch 2.8 và các thư viện nặng chưa có bản cho Python quá mới (3.13+)
READY = VENV / ".videolingo-ready"


def python_ok(command):
    """True nếu lệnh này là một Python thật, bản 3.10 đến 3.12."""
    try:
        out = subprocess.run([*command, "-c", "import sys;print(sys.version_info[0], sys.version_info[1])"],
                             capture_output=True, text=True, timeout=30).stdout.split()
        return len(out) == 2 and SUPPORTED[0] <= (int(out[0]), int(out[1])) <= SUPPORTED[1]
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def find_python():
    """Python 3.10-3.12 để tạo môi trường; Python mới hơn (ví dụ 3.15) làm torch không cài được."""
    candidates = [[sys.executable]]
    if WINDOWS:
        candidates += [["py", f"-3.{minor}"] for minor in (12, 11, 10)]
    candidates += [[f"python3.{minor}"] for minor in (12, 11, 10)] + [["python3"], ["python"]]
    for command in candidates:
        if python_ok(command):
            return command
    return None


def offer_python():
    """Chưa có Python phù hợp: trên Windows đề nghị tự cài 3.12 bằng winget, nơi khác hướng dẫn cài."""
    print("\nMáy chưa có Python 3.10, 3.11 hoặc 3.12 (bản mới hơn như 3.13 đến 3.15 chưa chạy được torch).", flush=True)
    if WINDOWS and subprocess.run(["where", "winget"], capture_output=True).returncode == 0:
        if input("Tự cài Python 3.12 bằng winget bây giờ? (Y/N): ").strip().lower() in ("y", "yes", "c"):
            code = subprocess.run(["winget", "install", "-e", "--id", "Python.Python.3.12", "--scope", "user",
                                   "--accept-package-agreements", "--accept-source-agreements"]).returncode
            if code == 0:
                command = ["py", "-3.12"]
                if python_ok(command):
                    return command
                print("Đã cài Python 3.12. Hãy đóng cửa sổ này rồi mở lại 'Mo VideoLingo.bat'.", flush=True)
                raise SystemExit(0)
    print("Hãy cài Python 3.12 tại https://www.python.org/downloads/ (Windows: tick \"Add python.exe to PATH\"), "
          "rồi mở lại.", flush=True)
    raise SystemExit(1)


def install():
    """Lần đầu: tạo môi trường Python riêng và cài thư viện."""
    if PYTHON.exists() and READY.exists():
        check = subprocess.run([str(PYTHON), "-c", "import httpx, filelock"], capture_output=True)
        if check.returncode == 0:
            return
    if PYTHON.exists() and not python_ok([str(PYTHON)]):
        import shutil
        print("Môi trường cũ dùng Python không phù hợp. Đang tạo lại...", flush=True)
        shutil.rmtree(VENV, ignore_errors=True)
    base = [str(PYTHON)] if PYTHON.exists() else (find_python() or offer_python())
    print("Lần đầu chạy: đang tạo môi trường và cài thư viện (vài phút, cần Internet)...", flush=True)
    if not PYTHON.exists():
        subprocess.run([*base, "-m", "venv", str(VENV)], check=True)
    subprocess.run([str(PYTHON), "-m", "pip", "install", "--upgrade", "pip"], check=True)
    subprocess.run([str(PYTHON), "-m", "pip", "install", "-r", str(VL / "requirements.txt")], check=True)
    READY.write_text("ok")


def service(name, command, cwd, extra=None):
    LOGS.mkdir(exist_ok=True)
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "DETACHED_PROCESS", 0)} \
        if WINDOWS else {"start_new_session": True}
    with (LOGS / f"{name}.log").open("a") as log:
        process = subprocess.Popen(command, cwd=cwd, env={**environment(), **(extra or {})},
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **options)
    (LOGS / f"{name}.pid").write_text(str(process.pid))


def pid_alive(pid):
    if WINDOWS:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def stop():
    for pid_file in sorted(LOGS.glob("*.pid")):
        try:
            pid = int(pid_file.read_text())
        except ValueError:
            pid = 0
        if pid and pid_alive(pid):
            if WINDOWS:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
            else:
                os.kill(pid, 15)
        pid_file.unlink(missing_ok=True)
    print("Đã tắt VideoLingo và các dịch vụ do nó bật.")


def download_models():
    """Lần đầu: tải Qwen3-ASR, giọng đọc, Ollama. Bước nào xong rồi thì bỏ qua."""
    subprocess.run([str(PYTHON), str(ROOT / "setup_models.py")], env=environment())


def start(open_browser):
    install()
    download_models()
    import shutil
    ollama = ROOT / "runtime" / ("ollama.exe" if WINDOWS else "ollama")
    if not ollama.exists():
        packed = next((ROOT / "runtime" / "ollama-pkg").rglob(ollama.name), None) if (ROOT / "runtime" / "ollama-pkg").exists() else None
        ollama = packed or Path(shutil.which("ollama") or ollama)
    if ollama.exists() and not up("http://127.0.0.1:11435/api/version"):
        service("ollama", [str(ollama), "serve"], ROOT)
    vieneu = ROOT / "VieNeu-TTS"
    vieneu_python = vieneu / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")
    if vieneu_python.exists() and not up("http://127.0.0.1:11436/openapi.json"):
        service("vieneu", [str(vieneu_python), "-m", "apps.openai_speech"], vieneu,
                {"HOST": "127.0.0.1", "PORT": "11436", "VIENEU_BACKEND": "onnx", "VIENEU_DEVICE": "cpu",
                 "VIENEU_PRECISION": "fp32", "VIENEU_MAX_STREAMS": "1", "VIENEU_WATERMARK": "0",
                 "VIENEU_LAZY_LOAD": "1"})
    if not up(URL):
        service("demo", [str(PYTHON), str(DEMO)], ROOT)
        for _ in range(60):
            if up(URL):
                break
            time.sleep(0.5)
        else:
            raise SystemExit(f"Chưa mở được VideoLingo. Xem {LOGS / 'demo.log'}")
    print("Đã mở: " + URL)
    if not CHATLOCAL.exists():
        print("Lưu ý: chưa thấy thư mục ../chatlocal. Chatlocal (phiên ChatGPT) là phần riêng, "
              "xem README để cài và bật nó trước khi dịch.")
    if open_browser:
        webbrowser.open(URL)


if __name__ == "__main__":
    if "--stop" in sys.argv:
        stop()
    else:
        start("--no-browser" not in sys.argv)
