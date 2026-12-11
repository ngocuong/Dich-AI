"""Find screen-filling Tử Vi slides with a 4×4 grid and an open center."""

from itertools import combinations, product
import json
import math
import re
import unicodedata
from pathlib import Path
import subprocess
import tempfile

import cv2
import numpy as np


def _line_positions(mask):
    coverage = np.count_nonzero(mask, axis=1)
    positions = np.flatnonzero(coverage >= mask.shape[1] * 0.23)
    groups = np.split(positions, np.flatnonzero(np.diff(positions) > 2) + 1)
    return [int(group[np.argmax(coverage[group])]) for group in groups if group.size]


def _grid_positions(lines, frame_size):
    for start, end in combinations(lines, 2):
        size = end - start
        if not 0.45 * frame_size <= size <= 0.95 * frame_size:
            continue
        positions = [start + round(i * size / 4) for i in range(5)]
        if sum(any(abs(line - position) <= 3 for line in lines) for position in positions) >= 4:
            yield positions


def _line_coverage(mask, positions, start, end):
    return [np.any(mask[max(0, pos - 3):pos + 4, start:end], axis=0).mean() for pos in positions]


def chart_bounds(gray):
    height, width = gray.shape
    edges = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 15, 5)
    horizontal = cv2.morphologyEx(edges, cv2.MORPH_OPEN, np.ones((1, width // 9), np.uint8))
    vertical = cv2.morphologyEx(edges, cv2.MORPH_OPEN, np.ones((height // 9, 1), np.uint8)).T
    rows = _grid_positions(_line_positions(horizontal), height)
    columns = _grid_positions(_line_positions(vertical), width)
    for ys, xs in product(rows, columns):
        across = _line_coverage(horizontal, ys, xs[0], xs[-1])
        down = _line_coverage(vertical, xs, ys[0], ys[-1])
        # The central row and column cross only the outer cells.
        if (sum(value > 0.68 for value in across) >= 3
                and sum(value > 0.68 for value in down) >= 3
                and 0.23 < across[2] < 0.66 and 0.20 < down[2] < 0.66):
            return xs[0], ys[0], xs[-1], ys[-1]
    return None


def _signature(gray, bounds):
    x0, y0, x1, y1 = bounds
    normalized = cv2.resize(gray[y0:y1, x0:x1], (480, 280))
    # Only compare the outer cells. Annotations in the open center are common.
    edges = cv2.adaptiveThreshold(normalized, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 13, 14)
    edges[66:214, 114:366] = 0
    circles = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    return cv2.dilate(edges, circles)


def _chart_match(signature, reference):
    # Allow a little movement in the detected grid bounds.
    margin = 3
    score = cv2.matchTemplate(
        signature, reference[margin:-margin, margin:-margin], cv2.TM_CCORR_NORMED,
    ).max()
    return score >= 0.68


def _chart_hsv(frame, bounds):
    x0, y0, x1, y1 = bounds
    chart = cv2.resize(frame[y0 - 10:y1 + 10, x0 - 16:x1 + 16], (344, 216))
    return cv2.cvtColor(chart, cv2.COLOR_BGR2HSV)


def _annotation_regions(mask):
    # The center contains phi hóa lines. The strips outside the grid contain tự hóa.
    return (mask[56:160, 86:258], mask[:12, 12:-12], mask[-12:, 12:-12],
            mask[12:-12, :14], mask[12:-12, -14:])


def _blue_annotation_regions(hsv):
    # Exclude the cyan selection rectangles from the source image editor.
    return _annotation_regions(cv2.inRange(hsv, (112, 64, 50), (145, 255, 255)))


def _chart_annotations(frame, bounds):
    hsv = _chart_hsv(frame, bounds)
    red = cv2.bitwise_or(cv2.inRange(hsv, (0, 89, 55), (9, 255, 255)),
                        cv2.inRange(hsv, (170, 89, 55), (179, 255, 255)))
    return _blue_annotation_regions(hsv) + _annotation_regions(red)


def _annotation_reference(regions):
    return tuple((mask, cv2.dilate(mask, np.ones((3, 3), np.uint8))) for mask in regions)


def _same_annotations(current, reference):
    for index, ((mask, expanded), (old, old_expanded)) in enumerate(zip(current, reference)):
        threshold = max(18 if index % 5 == 0 else 8, 0.35 * max(cv2.countNonZero(mask), cv2.countNonZero(old)))
        if (cv2.countNonZero(cv2.subtract(mask, old_expanded)) > threshold
                or cv2.countNonZero(cv2.subtract(old, expanded)) > threshold):
            return False
    return True


def detect_chart_intervals(video, *, track_annotations=False):
    """Return (start, end, chart index) and a reference second for each chart."""
    width, height = 640, 400
    size = width * height * (3 if track_annotations else 1)
    command = [
        "ffmpeg", "-v", "error", "-nostdin", "-i", str(video), "-map", "0:v:0",
        "-vf", f"fps=1:start_time=0:round=up,scale={width}:{height}",
        "-pix_fmt", "bgr24" if track_annotations else "gray",
        "-an", "-threads", "1", "-f", "rawvideo", "pipe:1",
    ]
    intervals = []
    start = 0
    current = None
    grids = []
    references = []
    second = 0
    with tempfile.TemporaryFile() as errors, subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=errors,
    ) as decoder:
        for data in iter(lambda: decoder.stdout.read(size), b""):
            if len(data) != size:
                break
            frame = np.frombuffer(data, dtype=np.uint8)
            if track_annotations:
                frame = frame.reshape(height, width, 3)
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            else:
                gray = frame.reshape(height, width)
            bounds = chart_bounds(gray)
            chart = None
            if bounds is not None:
                signature = _signature(gray, bounds)
                variants = next((states for reference, states in grids if _chart_match(signature, reference)), None)
                if variants is None:
                    variants = []
                    grids.append((signature, variants))
                if track_annotations:
                    x0, y0, x1, y1 = bounds
                    padded = cv2.copyMakeBorder(frame, 10, 10, 16, 16, cv2.BORDER_REPLICATE)
                    annotation = _annotation_reference(_chart_annotations(padded, (x0 + 16, y0 + 10, x1 + 16, y1 + 10)))
                    chart = next((index for index, reference in variants if _same_annotations(annotation, reference)), None)
                else:
                    annotation = None
                    chart = variants[0][0] if variants else None
                if chart is None:
                    chart = len(references)
                    references.append((second, bounds))
                    variants.append((chart, annotation))
            if chart != current:
                if current is not None and second - start >= 2:
                    intervals.append((start, second, current))
                start, current = second, chart
            second += 1
        if decoder.wait():
            errors.seek(0)
            raise RuntimeError(errors.read().decode(errors="replace").strip() or "Không đọc được video để dò lá số.")
    if current is not None and second - start >= 2:
        intervals.append((start, second, current))
    used = dict.fromkeys(chart for _, _, chart in intervals)
    indexes = {chart: i for i, chart in enumerate(used)}
    return [(start, end, indexes[chart]) for start, end, chart in intervals], [
        references[chart] for chart in used
    ]


def prepare_chart_frames(video, directory, *, track_annotations=False):
    """Save original chart crops and a timeline for review or translation."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    timeline = directory / "moc-la-so.json"
    intervals, references = detect_chart_intervals(video, track_annotations=track_annotations)
    charts = []
    capture = cv2.VideoCapture(str(video))
    try:
        for index, (second, (x0, y0, x1, y1)) in enumerate(references, 1):
            capture.set(cv2.CAP_PROP_POS_MSEC, second * 1000)
            ok, frame = capture.read()
            if not ok:
                raise ValueError(f"Không đọc được ảnh lá số ở giây {second}.")
            height, width = frame.shape[:2]
            crop = frame[y0 * height // 400:y1 * height // 400, x0 * width // 640:x1 * width // 640]
            prefix = f"{index:02d}-mui-ten" if track_annotations else f"{index:02d}"
            name = f"{prefix}-goc.png"
            if not cv2.imwrite(str(directory / name), crop):
                raise ValueError(f"Không lưu được ảnh {name}.")
            # Edge annotations can extend beyond the grid. An alternate frame
            # can expose text hidden behind the lecturer in the first frame.
            start, end, _ = max((span for span in intervals if span[2] == index - 1),
                                key=lambda span: span[1] - span[0])
            references_to_read = [frame]
            for other_second in (start + (end - start) // 3, start + 2 * (end - start) // 3):
                capture.set(cv2.CAP_PROP_POS_MSEC, other_second * 1000)
                found, alternative = capture.read()
                if found:
                    references_to_read.append(alternative)
            left, right = max(0, (x0 - 16) * width // 640), min(width, (x1 + 16) * width // 640)
            margin_y = 10 if track_annotations else 8
            top, bottom = max(0, (y0 - margin_y) * height // 400), min(height, (y1 + margin_y) * height // 400)
            context = f"{prefix}-doi-chieu.png"
            if not cv2.imwrite(str(directory / context), np.vstack([
                frame[top:bottom, left:right] for frame in references_to_read
            ])):
                raise ValueError(f"Không lưu được ảnh đối chiếu {context}.")
            charts.append({"anh": name, "doi_chieu": context, "giay": second,
                           "bounds": [x0 * width // 640, y0 * height // 400,
                                      x1 * width // 640, y1 * height // 400]})
    finally:
        capture.release()
    temporary = timeline.with_suffix(".tmp")
    temporary.write_text(json.dumps({
        "la_so": charts,
        "theo_doi_mui_ten": track_annotations,
        "doan": [{"bat_dau": start, "ket_thuc": end, "la_so": chart + 1}
                 for start, end, chart in intervals],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(timeline)
    return intervals, len(charts)


def _draw_annotations(image, annotations, coordinate_space, marker, *, exact_labels=False):
    from PIL import ImageDraw, ImageOps

    if not isinstance(annotations, list) or len(annotations) > 40:
        raise ValueError("Nhãn và đường phi hóa trả về sai định dạng.")
    if coordinate_space not in ("center", "chart"):
        raise ValueError("Không rõ hệ tọa độ mũi tên lá số.")
    chart_space = coordinate_space == "chart"
    lower, upper = (-8, 108) if chart_space else (-65, 165)

    def point(value):
        if not (isinstance(value, list) and len(value) == 2 and
                all(type(n) in (int, float) and lower <= n <= upper for n in value)):
            raise ValueError("Tọa độ đường phi hóa không hợp lệ.")
        x, y = value
        return (x * 16, y * 10) if chart_space else (400 + x * 8, 250 + y * 5)

    arrows = []
    names = {"祿": "Lộc", "禄": "Lộc", "權": "Quyền", "权": "Quyền", "科": "Khoa", "忌": "Kỵ"}
    for arrow in annotations:
        if not isinstance(arrow, dict) or not isinstance(arrow.get("zh", ""), str):
            raise ValueError("Đường phi hóa trả về sai định dạng.")
        start, end = point(arrow.get("from")), point(arrow.get("to"))
        if start == end:
            raise ValueError("Mũi tên lá số thiếu hướng.")
        chinese = arrow.get("zh", "")
        key = re.sub(r"[\s·、]", "", re.sub(r"^(?:自化)?(?:離心|离心|向心)?化?", "", chinese))
        # Place edge labels outside the cells in both directions. Arrowheads
        # always follow the source coordinates, including inward-pointing ones.
        (x0, y0), (x1, y1) = start, end
        dx, dy = x1 - x0, y1 - y0
        horizontal = abs(dx) > abs(dy)
        edge = None
        if horizontal and min(x0, x1) < 0 and max(x0, x1) <= 80:
            edge = "left"
        elif horizontal and max(x0, x1) > 1600 and min(x0, x1) >= 1520:
            edge = "right"
        elif not horizontal and min(y0, y1) < 0 and max(y0, y1) <= 50:
            edge = "top"
        elif not horizontal and max(y0, y1) > 1000 and min(y0, y1) >= 950:
            edge = "bottom"
        label = ""
        if key:
            label = " · ".join(names[letter] for letter in key) if all(letter in names for letter in key) else "Chưa xác minh"
            if exact_labels and label != "Chưa xác minh":
                if chinese.startswith(("自化離心", "自化离心")):
                    label = "Tự hóa ly tâm " + label
                elif chinese.startswith("自化向心"):
                    label = "Tự hóa hướng tâm " + label
                elif chinese.startswith(("離心", "离心")):
                    label = "Ly tâm " + label
                elif chinese.startswith("向心"):
                    label = "Hướng tâm " + label
                elif chinese.startswith("自化"):
                    label = "Tự Hóa " + label
        label_at = point(arrow["label_at"]) if "label_at" in arrow else None
        color = "#a82736" if arrow.get("color") == "red" else "#24398b"
        arrows.append((start, end, label, label_at, color, edge))

    outside = any(not (0 <= x <= 1600 and 0 <= y <= 1000)
                  for start, end, _, label_at, _, _ in arrows for x, y in (start, end, label_at or end))
    pad_x, pad_y = (150, 102) if chart_space or outside else (0, 0)
    if pad_x:
        image = ImageOps.expand(image, border=(pad_x, pad_y), fill="#f2f5fa")
    draw = ImageDraw.Draw(image)
    for (x0, y0), (x1, y1), _, _, color, _ in arrows:
        x0, y0, x1, y1 = x0 + pad_x, y0 + pad_y, x1 + pad_x, y1 + pad_y
        draw.line((x0, y0, x1, y1), fill=color, width=4)
        direction = math.atan2(y1 - y0, x1 - x0)
        head = min(16, math.hypot(x1 - x0, y1 - y0))
        draw.polygon([(x1, y1), *[(x1 - head * math.cos(direction + angle),
                                   y1 - head * math.sin(direction + angle)) for angle in (-0.42, 0.42)]], fill=color)
    for _, (x, y), label, label_at, color, edge in arrows:
        if not label:
            continue
        width = draw.textlength(label, font=marker) + 14
        if label_at is not None:
            x, y = label_at[0] - width / 2, label_at[1] - 13
        elif not chart_space and 400 <= x <= 1200 and 250 <= y <= 750:
            x, y = min(max(x + 5, 403), 1197 - width), min(max(y - 25, 253), 721)
        else:
            x, y = (x - width - 6 if x >= 800 else x + 6), y - 26
        if edge == "left":
            x = min(x, -width - 4)
        elif edge == "right":
            x = max(x, 1604)
        elif edge == "top":
            y = min(y, -30)
        elif edge == "bottom":
            y = max(y, 1004)
        x = min(max(x + pad_x, 3), image.width - width - 3)
        y = min(max(y + pad_y, 3), image.height - 29)
        draw.rounded_rectangle((x, y, x + width, y + 26), radius=4, fill=color)
        draw.text((x + 7, y + 2), label, font=marker, fill="white")
    return image


STEMS_ZH = "甲乙丙丁戊己庚辛壬癸"
STEMS_VI = ("Giáp", "Ất", "Bính", "Đinh", "Mậu", "Kỷ", "Canh", "Tân", "Nhâm", "Quý")
TRANSFORMATION_NAME = r"(?:hóa\s+)?(?:lộc|quyền|khoa|kỵ)"
STANDALONE_TRANSFORMATION = re.compile(
    rf"{TRANSFORMATION_NAME}(?:[\s·,–/-]+{TRANSFORMATION_NAME})*", re.IGNORECASE,
)


def _resolve_hoi_stem(cells, by_position):
    def source_stems(branch):
        return [(position, STEMS_ZH.index(match.group(1)))
                for position, text in original.items()
                for match in re.finditer(rf"([{STEMS_ZH}])\s*{branch}", text)]

    original = {(item["row"], item["col"]): item.get("zh") or "" for item in cells
                if isinstance(item.get("zh"), str) and by_position[(item["row"], item["col"])] is not None}
    dog = source_stems("戌")
    if len(dog) != 1:
        return
    position, stem = dog[0]
    if f"{STEMS_VI[stem]} Tuất" not in by_position[position]:
        return
    rat = source_stems("子")
    if rat and any(value != (stem + 2) % 10 for _, value in rat):
        return
    pig = [p for p, text in original.items() if "亥" in text and "Hợi" in by_position[p]]
    if len(pig) != 1 or source_stems("亥"):
        return
    position = pig[0]
    by_position[position] = [f"{STEMS_VI[(stem + 1) % 10]} Hợi" if line == "Hợi" else line
                             for line in by_position[position]
                             if not line.casefold().startswith("chưa xác minh thiên can")]


def render_translated_chart(translation, destination, *, original=None):
    """Draw the chart from verified labels and geometry without copying source pixels."""
    from PIL import Image, ImageDraw, ImageFont

    cells = translation.get("cells") if isinstance(translation, dict) else None
    if not isinstance(cells, list) or len(cells) != 12:
        raise ValueError("Dịch vụ cần trả đủ 12 ô lá số.")
    by_position = {}
    for item in cells:
        if not isinstance(item, dict):
            raise ValueError("Ô lá số trả về sai định dạng.")
        row, col, lines = item.get("row"), item.get("col"), item.get("vi")
        if type(row) is not int or type(col) is not int:
            raise ValueError("Ô lá số thiếu hàng hoặc cột.")
        if lines is not None and (
            not isinstance(lines, list) or not 1 <= len(lines) <= 10
            or any(not isinstance(line, str) or not line.strip() or len(line) > 100 or "\n" in line for line in lines)
        ):
            raise ValueError("Nội dung ô lá số trả về sai định dạng.")
        chinese = item.get("zh")
        if lines is not None:
            if not isinstance(chinese, str) or not chinese.strip():
                lines = None
            else:
                source_numbers = set(re.findall(r"[0-9]+", unicodedata.normalize("NFKC", chinese)))
                translated_numbers = set(re.findall(r"[0-9]+", "\n".join(lines)))
                if source_numbers != translated_numbers:
                    lines = None
        by_position[row, col] = lines
    positions = {(r, c) for r in range(1, 5) for c in range(1, 5)
                 if r in (1, 4) or c in (1, 4)}
    if by_position.keys() != positions or not any(by_position.values()):
        raise ValueError("Chưa có đủ vị trí lá số hoặc chưa xác minh được ô nào.")
    _resolve_hoi_stem(cells, by_position)

    image = Image.new("RGB", (1600, 1000), "#f2f5fa")
    draw = ImageDraw.Draw(image)
    original_cells = None
    if original is not None:
        with Image.open(original) as source:
            original_cells = source.convert("RGB").resize(image.size, Image.Resampling.LANCZOS)
    font_path = "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"
    marker = ImageFont.truetype(font_path, 20)
    for (row, col), lines in by_position.items():
        left, top = (col - 1) * 400, (row - 1) * 250
        if original_cells is not None and (lines is None or any(line.startswith("Chưa xác minh") for line in lines)):
            box = (left, top, left + 400, top + 250)
            image.paste(original_cells.crop(box), box)
            continue
        if lines is None:
            draw.rectangle((left + 1, top + 1, left + 399, top + 249), fill="#fff3c4", outline="#667078")
            draw.text((left + 12, top + 14), "Chưa xác minh", font=marker, fill="#5d4100")
            continue
        background = "#fff8ca" if any(line.casefold() == "cung mệnh" for line in lines) else "#f7f7f4"
        draw.rectangle((left + 1, top + 1, left + 399, top + 249), fill=background, outline="#667078")
        heading = []
        stars = []
        stem_branch = []
        ages = []
        special = []
        for line in lines:
            if line.startswith("Cung "):
                heading = line.removeprefix("Cung ").split() + ["Cung"] + heading
            elif re.fullmatch(r"(Giáp|Ất|Bính|Đinh|Mậu|Kỷ|Canh|Tân|Nhâm|Quý) .+", line):
                stem_branch.extend(line.split())
            elif line.isdecimal():
                heading.append(line)
            elif re.fullmatch(r"[0-9, ]+", line) and "," in line:
                ages.append(line)
            elif line.startswith(("Tự Hóa ", "Tự hóa ", "Lai Nhân", "Chưa xác minh")):
                special.append(line)
            elif not STANDALONE_TRANSFORMATION.fullmatch(line.strip()):
                stars.append(line)

        # Source charts read right to left across the columns, with words stacked vertically.
        columns = [(heading + stem_branch, "")] if heading or stem_branch else []
        for star in stars:
            tag = re.search(r"\s*\(Hóa (Lộc|Quyền|Khoa|Kỵ)\)$", star, flags=re.IGNORECASE)
            columns.append(((star[:tag.start()] if tag else star).split(), tag.group(1) if tag else ""))
        if columns:
            column_width = min(65, 378 // len(columns))
            font_size = min(25, int(column_width * .65), 145 // max(len(words) + bool(tag) for words, tag in columns))
            if font_size < 12:
                raise ValueError(f"Cung hàng {row}, cột {col} có quá nhiều chữ để xếp dọc.")
            while font_size > 11:
                font = ImageFont.truetype(font_path, font_size)
                if all(draw.textlength(word, font=font) <= column_width - 4
                       for words, tag in columns for word in [*words, tag]):
                    break
                font_size -= 1
            else:
                raise ValueError(f"Cung hàng {row}, cột {col} có chữ quá rộng để xếp dọc.")
            step = font_size + 3
            for index, (words, tag) in enumerate(columns):
                x = left + 397 - (index + .5) * column_width
                y = top + 8
                for word in words:
                    draw.text((x, y), word, font=font, fill="#172a38", anchor="mt")
                    y += step
                if tag:
                    draw.rounded_rectangle((x - column_width/2 + 3, y - 2, x + column_width/2 - 3, y + step),
                                           radius=3, fill="#b92330")
                    draw.text((x, y), tag, font=font, fill="white", anchor="mt")
        y = top + 160
        for line in [*ages, *special]:
            font = marker
            for size in range(20, 11, -1):
                font = ImageFont.truetype(font_path, size)
                if draw.textlength(line, font=font) <= 370:
                    break
            width = draw.textlength(line, font=font)
            if y + 26 > top + 248 or width > 370:
                raise ValueError(f"Nhãn hàng {row}, cột {col} dài quá khung.")
            if line.startswith(("Tự Hóa", "Tự hóa")):
                right = left + 391
                draw.rounded_rectangle((right - width - 14, y, right, y + 25), radius=3, fill="#253f9d")
                draw.text((right - width - 7, y + 2), line, font=font, fill="white")
            elif line.startswith("Lai Nhân"):
                draw.rectangle((left + 10, top + 10, left + 23 + width, top + 35), outline="#253f9d")
                draw.text((left + 17, top + 12), line, font=font, fill="#253f9d")
                continue
            else:
                draw.rectangle((left + 10, y, left + 23 + width, y + 25), outline="#677078")
                draw.text((left + 17, y + 2), line, font=font, fill="#39454e")
            y += 28
    image = _draw_annotations(image, translation.get("arrows", []), translation.get("arrow_coordinates", "center"),
                              marker, exact_labels=translation.get("arrow_labels_exact") is True)
    temp = destination.with_suffix(".tmp")
    image.save(temp, format="PNG")
    temp.replace(destination)
