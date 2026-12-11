"""Tự đăng video lên YouTube (Data API v3, chỉ dùng thư viện chuẩn).
  python youtube_upload.py login          # đăng nhập 1 lần
  python youtube_upload.py upload <mp4>   # đăng 1 video (demo.py tự gọi)
Cấu hình trong ~/.config/ai-video/: youtube-client.json (OAuth client), youtube-token.json,
youtube-dang.json (đã đăng), youtube-privacy.txt (private|unlisted|public, mặc định private).
Chưa có youtube-client.json hoặc chưa đăng nhập thì bỏ qua, không ảnh hưởng việc làm video."""
from portable import flock, spawn_options, venv_python
import http.server, json, os, re, subprocess, sys, time, threading, webbrowser
from pathlib import Path
from unicodedata import normalize
from urllib import request, parse, error

CFG = Path.home() / ".config/ai-video"
CLIENT, TOKEN, DONE = CFG / "youtube-client.json", CFG / "youtube-token.json", CFG / "youtube-dang.json"
SCOPE = "https://www.googleapis.com/auth/youtube"
CONFIG = CFG / "youtube-config.json"
STATE = {"login": "", "url": ""}
PORT = 8765
STUB_MAX = 300_000  # file nhỏ hơn mức này là bản giữ chỗ sau khi xóa


def client():
    data = json.loads(CLIENT.read_text())
    return data.get("installed") or data["web"]


def post(url, data):
    req = request.Request(url, parse.urlencode(data).encode())
    return json.load(request.urlopen(req, timeout=60))


def config():
    cfg = {"auto": True, "privacy": "private", "delete": False}
    try:
        cfg.update(json.loads(CONFIG.read_text()))
    except (OSError, ValueError):
        pass
    cfg["delete"] = bool(cfg["delete"])
    if cfg["privacy"] not in ("private", "unlisted", "public"): cfg["privacy"] = "private"
    return cfg


def set_config(**kw):
    cfg = config(); cfg.update({k: v for k, v in kw.items() if k in cfg})
    CFG.mkdir(parents=True, exist_ok=True); CONFIG.write_text(json.dumps(cfg))
    return config()


def save_client(text):
    data = json.loads(text)
    c = data.get("installed") or data.get("web")
    if not c or "client_id" not in c: raise ValueError("JSON không phải OAuth client.")
    CFG.mkdir(parents=True, exist_ok=True); CLIENT.write_text(json.dumps(data)); CLIENT.chmod(0o600)


def accounts():
    try:
        d = json.loads(TOKEN.read_text())
    except (OSError, ValueError):
        d = {}
    if "refresh_token" in d:  # định dạng cũ
        d = {"active": "cu", "accounts": {"cu": {"refresh_token": d["refresh_token"], "title": "Tài khoản"}}}
    d.setdefault("accounts", {}); d.setdefault("active", "")
    if d["active"] not in d["accounts"]: d["active"] = next(iter(d["accounts"]), "")
    return d


def save_accounts(d):
    CFG.mkdir(parents=True, exist_ok=True); TOKEN.write_text(json.dumps(d)); TOKEN.chmod(0o600)


def choose(acct):
    d = accounts()
    if acct in d["accounts"]: d["active"] = acct; save_accounts(d)


def logout(acct=None):
    d = accounts(); d["accounts"].pop(acct or d["active"], None); save_accounts(d)


def status():
    d = accounts()
    out = {"client": CLIENT.is_file(), "login": bool(d["accounts"]), "message": STATE["login"], **config(),
           "active": d["active"], "accounts": [{"id": k, "title": v.get("title", k)} for k, v in d["accounts"].items()],
           "folders": folders()}
    out["channel"] = d["accounts"].get(d["active"], {}).get("title", "")
    return out


def folders():
    root = Path(__file__).resolve().parents[2] / "Ket-qua"
    return sorted(p.name for p in root.iterdir() if p.is_dir() and "[PL" in p.name) if root.is_dir() else []


