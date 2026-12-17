"""Bát Tự on the board -> small Vietnamese box in a corner of the dubbed video.

Claude only TRANSCRIBES the Chinese characters it sees (Can, Chi, năm đại vận); the Vietnamese text is
built here from fixed tables and the result is sanity-checked (can/chi parity, month stem), so a wrong
reading is flagged instead of invented.

usage: python bat_tu_overlay.py VIDEO OUT.ass [--every 60] [--model sonnet] [--start 0] [--end 0]
"""
from portable import find_tool
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CAN = {"甲": "Giáp", "乙": "Ất", "丙": "Bính", "丁": "Đinh", "戊": "Mậu", "己": "Kỷ", "庚": "Canh", "辛": "Tân", "壬": "Nhâm", "癸": "Quý"}
CHI = {"子": "Tý", "丑": "Sửu", "寅": "Dần", "卯": "Mão", "辰": "Thìn", "巳": "Tỵ", "午": "Ngọ", "未": "Mùi", "申": "Thân", "酉": "Dậu", "戌": "Tuất", "亥": "Hợi"}
CAN_LIST, CHI_LIST = list(CAN), list(CHI)
TRU = ["Năm", "Tháng", "Ngày", "Giờ"]
CODEX_CHART_MODEL = "gpt-6.2-sol"


