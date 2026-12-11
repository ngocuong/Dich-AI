"""Local second pass for known Zi Wei recognition confusions."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def _table(name):
    """Luật nhận dạng sai đồng âm nằm trên máy chủ sửa dịch; không có key thì không có luật nào."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "videolingo_fixes", Path(__file__).resolve().parents[2] / "VideoLingo" / "core" / "fixes.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.pack("asr_rules", {}).get(name, [])
    except Exception:
        return []


def rules():
    return tuple((re.compile(p), term, placeholder) for p, term, placeholder in _table("rules"))


def homophones():
    return tuple((re.compile(p), term) for p, term in _table("homophones"))


UNKNOWN_CUE = "[Chưa rõ lời]"


def seconds(value):
    hour, minute, second = value.replace(",", ".").split(":")
    return int(hour) * 3600 + int(minute) * 60 + float(second)


def source_media(job):
    manifest = job / "output/input_manifest.json"
    if not manifest.is_file():
        return None
    video = job / json.loads(manifest.read_text())["path"]
    return video if video.is_file() else None


def offline_whisper(root, source):
    from mlx_audio.stt.utils import load_model
    from transformers import WhisperProcessor

    sys.path.insert(0, str(root / "VideoLingo"))
    from runtime_libraries import configure_ffmpeg
    configure_ffmpeg(required=True)
    cache = Path(os.environ.get("HF_HOME", root / "models/huggingface")) / "hub"

    def snapshot(repo):
        folder = cache / ("models--" + repo.replace("/", "--"))
        return folder / "snapshots" / (folder / "refs/main").read_text().strip()

    model = load_model(snapshot("mlx-community/whisper-large-v3-turbo-4bit"))
    model._processor = WhisperProcessor.from_pretrained(
        snapshot("openai/whisper-large-v3-turbo"), local_files_only=True
    )

    def recognize(start, duration):
        with tempfile.TemporaryDirectory(prefix="vl-asr-review-") as tmp:
            clip = Path(tmp) / "clip.wav"
            subprocess.run(
                ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(start), "-i", str(source),
                 "-t", str(duration), "-vn", "-ac", "1", "-ar", "16000", str(clip)],
                check=True, capture_output=True,
            )
            result = model.generate(str(clip), language="zh", temperature=0, condition_on_previous_text=False)
        return [(start + row["start"], start + row["end"], row["text"]) for row in result.segments]

    return recognize


def check_candidates(root, source, candidates, recognize=None):
    if recognize is None:
        recognize = offline_whisper(root, source)
    results = {}
    segments = []
    window_end = -1
    for key, text in candidates:
        start, end = map(seconds, key[1].split(" --> "))
        if end + 1 > window_end:
            window_start = max(0, start - 19)
            window_end = max(window_start + 32, end + 3)
            segments = recognize(window_start, window_end - window_start)
        evidence = "".join(
            snippet for left, right, snippet in segments
            if right > left and start - 0.45 <= (left + right) / 2 <= end + 0.45
            and min(end, right) - max(start, left) >= 0.5 * min(end - start, right - left)
        )
        corrected = text
        masked = text
        unresolved = False
        for pattern, term, placeholder in rules():
            count = len(pattern.findall(text))
            if not count:
                continue
            # Match the spoken palace in this cue, not a different cue elsewhere in the clip.
            recognized = evidence.count(term)
            if term == "福德":
                recognized = len(re.findall(r"[入录錄陆陸路]福德", evidence))
            if recognized >= count:
                corrected = pattern.sub(term, corrected)
                masked = pattern.sub(term, masked)
            else:
                masked = pattern.sub(f"［{placeholder}］", masked)
                unresolved = True
        results[str(key[0])] = {
            "original": text, "corrected": corrected, "prompt": masked, "uncertain": unresolved,
        }
    return results