def start_login():
    """Trả về URL đăng nhập Google; chờ phản hồi ở nền. Luôn hỏi chọn tài khoản/kênh."""
    c = client()
    got = {}
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = parse.parse_qs(parse.urlsplit(self.path).query)
            got.update({k: v[0] for k, v in q.items()})
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write("<meta charset=utf-8>Xong! Có thể đóng tab này và quay lại VideoLingo.".encode())
        def log_message(self, *a): pass
    srv = http.server.HTTPServer(("127.0.0.1", PORT), H)
    srv.timeout = 300
    redirect = f"http://127.0.0.1:{PORT}"
    url = c["auth_uri"] + "?" + parse.urlencode({"client_id": c["client_id"], "redirect_uri": redirect,
        "response_type": "code", "scope": SCOPE, "access_type": "offline", "prompt": "select_account consent"})
    def wait():
        try:
            STATE["login"] = "Đang chờ đăng nhập trong trình duyệt…"
            srv.handle_request()
            if "code" not in got:
                STATE["login"] = "Đăng nhập chưa xong: " + got.get("error", "hết thời gian chờ"); return
            tok = post(c["token_uri"], {"code": got["code"], "client_id": c["client_id"], "client_secret": c["client_secret"],
                                        "redirect_uri": redirect, "grant_type": "authorization_code"})
            CFG.mkdir(parents=True, exist_ok=True)
            r = request.Request("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
                                headers={"Authorization": "Bearer " + tok["access_token"]})
            items = json.load(request.urlopen(r, timeout=20)).get("items", [])
            if not items: raise RuntimeError("Tài khoản này chưa có kênh YouTube.")
            d = accounts(); d["accounts"][items[0]["id"]] = {"refresh_token": tok["refresh_token"], "title": items[0]["snippet"]["title"]}
            d["active"] = items[0]["id"]; save_accounts(d)
            STATE["login"] = ""
        except Exception as exc:
            STATE["login"] = "Đăng nhập lỗi: " + str(exc)[:120]
        finally:
            srv.server_close()
    threading.Thread(target=wait, daemon=True).start()
    return url


def login():
    url = start_login(); print("Mở trang đăng nhập Google...", flush=True); webbrowser.open(url)
    while STATE["login"].startswith("Đang chờ"): time.sleep(1)
    time.sleep(1); print(STATE["login"] or "Đã đăng nhập YouTube.")


def access_token():
    c = client(); d = accounts()
    return post(c["token_uri"], {"client_id": c["client_id"], "client_secret": c["client_secret"],
        "refresh_token": d["accounts"][d["active"]]["refresh_token"], "grant_type": "refresh_token"})["access_token"]


def api(url, body, auth):
    req = request.Request(url, json.dumps(body).encode(), {**auth, "Content-Type": "application/json; charset=UTF-8"})
    return json.load(request.urlopen(req, timeout=60))


VI_NAMES = CFG / "ten-playlist-vi.json"


def vietnamese_name(name):
    """Tên folder tiếng Trung → tên playlist tiếng Việt (dịch một lần, lưu lại). Lỗi thì giữ tên gốc."""
    if not re.search(r"[\u3400-\u9fff]", name):
        return name
    try:
        saved = json.loads(VI_NAMES.read_text())
    except (OSError, ValueError):
        saved = {}
    if name in saved:
        return saved[name]
    try:
        sys.path.insert(0, str(Path(__file__).parent))
        import demo
        vi = demo.vietnamese_title(name)[:150]
    except Exception as exc:
        print("YouTube: chưa dịch được tên playlist, giữ tên gốc:", exc)
        return name
    saved[name] = vi
    CFG.mkdir(parents=True, exist_ok=True)
    VI_NAMES.write_text(json.dumps(saved, ensure_ascii=False, indent=1))
    return vi


def rename_playlists():
    """Đổi tên các playlist đã tạo từ folder tên tiếng Trung sang tiếng Việt."""
    done = json.loads(DONE.read_text()) if DONE.exists() else {}
    auth = {"Authorization": "Bearer " + access_token()}
    acct = accounts()["active"]
    for key, value in done.items():
        if not key.startswith(f"playlist|{acct}|"):
            continue
        name = re.sub(r"\s*\[PL[^\]]*\]$", "", key.split("|", 2)[2])[:150]
        vi = vietnamese_name(name)
        if vi == name:
            continue
        req = request.Request("https://www.googleapis.com/youtube/v3/playlists?part=snippet", json.dumps(
            {"id": value["id"], "snippet": {"title": vi, "description": vi}}).encode(),
            {**auth, "Content-Type": "application/json; charset=UTF-8"}, method="PUT")
        json.load(request.urlopen(req, timeout=60))
        print("YouTube: đổi tên playlist", name, "→", vi)


