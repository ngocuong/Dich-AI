"""Lần chạy đầu: tải các model và công cụ nặng về máy (Qwen3-ASR, giọng đọc VieNeu, Ollama + model tóm tắt).

Mỗi bước chỉ làm một lần (đánh dấu trong models/.ready). Bước nào lỗi thì báo rồi chạy tiếp,
lần mở sau sẽ thử lại bước đó. Chạy tay: python setup_models.py [asr|tts|ollama]
Chỉ dùng thư viện chuẩn; việc tải từ Hugging Face chạy bằng python trong VideoLingo/.venv.
"""
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
MAC = sys.platform == "darwin"
APPLE_SILICON = MAC and platform.machine() == "arm64"
READY = ROOT / "models" / ".ready"
VENV_BIN = "Scripts" if WINDOWS else "bin"
EXE = ".exe" if WINDOWS else ""
VL_PYTHON = ROOT / "VideoLingo" / ".venv" / VENV_BIN / f"python{EXE}"
HF_HOME = ROOT / "models" / "huggingface"
OLLAMA_URL = "http://127.0.0.1:11435"
VIENEU_ZIP = "https://github.com/pnnbao97/VieNeu-TTS/archive/04044e1b8f822f946bafb2c88b716459f4164152.zip"  # bản đã dùng thử

ASR_REPOS = (
    ["mlx-community/Qwen3-ASR-1.7B-8bit", "mlx-community/Qwen3-ForcedAligner-0.6B-8bit",
     "mlx-community/whisper-large-v3-turbo-4bit", "openai/whisper-large-v3-turbo"]
    if APPLE_SILICON else ["Qwen/Qwen3-ASR-1.7B", "Qwen/Qwen3-ForcedAligner-0.6B"]
)
TTS_REPOS = ["pnnbao-ump/VieNeu-TTS-v3-Turbo", "OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX"]
OLLAMA_BASE = "qwen3.5:4b"


def say(text):
    print(text, flush=True)


def hf_download(repos):
    code = ("import sys\nfrom huggingface_hub import snapshot_download\n"
            "for repo in sys.argv[1:]:\n    print('  tải', repo, flush=True)\n    snapshot_download(repo)\n")
    env = {**os.environ, "HF_HOME": str(HF_HOME), "HF_HUB_CACHE": str(HF_HOME / "hub"),
           "HF_HUB_DISABLE_TELEMETRY": "1"}
    env.pop("HF_HUB_OFFLINE", None)
    subprocess.run([str(VL_PYTHON), "-c", code, *repos], check=True, env=env)


def step_asr():
    hf_download(ASR_REPOS)


def step_tts():
    folder = ROOT / "VieNeu-TTS"
    if not (folder / "pyproject.toml").is_file():
        archive = ROOT / "VieNeu-TTS.zip"
        say("  tải mã nguồn VieNeu-TTS")
        urllib.request.urlretrieve(VIENEU_ZIP, archive)
        staging = ROOT / "VieNeu-TTS-tmp"
        shutil.rmtree(staging, ignore_errors=True)
        zipfile.ZipFile(archive).extractall(staging)
        shutil.move(str(next(staging.iterdir())), str(folder))
        shutil.rmtree(staging, ignore_errors=True)
        archive.unlink()
    server = folder / "apps" / "openai_speech.py"
    text = server.read_text(encoding="utf-8")
    if 'VIENEU_LAZY_LOAD' not in text:  # chỉ nạp model khi có yêu cầu đầu tiên, đỡ tốn RAM lúc mở
        text = text.replace("def _startup() -> None:\n    engine()",
                            'def _startup() -> None:\n    if os.environ.get("VIENEU_LAZY_LOAD") != "1":\n        engine()')
        server.write_text(text, encoding="utf-8")
    python = folder / ".venv" / VENV_BIN / f"python{EXE}"
    if not python.exists():
        subprocess.run([sys.executable, "-m", "venv", str(folder / ".venv")], check=True)
    subprocess.run([str(python), "-m", "pip", "install", "--upgrade", "pip"], check=True)
    subprocess.run([str(python), "-m", "pip", "install", "-e", str(folder), "fastapi", "uvicorn"], check=True)
    env = {**os.environ, "HF_HOME": str(HF_HOME), "HF_HUB_CACHE": str(HF_HOME / "hub")}
    env.pop("HF_HUB_OFFLINE", None)
    subprocess.run([str(python), "-c",
                    "import sys\nfrom huggingface_hub import snapshot_download\n"
                    "[snapshot_download(r) for r in sys.argv[1:]]", *TTS_REPOS], check=True, env=env)


