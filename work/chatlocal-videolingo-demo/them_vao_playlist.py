"""Thêm vào playlist YouTube các video đã đăng rời nhưng sau đó được dời vào thư mục playlist [PL…] trong Ket-qua."""
from portable import flock
import json, re, sys, unicodedata as u
from pathlib import Path
from urllib import request
sys.path.insert(0, str(Path(__file__).parent))
import youtube_upload as yt

def nfc(s): return u.normalize("NFC", s)

with open(yt.CFG / "youtube-dang.lock", "w") as lock:
    fcntl.flock(lock.LOCK_EX)
    done = json.loads(yt.DONE.read_text()); acct = yt.accounts()["active"]; privacy = yt.config()["privacy"]
    auth = {"Authorization": "Bearer " + yt.access_token()}
    names = {nfc(Path(k.split("|", 1)[1]).name): v["id"] for k, v in done.items()
             if not k.startswith("playlist|") and k.startswith(acct + "|")}
    root = Path(__file__).resolve().parents[2] / "Ket-qua"
    for folder in sorted(p for p in root.iterdir() if p.is_dir() and "[PL" in p.name):
        if sys.argv[1:] and not any(a in folder.name for a in sys.argv[1:]): continue
        pkey = f"playlist|{acct}|{folder.name}"
        if pkey not in done:
            continue  # chưa có playlist YouTube nào cho thư mục này
        pid = done[pkey]["id"]
        have, token = set(), ""
        while True:
            url = f"https://www.googleapis.com/youtube/v3/playlistItems?part=contentDetails&maxResults=50&playlistId={pid}" + (f"&pageToken={token}" if token else "")
            data = json.load(request.urlopen(request.Request(url, headers=auth), timeout=60))
            have |= {i["contentDetails"]["videoId"] for i in data.get("items", [])}
            token = data.get("nextPageToken")
            if not token: break
        for video in sorted(folder.glob("*/*.mp4")):
            vid = names.get(nfc(video.name))
            if vid and vid not in have:
                yt.api("https://www.googleapis.com/youtube/v3/playlistItems?part=snippet", {"snippet": {
                    "playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": vid}}}, auth)
                have.add(vid); print("Đã thêm", video.parent.name)
