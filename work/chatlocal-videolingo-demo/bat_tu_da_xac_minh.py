"""Render the verified Bát tự cards over the original on-screen cards."""

import base64
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


CARDS = Path(__file__).resolve().parent / "bat-tu-ngon-minh"


def verified_timeline(source):
    video_id = parse_qs(urlsplit(source).query).get("v", [""])[0]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        return None
    timeline = CARDS / video_id / "moc.json"
    if not timeline.is_file():
        return None
    data = json.loads(timeline.read_text(encoding="utf-8"))
    return (timeline.parent, data) if data["intervals"] else None


def video_geometry(video):
    probe = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,duration", "-of", "json", str(video),
    ])
    stream = json.loads(probe)["streams"][0]
    return stream["width"], stream["height"], float(stream["duration"])


def verified_chart_spec(source, video, layout):
    known = verified_timeline(source)
    if known is None:
        return None
    directory, data = known
    width, height, duration = video_geometry(video)
    if abs(duration - data["duration"]) > 1:
        raise ValueError("Thời lượng video khác bản đã đối chiếu lá số.")
    images, bounds, intervals = [], [], []
    for card in data["intervals"]:
        x, y, w, h = card["rect"]
        bounds.append([2 * round(value * size / original / 2) for value, size, original in zip(
            (x, y, x + w, y + h), (width, height, width, height),
            (data["width"], data["height"], data["width"], data["height"]),
        )])
        images.append(base64.b64encode((directory / card["file"]).read_bytes()).decode("ascii"))
        intervals.append((card["start"], card["end"], len(images) - 1))
    spec = {"auto": True, "layout": layout, "images": images, "bounds": bounds, "intervals": intervals}
    if data.get("corner_side") == "left":
        spec["corner_side"] = "left"
    return spec


def render_verified_cards(source, video, destination):
    known = verified_timeline(source)
    if known is None:
        return False
    directory, data = known
    width, height, duration = video_geometry(video)
    x_scale, y_scale = width / data["width"], height / data["height"]
    if abs(duration - data["duration"]) > 1:
        raise ValueError("Thời lượng video khác bản đã đối chiếu lá số.")

    args = ["ffmpeg", "-y", "-nostdin", "-v", "error", "-xerror", "-filter_complex_threads", "2", "-i", str(video)]
    filters = []
    previous = "0:v"
    for index, card in enumerate(data["intervals"], 1):
        x, y, w, h = card["rect"]
        x, w = (2 * round(value * x_scale / 2) for value in (x, w))
        y, h = (2 * round(value * y_scale / 2) for value in (y, h))
        args.extend(["-i", str(directory / card["file"])])
        filters.append(f"[{index}:v]scale={w}:{h}:flags=lanczos[card{index}]")
        start, end = card["start"], card["end"]
        filters.append(f"[{previous}][card{index}]overlay={x}:{y}:"
                       f"enable='gte(t,{start})*lt(t,{end})'[chart{index}]")
        previous = f"chart{index}"
    subprocess.run([
        *args, "-filter_complex", ";".join(filters), "-map", f"[{previous}]",
        "-map", "0:a?", "-map_metadata", "0", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
        "-f", "mp4", str(destination),
    ], check=True)
    return True