def chart_guide():
    """Hướng dẫn đọc lá số lấy từ máy chủ sửa dịch (cần key); chỉ giữ trong bộ nhớ."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "VideoLingo"))
    from core import fixes
    return fixes.chart_guide()


def valid_pair(can, chi):
    """Can and Chi must share yin/yang (甲子 yes, 甲丑 no)."""
    return CAN_LIST.index(can) % 2 == CHI_LIST.index(chi) % 2


def month_stem_ok(year_can, month_can, month_chi):
    """Ngũ hổ độn: the stem of the Dần month follows the year stem."""
    first = (CAN_LIST.index(year_can) % 5) * 2 + 2   # stem index of 寅 month
    offset = (CHI_LIST.index(month_chi) - 2) % 12
    return CAN_LIST[(first + offset) % 10] == month_can


def hour_stem_ok(day_can, hour_can, hour_chi):
    def expected(day):
        first = (CAN_LIST.index(day) % 5) * 2        # stem index of 子 hour
        return CAN_LIST[(first + CHI_LIST.index(hour_chi)) % 10]
    if expected(day_can) == hour_can:
        return True
    # Late Tý (23:00-24:00) takes the stem of the NEXT day.
    return hour_chi == "子" and expected(CAN_LIST[(CAN_LIST.index(day_can) + 1) % 10]) == hour_can


def normalize(entry):
    """Validate one transcription; return (key, text_lines, problems) or None when no chart."""
    if not entry or not entry.get("co"):
        return None
    cans, chis = entry.get("can") or [], entry.get("chi") or []
    if len(cans) != 4 or len(chis) != 4 or any(c not in CAN for c in cans) or any(c not in CHI for c in chis):
        return None
    problems = []
    for name, can, chi in zip(TRU, cans, chis):
        if not valid_pair(can, chi):
            problems.append(f"{name} {CAN[can]} {CHI[chi]} lệch âm dương")
    if not month_stem_ok(cans[0], cans[1], chis[1]):
        problems.append("Can tháng không khớp Can năm")
    if not hour_stem_ok(cans[2], cans[3], chis[3]):
        problems.append("Can giờ không khớp Can ngày")
    sex = {"坤": "nữ", "乾": "nam"}.get(entry.get("gioi_tinh") or "", "")
    head = "Bát Tự" + (f" ({sex})" if sex else "")
    pillars = " · ".join(f"{name} {CAN[c]} {CHI[h]}" for name, c, h in zip(TRU, cans, chis))
    lines = [head, pillars]
    luck = []
    for item in entry.get("dai_van") or []:
        cc = str(item.get("can_chi", ""))
        if len(cc) == 2 and cc[0] in CAN and cc[1] in CHI:
            year = item.get("nam")
            luck.append(f"{CAN[cc[0]]} {CHI[cc[1]]}" + (f" ({year})" if isinstance(year, int) else ""))
    if luck:
        lines.append("Đại vận: " + " → ".join(luck))
    if problems:
        lines.append("(đọc từ hình, chưa chắc: " + "; ".join(problems) + ")")
    key = "".join(cans) + "".join(chis)
    return key, lines, problems


PROMPT = (
    "Các ảnh trong thư mục này là khung hình từ video bài giảng mệnh lý (thầy viết trên bảng). "
    "Tên tệp tNNNNN.jpg có NNNNN là giây trong video. Hãy dùng công cụ Read mở từng ảnh. "
    "Với mỗi ảnh, nếu trên bảng có VIẾT lá số Bát Tự (đủ bốn trụ: hàng Thiên Can trên và hàng Địa Chi dưới), "
    "chép lại CHÍNH XÁC từng chữ Hán nhìn thấy, không suy đoán, không sửa cho hợp lý. Nếu thấy chữ 坤 hoặc 乾 thì ghi giới tính. "
    "Nếu có hàng đại vận (can chi kèm năm bên trên) thì chép từng cặp kèm năm. Nếu ảnh không có lá số hoặc chữ không đọc rõ thì co=false. "
    "Trả về DUY NHẤT một mảng JSON, mỗi lá số trong ảnh một phần tử. Nếu chỉ thấy một lá số ghi 'mot', "
    "nếu có hai lá số, trả từng bộ riêng với 'trai' và 'phai'. Ảnh không có lá số trả một phần tử co=false. "
    '{"t": giây, "co": true/false, "vi_tri": "mot", "gioi_tinh": "坤" hoặc "乾" hoặc "", "can": ["năm","tháng","ngày","giờ"] (chữ Hán), '
    '"chi": ["năm","tháng","ngày","giờ"] (chữ Hán), "dai_van": [{"can_chi": "辛卯", "nam": 2008}]}. '
    "Thứ tự trụ là Năm, Tháng, Ngày, Giờ từ trái sang phải."
)


def run_claude(directory, files, model):
    claude = find_tool("claude")
    prompt = PROMPT + "\nCác tệp: " + ", ".join(files)
    result = subprocess.run(
        [claude, "-p", "--output-format", "json", "--model", model, "--allowedTools", "Read",
         "--no-session-persistence"],
        input=prompt, capture_output=True, text=True, timeout=900, cwd=directory,
    )
    reply = json.loads(result.stdout)
    if reply.get("is_error"):
        raise RuntimeError(str(reply.get("result"))[:200])
    text = str(reply.get("result") or "")
    rows = json.loads(text[text.index("["):text.rindex("]") + 1])
    usage = reply.get("usage") or {}
    spent = sum(int(usage.get(k) or 0) for k in
                ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))
    return rows, spent


def run_gemini(directory, files, model="gemini-4-carbon-medium", effort=None):
    text = gemini_image_text(directory, files, PROMPT.replace("Hãy dùng công cụ Read mở từng ảnh. ", ""), model, effort=effort)
    rows = json.loads(text[text.index("["):text.rindex("]") + 1])
    return rows, 0


def run_gemini_safe(directory, files, model="gemini-4-carbon-medium"):
    try:
        return run_gemini(directory, files, model=model)
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
        if len(files) > 1:
            print(f"Gemini chậm/lỗi ở nhóm {files[0]}..{files[-1]} ({exc}). Tách đọc từng ảnh.", flush=True)
            all_rows, total_used = [], 0
            for name in files:
                rows, used = run_gemini_safe(directory, [name], model=model)
                all_rows.extend(rows)
                total_used += used
            return all_rows, total_used
        raise


def gemini_image_text(directory, files, prompt, model="gemini-4-carbon-medium", *, schema=None, effort=None):
    gemini = find_tool("agy", "/Applications/Gemini.app/Contents/Helpers/agy")
    prompt = chart_guide() + "\n" + prompt + "\nẢnh theo thứ tự: " + " ".join("@" + name for name in files)
    options = ["--json-schema", json.dumps(schema)] if schema else []
    # Tên model như gemini-4-carbon-medium đã gồm mức suy luận; thêm --effort sẽ báo xung đột.
    if effort and not model.endswith(("-low", "-medium", "-high", "-xhigh")):
        options += ["--effort", effort]
    time_limit = "360s"
    with tempfile.TemporaryDirectory(prefix="videolingo-anh-la-so-") as work:
        for name in files:
            shutil.copyfile(Path(directory) / name, Path(work) / name)
        result = subprocess.run(
            [gemini, "--model", model, "--disable-slash-commands",
             "--output-format", "json", "--print-timeout", time_limit, *options, "-p=" + prompt],
            capture_output=True, text=True, timeout=400, cwd=work, stdin=subprocess.DEVNULL,
        )
    try:
        reply = json.loads(result.stdout)
    except ValueError:
        raise RuntimeError(f"Gemini trả mã {result.returncode}, phản hồi chưa đúng JSON.") from None
    if result.returncode:
        detail = str(reply.get("error") or result.stderr or "Lệnh Gemini thất bại.").splitlines()[0][:300]
        raise RuntimeError(detail)
    if reply.get("status") != "SUCCESS":
        raise RuntimeError(f"Gemini trả trạng thái {reply.get('status')}.")
    if schema and isinstance(reply.get("structured_output"), dict):
        return json.dumps(reply["structured_output"], ensure_ascii=False)
    if not str(reply.get("response") or "").strip():
        raise RuntimeError("Gemini kết thúc lượt đọc ảnh nhưng chưa trả dữ liệu.")
    return str(reply["response"])


def run_codex(directory, files, model=CODEX_CHART_MODEL):
    """Same job through the Codex CLI of the ChatGPT app (uses the ChatGPT quota, not Claude's)."""
    codex = find_tool("codex", "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex")
    cmd = [codex, "--ask-for-approval", "never", "exec", "--ignore-user-config", "--ephemeral", "--skip-git-repo-check",
           "-s", "read-only", "--disable", "shell_tool", "-m", model,
           "-c", 'model_reasoning_effort="low"', "-c", 'web_search="disabled"', "--json"]
    for name in files:
        cmd += ["-i", str(Path(directory) / name)]
    prompt = (chart_guide() + "\n" + PROMPT.replace("Hãy dùng công cụ Read mở từng ảnh. ", "Các ảnh được đính kèm theo đúng thứ tự tên tệp sau. ")
              + "\nCác tệp theo thứ tự: " + ", ".join(files))
    cmd.append("-")
    result = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=900, cwd=directory)
    result.check_returncode()
    messages = [event["item"]["text"] for event in map(json.loads, (l for l in result.stdout.splitlines() if l.startswith("{")))
                if event.get("type") == "item.completed" and event["item"]["type"] == "agent_message"]
    if not messages:
        raise RuntimeError("Codex không trả kết quả")
    text = messages[-1]
    rows = json.loads(text[text.index("["):text.rindex("]") + 1])
    usage = {}
    for line in result.stdout.splitlines():
        if line.startswith("{") and '"turn.completed"' in line:
            usage = json.loads(line).get("usage") or {}
    return rows, int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0)