def unique_playlist_name(name, auth):
    """Tên đã có trên kênh thì thêm ngày, ví dụ 'Tên 5/12/2026' (thêm số nếu cả tên có ngày cũng trùng)."""
    existing, token = set(), ""
    while True:
        url = "https://www.googleapis.com/youtube/v3/playlists?part=snippet&mine=true&maxResults=50" + (f"&pageToken={token}" if token else "")
        data = json.load(request.urlopen(request.Request(url, headers=auth), timeout=60))
        existing |= {i["snippet"]["title"].strip().casefold() for i in data.get("items", [])}
        token = data.get("nextPageToken")
        if not token: break
    if name.strip().casefold() not in existing: return name
    now = time.localtime()
    dated = f"{name[:130]} {now.tm_mday}/{now.tm_mon}/{now.tm_year}"
    candidate, n = dated, 2
    while candidate.casefold() in existing:
        candidate = f"{dated} ({n})"; n += 1
    return candidate


def delete_uploaded_for_folder(video_dir):
    """Xóa video đã đăng trước đó thuộc thư mục video_dir trên YouTube (tự gỡ khỏi mọi playlist) và xóa khỏi youtube-dang.json."""
    video_dir = Path(video_dir).resolve()
    if not (CLIENT.is_file() and accounts()["accounts"]):
        return 0
    CFG.mkdir(parents=True, exist_ok=True)
    deleted = 0
    with open(CFG / "youtube-dang.lock", "w") as lock:
        fcntl.flock(lock.LOCK_EX)
        done = json.loads(DONE.read_text()) if DONE.exists() else {}
        acct = accounts()["active"]
        prefix = normalize("NFC", f"{acct}|{video_dir}/")
        matches = [k for k in list(done) if normalize("NFC", k).startswith(prefix)]
        if not matches:
            return 0
        auth = {"Authorization": "Bearer " + access_token()}
        for k in matches:
            vid = (done[k] or {}).get("id")
            if vid:
                try:
                    req = request.Request(f"https://www.googleapis.com/youtube/v3/videos?id={vid}", headers=auth, method="DELETE")
                    with request.urlopen(req, timeout=60):
                        pass
                    print(f"YouTube: đã xóa video cũ https://youtu.be/{vid}", flush=True)
                except error.HTTPError as exc:
                    if exc.code == 404:
                        print(f"YouTube: video cũ {vid} không còn trên kênh.", flush=True)
                    else:
                        raise
            done.pop(k, None)
            deleted += 1
        DONE.write_text(json.dumps(done, ensure_ascii=False, indent=1))
    return deleted


