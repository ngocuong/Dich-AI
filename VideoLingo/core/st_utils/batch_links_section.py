"""Dịch hàng loạt từ nhiều link: dán link, bấm một nút, máy tự tải + dịch + lồng tiếng lần lượt."""
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / 'batch_vietsub.py'
LINKS = ROOT / 'Link-video.txt'
RESULTS = ROOT / 'Ket-qua'
LOGS = ROOT / 'logs'
STATUS = LOGS / 'batch-status.json'
LOCK = LOGS / 'batch.pid'
LOG = LOGS / 'batch.log'


def is_playlist(link):
    from urllib.parse import urlparse, parse_qs
    u = urlparse(link)
    host = u.hostname or ''
    if 'youtube.com' in host and (u.path.rstrip('/') == '/playlist' or
                                  ('list' in parse_qs(u.query) and 'v' not in parse_qs(u.query))):
        return True
    return 'bilibili.com' in host and ('/lists/' in u.path or '/favlist' in u.path)


def batch_pid():
    try:
        pid = int(LOCK.read_text())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def read_status():
    try:
        return json.loads(STATUS.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def done_links():
    try:
        return set((RESULTS / '.da-xong.txt').read_text(encoding='utf-8').splitlines())
    except OSError:
        return set()


def log_tail(n=12):
    try:
        lines = LOG.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return ''
    keep = [l for l in lines if l.strip() and not l.startswith(('✅ Moved', '│', '╭', '╰'))]
    return '\n'.join(keep[-n:])


@st.fragment(run_every=5)
def _progress():
    s = read_status()
    pid = batch_pid()
    total = s.get('total') or 0
    index = s.get('index') or 0
    if pid:
        st.info(f"⏳ Đang làm video {index}/{total}: **{s.get('current', '')}**  \n{s.get('step', '')}")
        st.progress(max(index - 1, 0) / total if total else 0.0)
    if s.get('done'):
        st.success('Đã xong: ' + ', '.join(s['done']) + f'  \nKết quả ở `{RESULTS}`')
    for f in s.get('failed', []):
        st.error('Lỗi: ' + f)
    with st.expander('Nhật ký'):
        st.code(log_tail() or '(chưa có)', language=None)
    if not pid and st.session_state.get('_batch_was_running'):
        st.session_state['_batch_was_running'] = False
        st.rerun(scope='app')


def batch_links_section():
    """Trả về True khi đang chạy hàng loạt: khi đó các mục làm từng video bị ẩn để không đụng output/."""
    pid = batch_pid()
    st.header('Dịch hàng loạt từ link')
    with st.container(border=True):
        if pid:
            st.session_state['_batch_was_running'] = True
            _progress()
            if st.button('⏹ Dừng', key='batch_stop'):
                try:
                    os.killpg(os.getpgid(pid), signal.SIGTERM)
                except OSError:
                    pass
                st.toast('Đã gửi lệnh dừng. Bấm chạy lại sau sẽ làm tiếp video đang dở.')
            return True

        done = done_links()
        saved = [l for l in (LINKS.read_text(encoding='utf-8').splitlines() if LINKS.exists() else [])
                 if l.strip() and l.strip() not in done]
        text = st.text_area('Dán 1 link, nhiều link (mỗi dòng một link) hoặc link playlist YouTube',
                            value='\n'.join(saved), height=160, key='batch_links',
                            placeholder='https://www.youtube.com/watch?v=...\n'
                                        'https://www.youtube.com/playlist?list=...\n'
                                        'https://www.bilibili.com/video/...')
        links = list(dict.fromkeys(l.strip() for l in text.splitlines() if l.strip().startswith(('http://', 'https://'))))
        playlists = [l for l in links if is_playlist(l)]
        rng = ''
        if playlists:
            p1, p2 = st.columns(2)
            first = p1.number_input('Playlist: từ video số', min_value=1, value=1, step=1)
            last = p2.number_input('đến video số (0 = hết playlist)', min_value=0, value=0, step=1)
            rng = f'{int(first)}-{int(last) if last else ""}' if (first > 1 or last) else ''
            st.caption(f'{len(playlists)} link playlist sẽ được tách thành từng video khi bắt đầu. '
                       'Video nào đã làm xong sẽ tự bỏ qua.')
        c1, c2, c3 = st.columns(3)
        res = c1.selectbox('Chất lượng tải', ['360', '480', '720', '1080'], index=2, format_func=lambda r: r + 'p',
                           help='Thấp hơn thì tải nhẹ hơn. Video tải về bị xoá ngay khi làm xong.')
        burn = c2.checkbox('In chữ Việt lên video', value=True)
        dub = c3.checkbox('Lồng tiếng Việt', value=True)
        keep_orig = st.checkbox('Làm thêm bản giữ tiếng gốc có chữ Việt (mã hoá video thêm một lần, chậm hơn)',
                                value=False, disabled=not (burn and dub))
        singles = len(links) - len(playlists)
        label = ' + '.join(p for p in (f'{singles} link' if singles or not playlists else '',
                                       f'{len(playlists)} playlist' if playlists else '') if p)
        try:
            os.kill(int((LOGS / 'sua-video.pid').read_text()), 0); dubbing = True
        except (OSError, ValueError):
            dubbing = False
        if dubbing:
            st.warning('Đang lồng tiếng lại một video, đợi xong rồi mới chạy hàng loạt.')
        if st.button(f'▶️ Tải + dịch + lồng tiếng {label}', key='batch_start', width='stretch',
                     disabled=not links or dubbing, type='primary'):
            LINKS.write_text('\n'.join(links) + '\n', encoding='utf-8')
            LOGS.mkdir(exist_ok=True)
            STATUS.unlink(missing_ok=True)
            args = [sys.executable, '-u', str(SCRIPT), '--from-ui', '--res', res]
            if not burn:
                args.append('--no-burn')
            if not dub:
                args.append('--no-dub')
            if keep_orig:
                args.append('--vietsub-goc')
            if rng:
                args += ['--range', rng]
            with LOG.open('a', encoding='utf-8') as log:
                subprocess.Popen(['caffeinate', '-i', *args], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                 stderr=subprocess.STDOUT, start_new_session=True, env=os.environ.copy())
            st.session_state['_batch_was_running'] = True
            import time
            time.sleep(2)
            st.rerun()
        st.caption(f'Làm lần lượt từng video. Kết quả: `{RESULTS}/<tên video>/`. '
                   'Có thể đóng trình duyệt, máy vẫn chạy tiếp.')
    return False
