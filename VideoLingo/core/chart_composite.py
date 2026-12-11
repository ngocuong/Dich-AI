"""Compose a translated chart on the original video before burning subtitles."""

import base64
import json
import subprocess
from pathlib import Path

LAYOUTS = ("full", "replace", "corner", "corner-left")


def trim_black_border(path):
    """Ảnh lá số đã đối chiếu có nền đen 16:9 quanh thẻ; chèn ở góc thì cắt phần đen đó đi.
    Trả về kích thước sau khi cắt, hoặc None nếu không cắt được (giữ ảnh như cũ)."""
    try:
        from PIL import Image, ImageChops

        with Image.open(path) as picture:
            rgb = picture.convert("RGB")
            box = ImageChops.difference(rgb, Image.new("RGB", rgb.size, (0, 0, 0))).convert("L") \
                .point(lambda value: 255 if value > 24 else 0).getbbox()
            if not box or box == (0, 0, *rgb.size):
                return rgb.size if box else None
            left, top, right, bottom = box
            if right - left < 40 or bottom - top < 20:
                return None
            cropped = rgb.crop(box)
        cropped.save(path)
        return cropped.size
    except Exception:
        return None


def add_chart_filters(cmd, filters, picture, video, width, height):
    path = Path("la-so-vi.json")
    if not path.is_file():
        return picture
    chart = json.loads(path.read_text(encoding="utf-8"))
    layout = chart.get("layout", "full")
    if layout not in LAYOUTS:
        raise ValueError("Kiểu chèn lá số không hợp lệ.")
    images = chart["images"] if "images" in chart else [chart["image"]]
    bounds = chart.get("bounds")
    if chart.get("auto"):
        if "intervals" in chart:
            intervals = chart["intervals"]
            count = len(images)
        else:
            from core.ziwei_chart import prepare_chart_frames

            intervals, count = prepare_chart_frames(video, Path("la-so-goc"))
            if layout == "replace":
                timeline = json.loads(Path("la-so-goc/moc-la-so.json").read_text(encoding="utf-8"))
                bounds = [entry["bounds"] for entry in timeline["la_so"]]
        if not intervals:
            raise ValueError("Chưa tìm thấy các đoạn có lá số.")
        if count != len(images):
            raise ValueError(f"Dò thấy {count} lá số nhưng đã chọn {len(images)} ảnh tiếng Việt.")
        conditions = ["+".join(f"gte(t,{start})*lt(t,{end})"
                               for start, end, index in intervals if index == i)
                      for i in range(count)]
    else:
        duration = float(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(video),
        ], text=True))
        if chart["start"] >= duration:
            raise ValueError("Mốc bắt đầu hiện lá số nằm sau thời lượng video.")
        show = f'gte(t,{chart["start"]})'
        if chart["end"] is not None:
            show += f'*lt(t,{chart["end"]})'
        conditions = [show]
    if layout == "replace" and (not bounds or len(bounds) != len(images)):
        raise ValueError("Cần dò được vị trí lá số gốc để chèn đè.")
    for index, (image, show) in enumerate(zip(images, conditions)):
        if not show:
            continue
        image_path = Path(f"output/la-so-vi-{index + 1:02d}.png")
        image_path.write_bytes(base64.b64decode(image))
        crop_size = None
        if layout in ("corner", "corner-left"):
            crop_size = trim_black_border(image_path)
        input_number = sum(arg == "-i" for arg in cmd)
        cmd.extend(["-i", str(image_path)])
        if layout == "replace":
            x, y, right, bottom = bounds[index]
            w, h = right - x, bottom - y
            fit = f"scale={w}:{h}"
            position = f"{x}:{y}"
        elif layout in ("corner", "corner-left"):
            margin = max(6, round(min(width, height) * .02))
            w, h = max(2, round(width * .22)), max(2, round(height * .20))
            if crop_size:
                # Thẻ rộng (hai lá số cạnh nhau) cần ô to hơn, nếu không chữ rất nhỏ.
                aspect = crop_size[0] / crop_size[1]
                fraction = min(.45, max(.22, .22 * aspect / 2.2))
                w, h = max(2, round(width * fraction)), max(2, round(height * .34))
            fit = f"scale={w}:{h}:force_original_aspect_ratio=decrease"
            align_left = layout == "corner-left" or chart.get("corner_side") == "left"
            position = f"{margin}:{margin}" if align_left else f"W-w-{margin}:{margin}"
        else:
            fit = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                   f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2")
            position = "0:0"
        filters.append(f"{picture}[before_chart{index}]")
        filters.append(f"[{input_number}:v]{fit},setsar=1[chart{index}]")
        picture = f"[before_chart{index}][chart{index}]overlay={position}:enable='{show}'"
    return picture