def upload(video, force=False):
    video = Path(video).resolve()
    if not (CLIENT.is_file() and accounts()["accounts"]):
        print("YouTube: chưa cài đặt, bỏ qua."); return
    CFG.mkdir(parents=True, exist_ok=True)
    with open(CFG / "youtube-dang.lock", "w") as lock:
        fcntl.flock(lock.LOCK_EX)
        done = json.loads(DONE.read_text()) if DONE.exists() else {}
        acct = accounts()["active"]
        key = normalize("NFC", f"{acct}|{video}")
        known = {normalize("NFC", saved) for saved in done}
        if key in known:
            print("YouTube: đã đăng rồi, bỏ qua."); return
        cfg = config()
        if not cfg["auto"] and not force:
            print("YouTube: tự đăng đang tắt."); return
        privacy = cfg["privacy"]
        stem = video.stem.removesuffix(" - lồng tiếng")
        numbered = re.sub(r" \[[a-f0-9]{20}\]$", "", video.parent.name)
        title = (numbered if re.match(r"\d+ - ", numbered) else stem)[:100]
        meta = {"snippet": {"title": title, "description": stem, "categoryId": "27"},
                "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
        size = video.stat().st_size
        if size < STUB_MAX:
            print("YouTube: file chỉ là bản giữ chỗ (video gốc đã xóa sau khi đăng), bỏ qua."); return
        auth = {"Authorization": "Bearer " + access_token()}
        init = request.Request("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
            json.dumps(meta).encode(), {**auth, "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
        loc = request.urlopen(init, timeout=60).headers["Location"]
        for attempt in range(5):
            try:
                with open(video, "rb") as f:
                    req = request.Request(loc, f, {"Content-Type": "video/mp4", "Content-Length": str(size)}, method="PUT")
                    resp = json.load(request.urlopen(req, timeout=3600))
                break
            except (error.URLError, OSError) as exc:
                if isinstance(exc, error.HTTPError) and exc.code < 500: raise
                time.sleep(10 * (attempt + 1))
        else:
            raise RuntimeError("Upload lỗi mạng")
        done[key] = {"id": resp["id"], "privacy": privacy}
        DONE.write_text(json.dumps(done, ensure_ascii=False, indent=1))
        print(f"YouTube: đã đăng ({privacy}) https://youtu.be/{resp['id']}")
        folder = video.parent.parent.name
        if "[PL" in folder:  # video thuộc playlist: tạo playlist cùng tên thư mục (bỏ [PL…]) rồi thêm vào
            try:
                pkey = normalize("NFC", f"playlist|{acct}|{folder}")
                pkey = next((saved for saved in done if normalize("NFC", saved) == pkey), pkey)
                if pkey not in done:
                    name = re.sub(r"\s*\[PL[^\]]*\]$", "", folder)[:150]
                    name = unique_playlist_name(vietnamese_name(name), auth)
                    done[pkey] = {"id": api("https://www.googleapis.com/youtube/v3/playlists?part=snippet,status",
                        {"snippet": {"title": name, "description": name}, "status": {"privacyStatus": privacy}}, auth)["id"]}
                api("https://www.googleapis.com/youtube/v3/playlistItems?part=snippet", {"snippet": {
                    "playlistId": done[pkey]["id"], "resourceId": {"kind": "youtube#video", "videoId": resp["id"]}}}, auth)
                DONE.write_text(json.dumps(done, ensure_ascii=False, indent=1))
                print("YouTube: đã thêm vào playlist.")
            except error.HTTPError as exc:
                print("YouTube: lỗi playlist", exc.code, exc.read().decode()[:200])
        if cfg["delete"] and resp.get("status", {}).get("uploadStatus") in ("uploaded", "processed"):
            try:
                replace_with_stub(video)
                print("YouTube: đã xóa video trên máy (giữ file giữ chỗ nhỏ + phụ đề).")
            except Exception as exc:
                print("YouTube: chưa xóa được video trên máy:", exc)


def replace_with_stub(video):
    """Xóa video thật nhưng để lại file giữ chỗ nhỏ cùng tên, để VideoLingo vẫn biết link này đã làm xong và không làm lại."""
    import shutil
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "VideoLingo"))
    from runtime_libraries import configure_ffmpeg
    configure_ffmpeg(required=True)  # đặt ffmpeg của VideoLingo vào PATH
    ffmpeg = shutil.which("ffmpeg")
    temp = video.with_name(video.name + ".stub.mp4")
    subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=160x90:d=1:r=10",
                    "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "1", "-c:v", "libx264", "-c:a", "aac",
                    "-shortest", str(temp)], check=True, timeout=60)
    if temp.stat().st_size >= STUB_MAX: raise RuntimeError("stub quá lớn")
    os.replace(temp, video)


def upload_folder(name):
    root = Path(__file__).resolve().parents[2] / "Ket-qua" / name
    if root.parent.name != "Ket-qua" or not root.is_dir(): raise ValueError("Thư mục không hợp lệ.")
    failed = []
    for video in sorted(root.glob("*/*.mp4")):
        try:
            upload(video)
        except error.HTTPError as exc:
            if exc.code < 500:
                raise
            print(f"YouTube: {video.parent.name} gặp lỗi HTTP {exc.code}; tiếp tục video kế.", flush=True)
            failed.append(video.parent.name)
        except (error.URLError, TimeoutError) as exc:
            print(f"YouTube: {video.parent.name} gặp lỗi kết nối: {exc}; tiếp tục video kế.", flush=True)
            failed.append(video.parent.name)
    if failed:
        raise RuntimeError("Chưa đăng được: " + ", ".join(failed))


def start_folder(name):
    if name not in folders(): raise ValueError("Chọn một playlist trong danh sách.")
    log = open(Path(__file__).resolve().parents[2] / "logs/youtube-upload.log", "ab")
    subprocess.Popen([venv_python(Path(__file__).resolve().parents[2] / "VideoLingo"), __file__, "folder", name], stdin=subprocess.DEVNULL, stdout=log,
                     stderr=subprocess.STDOUT, **spawn_options())


if __name__ == "__main__":
    try:
        cmd = sys.argv[1]
        if cmd == "login":
            login()
        elif cmd == "folder":
            upload_folder(sys.argv[2])
        elif cmd == "rename":
            rename_playlists()
        elif cmd == "delete":
            delete_uploaded_for_folder(sys.argv[2])
        else:
            upload(sys.argv[2], force="--force" in sys.argv[3:])
    except error.HTTPError as exc:
        print("YouTube lỗi:", exc.code, exc.read().decode()[:300]); sys.exit(1)
    except Exception as exc:
        print("YouTube lỗi:", exc); sys.exit(1)
