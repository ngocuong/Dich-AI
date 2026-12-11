"""Sửa bản dịch của một video đã làm, rồi lồng tiếng + in chữ lại theo bản đã sửa."""
import os, re, signal, subprocess, sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[3]
RESULTS = ROOT / 'Ket-qua'
LOG = ROOT / 'logs' / 'sua-video.log'
PID = ROOT / 'logs' / 'sua-video.pid'


def _running():
    try:
        pid = int(PID.read_text()); os.kill(pid, 0); return pid
    except (OSError, ValueError):
        return None


def _read(path):
    return [b.strip('\n').split('\n') for b in re.split(r'\n\s*\n', path.read_text(encoding='utf-8').strip()) if b.strip()]


def _files(folder):
    sn = [f for f in folder.glob('*.song-ngu.srt') if 'ban-' not in f.name]
    vi = [f for f in folder.glob('*.vi.srt') if 'ban-' not in f.name]
    return (sn[0] if sn else None), (vi[0] if vi else None)


STEPS = ['Tải video', 'Generate audio tasks and chunks', 'Extract reference audio', 'Generate and merge audio files',
         'Merge full audio', 'Merge final audio into video', 'Finalize dubbing outputs']
NAMES = {'Generate audio tasks and chunks': 'Chuẩn bị câu đọc', 'Extract reference audio': 'Lấy giọng mẫu',
         'Generate and merge audio files': 'Đọc lồng tiếng từng câu', 'Merge full audio': 'Ghép âm thanh',
         'Merge final audio into video': 'In chữ + ghép vào video', 'Finalize dubbing outputs': 'Hoàn tất'}


@st.fragment(run_every=5)
def _progress():
    try:
        log = LOG.read_text(encoding='utf-8', errors='replace')
        log = log[log.rfind('⬇️  Tải video'):] if '⬇️  Tải video' in log else log
    except OSError:
        log = ''
    done = [l.split('⏱')[1].split(':')[0].strip() for l in log.splitlines() if '⏱' in l]
    current = 'Tải video'
    for name in STEPS[1:]:
        if f'] {name}' in log:
            current = name
    n = STEPS.index(current) + 1
    said = re.findall(r'Generating <(.+?)\.\.\.>', log)
    total = len(re.findall(r'^\d+$', '', re.M)) or None
    st.info(f'⏳ Đang lồng tiếng lại theo bản đã sửa: bước {n}/{len(STEPS)}: **{NAMES.get(current, current)}**'
            + (f'  \nĐang đọc: "{said[-1][:70]}"' if said and current == 'Generate and merge audio files' else ''))
    st.progress((n - 1) / len(STEPS))
    if '✅ Xong' in log:
        st.success('Xong! Video mới nằm trong thư mục kết quả của video đó.')
    if 'Traceback' in log[-3000:]:
        st.error('Có lỗi, xem logs/sua-video.log')
    if not _running():
        st.rerun(scope='app')


def edit_section(batch_running):
    with st.expander('✏️ Sửa bản dịch & lồng tiếng lại', expanded=bool(_running())):
        pid = _running()
        if pid:
            _progress()
            if st.button('⏹ Dừng lồng tiếng lại'):
                os.killpg(os.getpgid(pid), signal.SIGTERM)
            return
        folders = sorted([p for p in RESULTS.iterdir() if p.is_dir() and _files(p)[0]], key=lambda p: -p.stat().st_mtime) \
            if RESULTS.exists() else []
        if not folders:
            st.caption('Chưa có video nào để sửa.')
            return
        folder = st.selectbox('Chọn video', folders, format_func=lambda p: p.name)
        sn, vi = _files(folder)
        blocks = [b for b in _read(sn) if len(b) >= 4]
        df = pd.DataFrame({'Thời gian': [b[1][:8] for b in blocks], 'Tiếng Trung': [b[3] for b in blocks],
                           'Tiếng Việt (sửa ở đây)': [b[2] for b in blocks]})
        st.caption(f'{len(df)} dòng. Bấm vào ô tiếng Việt để sửa, rồi bấm Lưu.')
        edited = st.data_editor(df, disabled=['Thời gian', 'Tiếng Trung'], use_container_width=True, height=420,
                                hide_index=True, key=f'ed_{folder.name}')
        c1, c2 = st.columns(2)
        if c1.button('💾 Lưu bản đã sửa', use_container_width=True):
            new = edited['Tiếng Việt (sửa ở đây)'].fillna('').astype(str).tolist()
            for f in (sn, vi):  # giữ bản trước khi sửa tay
                bak = f.with_name(f.name.replace('.srt', '.ban-truoc-khi-sua.srt'))
                if not bak.exists():
                    bak.write_text(f.read_text(encoding='utf-8'), encoding='utf-8')
            for b, t in zip(blocks, new):
                b[2] = t.strip()
            sn.write_text('\n\n'.join('\n'.join(b) for b in blocks) + '\n', encoding='utf-8')
            if vi:
                by_time = {b[1]: b[2] for b in blocks}
                vb = _read(vi)
                for b in vb:
                    if len(b) >= 3 and b[1] in by_time:
                        b[2] = by_time[b[1]]
                vi.write_text('\n\n\n'.join('\n'.join(b) for b in vb) + '\n', encoding='utf-8')
            st.success('Đã lưu. Bấm "Lồng tiếng lại" để làm lại video theo bản này.')
        src = folder / 'nguon.txt'
        source = src.read_text(encoding='utf-8').strip() if src.exists() else ''
        source = st.text_input('Link hoặc file video gốc', value=source, help='Cần để tải lại video gốc khi lồng tiếng lại')
        if c2.button('🎙 Lồng tiếng lại', use_container_width=True, type='primary',
                     disabled=batch_running or not source):
            src.write_text(source, encoding='utf-8')
            LOG.parent.mkdir(exist_ok=True)
            with LOG.open('a', encoding='utf-8') as log:
                p = subprocess.Popen(['caffeinate', '-i', sys.executable, '-u', str(ROOT / 'dub_from_srt.py'), source,
                                      str(folder.relative_to(ROOT))], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                     stderr=subprocess.STDOUT, start_new_session=True, env=os.environ.copy())
            PID.write_text(str(p.pid))
            st.rerun()
        if batch_running:
            st.caption('Đang chạy hàng loạt, đợi xong mới lồng tiếng lại được.')