def sample_frames(video, directory, every, start, end):
    import cv2
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
    width, height = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    end = min(end or total, total)
    names, t = [], start
    while t < end:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if ok:
            if frame.shape[1] > 1920:
                h = int(frame.shape[0] * 1920 / frame.shape[1])
                frame = cv2.resize(frame, (1920, h))
            name = f"t{int(t):05d}.jpg"
            cv2.imwrite(str(Path(directory) / name), frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
            names.append(name)
        t += every
    cap.release()
    return names, total, width, height


def ts(seconds):
    cs = int(round(seconds * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def write_ass(path, segments, width, height):
    size = max(12, round(height * 0.024))
    margin = round(width * 0.012)
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,"
        "ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
        f"Style: BatTu,Arial Unicode MS,{size},&H00FFFFFF,&H00FFFFFF,&H99000000,&H99000000,0,0,0,0,100,100,0,0,3,4,0,9,{margin},{margin},{margin},1",
        "", "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]
    for start, end, text_lines in segments:
        text = "\\N".join(line.replace("{", "(").replace("}", ")") for line in text_lines)
        lines.append(f"Dialogue: 0,{ts(start)},{ts(end)},BatTu,,0,0,0,,{text}")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_time(value):
    if isinstance(value, (int, float)):
        return float(value)
    parts = [float(x) for x in str(value).split(":")]
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + part
    return seconds


def grid_events(entry, start, end, width, height, *, corner_left=False):
    """ASS events of one chart: 4 Thiên Can on top, 4 Địa Chi below, then the đại vận the same way."""
    cans, chis = entry["can"], entry["chi"]
    luck = [x for x in entry.get("dai_van") or [] if len(str(x.get("can_chi", ""))) == 2]
    columns = max(4, len(luck))
    cw = round(height * 0.075)
    pad = round(height * 0.012)
    margin = round(width * 0.012)
    f_small, f_han, f_vi = round(height * 0.018), round(height * 0.030), round(height * 0.030)
    panel_w = columns * cw + 2 * pad
    x_left = margin if corner_left else width - margin - panel_w
    x_right = x_left + panel_w
    y = margin
    ev, rows = [], []

    def text(cx, cy, value, size, color="FFFFFF", bold=0):
        rows.append(f"Dialogue: 1,{ts(start)},{ts(end)},BatTu,,0,0,0,,{{\\an5\\pos({cx},{cy})\\fs{size}\\b{bold}\\1c&H{color}&}}{value}")

    def grid(y0, top, bottom, names=None, notes=None):
        """top/bottom: lists of Can/Chi chars. Returns the y after the block."""
        yy = y0
        shift = round((columns - len(top)) * cw / 2)
        if names:
            for i, name in enumerate(names):
                text(x_left + pad + shift + round((i + 0.5) * cw), yy + f_small // 2, name, f_small, "AAAAAA")
            yy += f_small + 2
        for chars, table in ((top, CAN), (bottom, CHI)):
            for i, ch in enumerate(chars):
                cx = x_left + pad + shift + round((i + 0.5) * cw)
                text(cx, yy + f_vi // 2 + 2, table.get(ch, "?"), f_vi, "FFFFFF", 1)
            yy += f_vi + 6
        return yy

    sex = {"坤": "nữ", "乾": "nam"}.get(entry.get("gioi_tinh") or "", "")
    text(x_left + panel_w // 2, y + pad + f_small // 2, "Bát Tự" + (f" ({sex})" if sex else ""), f_small + 2, "FFE08A", 1)
    y += pad + f_small + 4
    y = grid(y, cans, chis, names=TRU)
    if luck:
        y += 2
        text(x_left + panel_w // 2, y + f_small // 2, "Đại vận", f_small + 2, "FFE08A", 1)
        y += f_small + 4
        notes = [str(x.get("nam") or "") for x in luck]
        for i, note in enumerate(notes):
            if note:
                text(x_left + pad + round((i + 0.5) * cw), y + f_small // 2, note, f_small, "AAAAAA")
        y += f_small + 2
        y = grid(y, [x["can_chi"][0] for x in luck], [x["can_chi"][1] for x in luck])
    y_bottom = y + pad
    box = (f"Dialogue: 0,{ts(start)},{ts(end)},BatTu,,0,0,0,,{{\\an7\\pos(0,0)\\1c&H000000&\\1a&H55&\\bord0\\shad0\\p1}}"
           f"m {x_left} {margin} l {x_right} {margin} l {x_right} {y_bottom} l {x_left} {y_bottom}{{\\p0}}")
    ev.append(box)
    ev.extend(rows)
    return ev


def render_examples(json_path, out, width, height, *, corner_left=False):
    entries = json.loads(Path(json_path).read_text(encoding="utf-8"))
    header = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,"
        "ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
        "Style: BatTu,Arial Unicode MS,20,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1",
        "", "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]
    events, notes = [], []
    for entry in entries:
        start, end = parse_time(entry["start"]), parse_time(entry["end"])
        parsed = normalize({"co": True, **entry})
        if parsed is None:
            raise SystemExit(f"Lá số lúc {entry['start']} có chữ không phải Can/Chi hợp lệ.")
        if parsed[2]:
            notes.append(f"{entry['start']}: " + "; ".join(parsed[2]))
        events.extend(grid_events(entry, start, end, width, height, corner_left=corner_left))
    Path(out).write_text("\n".join(header + events) + "\n", encoding="utf-8")
    print(f"{len(entries)} lá số -> {out}")
    for note in notes:
        print("  Lưu ý (theo bảng, chưa chắc):", note)


CAN_CHI_CHARS = "".join(CAN) + "".join(CHI)
HINT = re.compile("坤造|乾造|坤命|乾命|大运|大運|八字|四柱|命造|排盘|排盤|女命|男命|生辰")


def candidate_times(srt_path, min_gap=90):
    """Seconds where the lecture likely introduces a chart: the cue names it or spells several Can/Chi."""
    text = Path(srt_path).read_text(encoding="utf-8-sig")
    times = []
    for block in text.replace("\r", "").split("\n\n"):
        lines = block.strip().split("\n")
        if len(lines) < 3 or "-->" not in lines[1]:
            continue
        zh = " ".join(lines[2:])
        count = sum(ch in CAN_CHI_CHARS for ch in zh)
        if HINT.search(zh) or count >= 5:
            h, m, rest = lines[1].split("-->")[0].strip().split(":")
            times.append(int(h) * 3600 + int(m) * 60 + float(rest.replace(",", ".")))
    merged = []
    for t in sorted(times):
        if not merged or t - merged[-1] >= min_gap:
            merged.append(t)
    return merged


def sample_at(video, directory, times, *, board=None):
    import cv2
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
    width, height = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    names = []
    for t in sorted({int(x) for x in times if 0 <= x < total}):
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if ok:
            if board:
                w, h = board["size"]
                left, top, right, bottom = board["rect"]
                frame = frame[top * height // h:bottom * height // h, left * width // w:right * width // w]
            limit = 1200 if board else 1920
            if frame.shape[1] > limit:
                frame = cv2.resize(frame, (limit, int(frame.shape[0] * limit / frame.shape[1])))
            name = f"t{t:05d}.jpg"
            cv2.imwrite(str(Path(directory) / name), frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
            names.append(name)
    cap.release()
    return names, total, width, height


def read_bazi_frames(directory, names, batch, backend, model, cache, *, reuse_frames=False):
    found = {"mot": {}, "trai": {}, "phai": {}}
    spent = 0
    cached = json.loads(cache.read_text()) if cache and cache.is_file() else {}
    if reuse_frames:
        # The batching can change when two board states are grouped together.
        # A prior successful reading is still evidence for the same frame.
        by_frame = {}
        for rows in cached.values():
            batch_rows = {}
            for row in rows:
                if isinstance(row, dict) and type(row.get("t")) is int:
                    batch_rows.setdefault(f"t{row['t']:05d}.jpg", []).append(row)
            by_frame.update(batch_rows)
        for name in names:
            for row in by_frame.get(name, []):
                side = row.get("vi_tri")
                found[side if side in ("mot", "trai", "phai") else "mot"][row["t"]] = row
        names = [name for name in names if name not in by_frame]
    active_backend = backend
    for i in range(0, len(names), batch):
        chunk = names[i:i + batch]
        key = ",".join(chunk)
        if key in cached:
            rows, used = cached[key], 0
        elif active_backend == "deepseek":
            import translation_api
            prompt = PROMPT.replace("Hãy dùng công cụ Read mở từng ảnh. ", "")
            text = translation_api.answer(prompt + "\n" + json.dumps(chunk), images=[directory / f for f in chunk])
            rows = json.loads(text[text.index("["):text.rindex("]") + 1])
            used = 0
        elif active_backend in ("gemini", "codex"):
            runners = {"gemini": run_gemini_safe, "codex": run_codex, "claude": lambda d, c: run_claude(d, c, model)}
            names_vi = {"gemini": "Gemini", "codex": "ChatGPT", "claude": "Claude"}
            order = [active_backend] + [e for e in ("codex", "claude") if e != active_backend]
            rows = None
            for pos, engine in enumerate(order):
                try:
                    rows, used = runners[engine](directory, chunk)
                    active_backend = engine
                    break
                except (OSError, subprocess.SubprocessError, ValueError, RuntimeError, KeyError) as exc:
                    nxt = order[pos + 1:]
                    print(f"{names_vi[engine]} lỗi ở {chunk[0]}..{chunk[-1]} ({str(exc)[:200]})."
                          + (f" Chuyển sang {names_vi[nxt[0]]}." if nxt else ""), flush=True)
                    if not nxt:
                        raise  # cả ba lỗi: bước gọi sẽ bỏ qua, video vẫn chạy
        else:
            rows, used = run_claude(directory, chunk, model)
        if reuse_frames:
            requested = {int(Path(name).stem[1:]) for name in chunk}
            rows = [row for row in rows if isinstance(row, dict) and type(row.get("t")) is int and row["t"] in requested]
        if cache and key not in cached:
            cached[key] = rows
            write_bazi_json(cache, cached)
        spent += used
        for row in rows:
            if isinstance(row, dict) and type(row.get("t")) is int:
                side = row.get("vi_tri")
                found[side if side in ("mot", "trai", "phai") else "mot"][row["t"]] = row
    return found, spent


def write_bazi_json(path, value):
    path = Path(path)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    temp.replace(path)


def detect_grouped_bazi(video, out_json, model, batch, backend, evidence_dir):
    from bat_tu_groups import STEP, grouped_board_frames

    directory = Path(evidence_dir)
    directory.mkdir(parents=True, exist_ok=True)
    plan = grouped_board_frames(video, directory)
    if plan is None:
        print("Chưa xác minh được vị trí bảng Bát Tự. Giữ hình gốc.", flush=True)
        write_bazi_json(out_json, [])
        return [], 0
    times = sorted({t for group in plan["groups"] for t in group["samples"]})
    print(f"Dò tại máy: {len(plan['groups'])} trạng thái bảng, tối đa {len(times)} khung trước khi so bốn trụ.", flush=True)
    names, duration, _, _ = sample_at(video, directory, times, board=plan)
    names_by_time = {int(Path(name).stem[1:]): name for name in names}
    cache = directory / "du-lieu-doc-anh.json"
    representatives = {group["samples"][0] for group in plan["groups"]}
    readings, spent = read_bazi_frames(directory, [names_by_time[t] for t in sorted(representatives & names_by_time.keys())],
                                       batch, backend, model, cache, reuse_frames=True)
    by_pillars = {}
    for group in plan["groups"]:
        first = group["samples"][0]
        identity = []
        incomplete = False
        for side, found in readings.items():
            row = found.get(first)
            parsed = normalize(row)
            if parsed and not parsed[2]:
                identity.append((side, parsed[0]))
            elif row and row.get("co"):
                incomplete = True
        if identity:
            # Only share intervals when every visible set is understood and
            # all eight characters agree for each position on the board.
            key = (tuple(identity), first if incomplete else None)
            by_pillars.setdefault(key, []).append(group)
        elif first in names_by_time:
            print(f"{first}s: chưa đọc đủ bốn trụ từ khung đại diện.", flush=True)

    pairs = []
    for groups in by_pillars.values():
        if len(groups) > 1:
            # Two independent representative frames already agree. Use the
            # later one as the corroborating frame instead of sending more.
            stamps = [group["samples"][0] for group in groups[:2]]
        else:
            stamps = groups[0]["samples"]
        pairs.append((stamps, groups))
    checks = {stamps[1] for stamps, _ in pairs} - representatives
    corroboration, used = read_bazi_frames(directory, [names_by_time[t] for t in sorted(checks & names_by_time.keys())],
                                            batch, backend, model, cache, reuse_frames=True)
    spent += used
    for side, found in readings.items():
        found.update(corroboration[side])
    print(f"So bốn trụ: {len(representatives)} khung đại diện, chọn thêm {len(checks)} khung để đối chiếu.", flush=True)

    entries = []
    for stamps, groups in pairs:
        for side, found in readings.items():
            if not any(t in found for t in stamps):
                continue
            confirmed = confirmed_ranges(stamps, found, duration, STEP, True, side)
            for chart in confirmed:
                if chart["start"] != stamps[0]:
                    continue
                entries.extend({**chart, "start": start, "end": end}
                               for group in groups for start, end in group["intervals"])
    entries.sort(key=lambda row: (row["start"], row["vi_tri"]))
    # Nếu thầy vẫn đang giảng trên cùng bảng đó (không có khoảng trống xóa bảng) nhưng vẽ thêm
    # quá nhiều vòng tròn/nét gạch khiến AI đọc khung sau bị co=false, giữ nguyên lá số trước đó.
    covered = {(row["start"], row["end"]) for row in entries}
    for group in sorted(plan["groups"], key=lambda g: g["intervals"][0][0]):
        first = group["samples"][0]
        if any(normalize(found.get(first)) for found in readings.values()):
            continue
        for start, end in group["intervals"]:
            if (start, end) in covered:
                continue
            prev_ends = [row["end"] for row in entries if row["end"] <= start <= row["end"] + 18]
            if not prev_ends:
                continue
            target_end = max(prev_ends)
            for row in entries:
                if row["end"] == target_end:
                    row["end"] = end
            covered.add((start, end))
    spent += recover_missing_charts(entries, readings, plan, names_by_time, directory, batch, backend, model)
    entries.sort(key=lambda row: (row["start"], row["vi_tri"]))
    write_bazi_json(out_json, entries)
    return entries, spent


def recover_missing_charts(entries, readings, plan, names_by_time, directory, batch, backend, model):
    """Khi một khung thấy hai lá số mà kết quả cuối chỉ có một lá: cho model còn lại
    (ChatGPT <-> Gemini) đọc lại đúng khung đó; chỉ nhận lá thiếu khi đọc đủ bốn trụ và không lệch quy tắc.
    Nếu vẫn thiếu thì ghi cảnh báo rõ ràng, không đoán."""
    spent = 0
    other = "deepseek" if backend == "deepseek" else "claude" if backend == "codex" else "codex"
    cache = Path(directory) / f"du-lieu-doc-anh-lan-2-{other}.json"
    for group in plan["groups"]:
        first = group["samples"][0]
        if first not in names_by_time:
            continue
        seen = {side for side, found in readings.items() if (found.get(first) or {}).get("co")}
        if len(seen) < 2:
            continue
        for start, end in group["intervals"]:
            have = {row["vi_tri"] for row in entries if row["start"] < end and row["end"] > start}
            missing = seen - have
            if not missing:
                continue
            print(f"{start}-{end}s: khung {first}s thấy {len(seen)} lá số nhưng mới có {len(have)}. "
                  f"Nhờ {other} đọc lại.", flush=True)
            again, used = read_bazi_frames(directory, [names_by_time[first]], batch, other, model, cache)
            spent += used
            for side in sorted(missing):
                row = (again.get(side) or {}).get(first)
                parsed = normalize(row)
                if parsed and not parsed[2]:
                    entries.append({"start": start, "end": end, "gioi_tinh": row.get("gioi_tinh") or "",
                                    "can": row["can"], "chi": row["chi"], "dai_van": row.get("dai_van") or [],
                                    "vi_tri": side, "nguon": "doc-lai-1-khung"})
                    print(f"{start}-{end}s: đã bổ sung lá số {side}.", flush=True)
                else:
                    print(f"CẢNH BÁO {start}-{end}s: thiếu lá số {side}, hai model chưa đọc khớp. Kiểm tra tay.", flush=True)
    return spent


def auto_detect(video, srt_path, out_json, model="sonnet", every=300, max_frames=36, batch=6,
                backend="gemini", *, evidence_dir=None, grouped=False):
    """Find the charts the lecturer writes: frames near cue hints plus a sparse uniform sample.
    Writes OUT_JSON as [{start, end, gioi_tinh, can, chi, dai_van}] and returns (entries, tokens)."""
    if grouped:
        return detect_grouped_bazi(video, out_json, model, batch, backend, evidence_dir)
    import cv2
    cap = cv2.VideoCapture(str(video))
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT) / (cap.get(cv2.CAP_PROP_FPS) or 25)
    cap.release()
    wanted = []
    for t in candidate_times(srt_path) if srt_path and Path(srt_path).is_file() else []:
        wanted += [t + 5, t + 30]
    wanted = sorted(set(int(x) for x in wanted))
    uniform = list(range(2 if evidence_dir else 60, int(total), every))
    times = sorted(set(wanted + uniform))
    strict = backend in ("codex", "deepseek") or evidence_dir is not None
    if strict and 1 < max_frames < len(times):
        step = (len(times) - 1) / (max_frames - 1)
        times = [times[round(i * step)] for i in range(max_frames)]
    else:
        times = wanted[:max_frames] if len(wanted) >= max_frames else times[:max_frames]
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(evidence_dir) if evidence_dir else Path(temp)
        directory.mkdir(parents=True, exist_ok=True)
        names, total, width, height = sample_at(video, directory, times)
        cache = directory / "du-lieu-doc-anh.json" if evidence_dir else None
        found, spent = read_bazi_frames(directory, names, batch, backend, model, cache)
    stamps = sorted(int(n[1:6]) for n in names)
    entries = []
    for side, readings in found.items():
        if readings:
            entries.extend(confirmed_ranges(stamps, readings, total, every, strict, side))
    entries.sort(key=lambda row: (row["start"], row["vi_tri"]))
    write_bazi_json(out_json, entries)
    return entries, spent


def _luck_score(items):
    valid = [x for x in (items or []) if isinstance(x, dict) and len(str(x.get("can_chi", ""))) == 2]
    return (len(valid), sum(1 for x in valid if isinstance(x.get("nam"), int)))


def confirmed_ranges(stamps, found, total, every, strict, side):
    entries, current = [], None
    for index, t in enumerate(stamps):
        parsed = normalize(found.get(t))
        nxt = stamps[index + 1] if index + 1 < len(stamps) else min(total, t + every)
        if parsed is None or (strict and parsed[2]):
            if current:
                entries.append(current)
                current = None
            continue
        key = parsed[0]
        row = found[t]
        if current and len(key) == len(current["key"]) and (
            current["key"] == key or (not strict and sum(a != b for a, b in zip(current["key"], key)) == 1)
        ):
            # The same chart read once with one wrong character: keep the reading that passes the checks.
            if parsed[2] == [] and normalize({"co": True, **current})[2]:
                current.update({"can": row["can"], "chi": row["chi"], "key": key, "gioi_tinh": row.get("gioi_tinh") or current["gioi_tinh"]})
            row_sex = row.get("gioi_tinh") or ""
            if not current["gioi_tinh"]:
                current["gioi_tinh"] = row_sex
            elif strict and row_sex and current["gioi_tinh"] != row_sex:
                current["gioi_tinh"] = ""
            if _luck_score(row.get("dai_van")) > _luck_score(current["dai_van"]):
                current["dai_van"] = row.get("dai_van") or []
            current["end"] = min(nxt, t + 1) if strict else nxt
            current["readings"] += 1
        else:
            if current:
                entries.append(current)
            current = {"key": key, "start": t, "end": nxt, "gioi_tinh": row.get("gioi_tinh") or "",
                       "can": row["can"], "chi": row["chi"], "dai_van": row.get("dai_van") or [],
                       "readings": 1}
    if current:
        entries.append(current)
    if strict:
        for entry in entries:
            if entry["readings"] < 2:
                print(f"{entry['start']}s: chưa xác minh Bát Tự qua khung đối chiếu.", flush=True)
        entries = [entry for entry in entries if entry["readings"] >= 2]
    for entry in entries:
        entry.pop("key", None)
        entry.pop("readings")
        entry["vi_tri"] = side
    return entries


def render_cards(entries, directory):
    """Draw one card per distinct set of charts on the board and split at each change."""
    from PIL import Image, ImageDraw, ImageFont

    fonts = Path("/System/Library/Fonts/Supplemental")
    label = ImageFont.truetype(str(fonts / "Arial.ttf"), 33)
    value = ImageFont.truetype(str(fonts / "Arial Bold.ttf"), 46)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    changes = sorted({time for row in entries for time in (row["start"], row["end"])})
    files, intervals, designs = [], [], {}
    for start, end in zip(changes, changes[1:]):
        active = [i for i, row in enumerate(entries) if row["start"] <= start < row["end"]]
        active.sort(key=lambda i: entries[i].get("vi_tri") == "phai")
        if len(active) not in (1, 2):
            continue
        key = tuple(json.dumps({field: value for field, value in entries[i].items() if field not in ("start", "end")},
                               ensure_ascii=False, sort_keys=True) for i in active)
        if key not in designs:
            panel = 800
            card_h = 410
            card = Image.new("RGB", (len(active) * panel, card_h), "#10394c")
            draw = ImageDraw.Draw(card)
            for i, index in enumerate(active):
                row = entries[index]
                x = i * panel
                draw.rectangle((x + 2, 2, x + panel - 3, card_h - 3), outline="#6ca9bd", width=4)
                place = {"trai": " · Trái", "phai": " · Phải"}.get(row.get("vi_tri"), "")
                sex = {"乾": "Nam", "坤": "Nữ"}.get(row.get("gioi_tinh"), "")
                draw.text((x + 24, 16), "Bát Tự" + place, font=value, fill="white")
                draw.text((x + panel - 24, 42), sex, font=label, fill="#d5edf3", anchor="rm")
                for col, (name, can, chi) in enumerate(zip(TRU, row["can"], row["chi"])):
                    center = x + panel * (col + .5) / 4
                    draw.text((center, 96), name, font=label, fill="#aecee0", anchor="mm")
                    draw.text((center, 148), CAN[can], font=value, fill="white", anchor="mm")
                    draw.text((center, 201), CHI[chi], font=value, fill="white", anchor="mm")
                luck = [v for v in row.get("dai_van", []) if isinstance(v, dict)
                        and len(str(v.get("can_chi", ""))) == 2 and v["can_chi"][0] in CAN and v["can_chi"][1] in CHI]
                if luck:
                    draw.text((x + 24, 238), "Đại vận", font=label, fill="#aecee0")
                    width = (panel - 22) / len(luck)
                    year_font = ImageFont.truetype(str(fonts / "Arial.ttf"), min(30, max(14, int(width / 3.8))))
                    luck_font = ImageFont.truetype(str(fonts / "Arial Bold.ttf"), min(36, max(16, int(width / 3.2))))
                    for col, item in enumerate(luck):
                        can, chi = item["can_chi"]
                        center = x + 11 + width * (col + .5)
                        year = item.get("nam")
                        if type(year) is int:
                            draw.text((center, 285), str(year), font=year_font, fill="#aecee0", anchor="mm")
                        draw.text((center, 326), CAN[can], font=luck_font, fill="white", anchor="mm")
                        draw.text((center, 372), CHI[chi], font=luck_font, fill="white", anchor="mm")
            name = directory / f"{len(files) + 1:03d}-bat-tu-vi.png"
            card.save(name)
            with Image.open(name) as saved:
                saved.verify()
            designs[key] = len(files)
            files.append(name)
        intervals.append((start, end, designs[key]))
    return files, intervals

def main():
    if len(sys.argv) > 1 and sys.argv[1] == "auto":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("video")
        ap.add_argument("srt")
        ap.add_argument("out")
        ap.add_argument("--model", default="sonnet")
        ap.add_argument("--backend", default="gemini")
        a = ap.parse_args()
        entries, spent = auto_detect(a.video, a.srt, a.out, a.model, backend=a.backend)
        print(f"{len(entries)} lá số, {spent} token")
        for e in entries:
            print(" ", ts(e["start"]), "-", ts(e["end"]), "".join(e["can"]), "".join(e["chi"]))
        return 0
    if len(sys.argv) > 1 and sys.argv[1] == "render":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("examples")
        ap.add_argument("out")
        ap.add_argument("--size", default="1280x720")
        a = ap.parse_args()
        w, h = (int(x) for x in a.size.lower().split("x"))
        return render_examples(a.examples, a.out, w, h)
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("out")
    ap.add_argument("--every", type=int, default=60)
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--end", type=int, default=0)
    ap.add_argument("--batch", type=int, default=10)
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        names, total, width, height = sample_frames(args.video, directory, args.every, args.start, args.end)
        print(f"{len(names)} khung hình, video dài {total:.0f}s, {width}x{height}", flush=True)
        found, spent = {}, 0
        for i in range(0, len(names), args.batch):
            chunk = names[i:i + args.batch]
            rows, used = run_claude(directory, chunk, args.model)
            spent += used
            for row in rows:
                if isinstance(row, dict) and isinstance(row.get("t"), int):
                    found[row["t"]] = row
            print(f"  đã đọc {min(i + args.batch, len(names))}/{len(names)} khung, tổng {spent} token", flush=True)
    segments, current = [], None
    for name in sorted(int(n[1:6]) for n in names):
        parsed = normalize(found.get(name))
        if parsed is None:
            if current:
                segments.append(current)
                current = None
            continue
        key, lines, problems = parsed
        if current and current[3] == key:
            current[1] = name + args.every
        else:
            if current:
                segments.append(current)
            current = [name, name + args.every, lines, key]
    if current:
        segments.append(current)
    write_ass(args.out, [(a, b, c) for a, b, c, _ in segments], width, height)
    print(f"{len(segments)} đoạn hiện Bát Tự; {spent} token", flush=True)
    for a, b, lines, _ in segments:
        print(f"  {ts(a)} - {ts(b)}: " + " | ".join(lines), flush=True)


if __name__ == "__main__":
    sys.exit(main())
