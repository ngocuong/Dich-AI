"""Chọn giọng lồng tiếng theo người nói. Tắt mặc định (diarization.enabled: false trong config.yaml).
S0 = người nói nhiều nhất (Thầy) → giọng chính openai_tts.voice; người khác → lần lượt diarization.other_voices."""
import json, os, subprocess, sys
from pathlib import Path
from core.utils import load_key_or

SPEAKERS_FILE = 'output/audio/speakers.json'  # {"<number>": "<tên giọng>"} — xóa file này để tính lại
ROOT = Path(__file__).resolve().parents[3]
PY = ROOT / 'runtime/diar-venv/bin/python'
_cache = None

def enabled():
    return bool(load_key_or('diarization.enabled', False)) and PY.exists()

def _hms(t):
    h, m, s = t.split(':'); return int(h) * 3600 + int(m) * 60 + float(s)

def prepare(tasks_df):
    """Tính giọng cho từng câu (một lần/video). Lỗi → bỏ qua, cả video dùng giọng chính."""
    if not enabled() or os.path.exists(SPEAKERS_FILE): return
    try:
        from core.utils.models import _RAW_AUDIO_FILE
        ff = next((ROOT / 'VideoLingo/.venv/lib').glob('python*/site-packages/static_ffmpeg/bin/darwin_arm64/ffmpeg'), None)
        wav = 'output/audio/diar16k.wav'
        subprocess.run([str(ff) if ff else 'ffmpeg', '-v', 'error', '-y', '-i', _RAW_AUDIO_FILE, '-ac', '1', '-ar', '16000', wav], check=True)
        segs = [[_hms(r['start_time']), _hms(r['end_time'])] for _, r in tasks_df.iterrows()]
        json.dump(segs, open('output/audio/diar_segs.json', 'w'))
        k = load_key_or('diarization.num_speakers', None)
        subprocess.run([str(PY), str(Path(__file__).with_name('diarize.py')), wav, 'output/audio/diar_segs.json',
                        'output/audio/diar_labels.json'] + ([str(k)] if k else []), check=True)
        labels = json.load(open('output/audio/diar_labels.json'))
        main = load_key_or('openai_tts.voice', 'Adam')
        others = [v for v in load_key_or('diarization.other_voices', ['Thiện Minh', 'Trúc Ly']) if v != main] or [main]
        m = {}
        for (_, r), lab in zip(tasks_df.iterrows(), labels):
            n = int(lab[1:]); m[str(r['number'])] = main if n == 0 else others[(n - 1) % len(others)]
        json.dump(m, open(SPEAKERS_FILE, 'w'), ensure_ascii=False)
        os.remove(wav)
    except Exception as e:
        print(f'[diarization] bỏ qua, dùng một giọng: {e}', flush=True)

def voice_for(number):
    global _cache
    if not enabled(): return None
    if _cache is None:
        try: _cache = json.load(open(SPEAKERS_FILE))
        except OSError: _cache = {}
    return _cache.get(str(number))