def ollama_binary():
    local = ROOT / "runtime" / f"ollama{EXE}"
    if local.is_file():
        return local
    found = shutil.which("ollama")
    if found:
        return Path(found)
    release = json.load(urllib.request.urlopen("https://api.github.com/repos/ollama/ollama/releases/latest", timeout=30))
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "amd64"
    wanted = ("ollama-darwin.tgz" if MAC else f"ollama-windows-{arch}.zip" if WINDOWS else f"ollama-linux-{arch}.tgz")
    asset = next((a for a in release["assets"] if a["name"] == wanted), None)
    if asset is None:
        raise RuntimeError("Không tìm được bản Ollama cho máy này. Cài Ollama từ https://ollama.com rồi mở lại.")
    (ROOT / "runtime").mkdir(exist_ok=True)
    archive = ROOT / "runtime" / wanted
    say(f"  tải {wanted}")
    urllib.request.urlretrieve(asset["browser_download_url"], archive)
    if wanted.endswith(".zip"):
        zipfile.ZipFile(archive).extractall(ROOT / "runtime" / "ollama-pkg")
    else:
        tarfile.open(archive).extractall(ROOT / "runtime" / "ollama-pkg")
    archive.unlink()
    package = ROOT / "runtime" / "ollama-pkg"
    binary = next(package.rglob(f"ollama{EXE}"))
    # giữ nguyên cấu trúc thư mục (bản Windows/Linux cần thư viện đi kèm), chạy từ chỗ nó nằm
    return binary


def step_ollama():
    binary = ollama_binary()
    env = {**os.environ, "OLLAMA_HOST": "127.0.0.1:11435", "OLLAMA_MODELS": str(ROOT / "models" / "ollama"),
           "OLLAMA_NO_CLOUD": "true"}
    started = None
    try:
        urllib.request.urlopen(OLLAMA_URL + "/api/version", timeout=2)
    except Exception:
        started = subprocess.Popen([str(binary), "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        import time
        for _ in range(60):
            try:
                urllib.request.urlopen(OLLAMA_URL + "/api/version", timeout=2)
                break
            except Exception:
                time.sleep(1)
        else:
            raise RuntimeError("Ollama không khởi động được.")
    try:
        subprocess.run([str(binary), "pull", OLLAMA_BASE], check=True, env=env)
        subprocess.run([str(binary), "create", "videolingo-vi", "-f", str(ROOT / "Modelfile")], check=True, env=env)
    finally:
        if started:
            started.terminate()


STEPS = {"asr": ("Nhận dạng giọng nói Qwen3-ASR", step_asr),
         "tts": ("Giọng đọc tiếng Việt VieNeu-TTS", step_tts),
         "ollama": ("Ollama + model tóm tắt", step_ollama)}


def main(names=None):
    READY.mkdir(parents=True, exist_ok=True)
    failed = []
    for name in names or STEPS:
        title, run = STEPS[name]
        if (READY / name).exists():
            continue
        say(f"[tải lần đầu] {title} (vài GB, cần Internet, có thể mất lâu)...")
        try:
            run()
            (READY / name).write_text("ok")
            say(f"  xong: {title}")
        except (subprocess.CalledProcessError, OSError, RuntimeError, ValueError, KeyError) as exc:
            failed.append(name)
            say(f"  LỖI ở bước '{title}': {exc}\n  Bỏ qua, lần mở sau sẽ thử lại. Hoặc chạy: python setup_models.py {name}")
    return failed


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1:] or None) else 0)
