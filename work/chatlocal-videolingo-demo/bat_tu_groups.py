"""Group steady writing on a fixed Bát Tự board before requesting readings."""

import json
from pathlib import Path
import subprocess
import tempfile

import cv2
import numpy as np


SIZE = (480, 270)
STEP = 6
NEAR_STROKE = np.ones((3, 3), np.uint8)


def board_reference(video):
    capture = cv2.VideoCapture(str(video))
    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not fps:
            raise RuntimeError("Không đọc được video để dò bảng Bát Tự.")
        duration = capture.get(cv2.CAP_PROP_FRAME_COUNT) / fps
        frames = []
        for t in np.linspace(.03 * duration, .95 * duration, 15):
            capture.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, frame = capture.read()
            if ok:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                frames.append(cv2.resize(gray, SIZE, interpolation=cv2.INTER_AREA))
    finally:
        capture.release()
    if not frames:
        raise ValueError("Không có khung hình để xác minh vị trí bảng.")
    median = np.median(frames, axis=0).astype(np.uint8)
    boards = []
    for level in (104, 118):
        dark = np.uint8(median < level) * 255
        # Opening removes the stand and other thin dark edges attached to the screen.
        dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((12, 22), np.uint8))
        contours, _ = cv2.findContours(dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            area = cv2.contourArea(contour)
            if 105 <= w <= 370 and 65 <= h <= 210 and y < 100 and x + w >= SIZE[0] * .75 and area >= w * h * .60:
                boards.append((area, x, y, w, h))
        if boards:
            break
    if not boards:
        return None
    _, x, y, w, h = max(boards)
    if h > 195:
        solid = np.flatnonzero(np.count_nonzero(dark[y:y + h, x:x + w], axis=1) >= w * .60)
        if solid.size:
            h = int(solid[-1]) + 1
    rect = (x + round(w * .035), y + round(h * .12), x + w - round(w * .02), y + h - round(h * .10))
    left, top, right, bottom = rect
    return duration, rect, median[top:bottom, left:right]


def writing_signature(gray, reference):
    smooth = cv2.GaussianBlur(gray, (9, 9), 0)
    variation = cv2.absdiff(smooth, reference)
    occupied = cv2.morphologyEx(np.uint8(variation > 25) * 255, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    visible = cv2.bitwise_not(cv2.dilate(occupied, np.ones((5, 5), np.uint8)))
    detail = cv2.subtract(gray, smooth)
    strokes = np.uint8((detail > 24) & (gray > 115)) * 255
    _, labels, stats, _ = cv2.connectedComponentsWithStats(strokes)
    keep = (stats[:, 4] >= 2) & (stats[:, 4] < 180)
    keep[0] = False
    strokes = cv2.bitwise_and(np.uint8(keep[labels]) * 255, visible)
    return strokes, cv2.dilate(strokes, NEAR_STROKE), visible


def same_writing(current, reference):
    new, spread, visible = current
    old, old_spread, old_visible = reference
    common = cv2.bitwise_and(visible, old_visible)
    new = cv2.bitwise_and(new, common)
    old = cv2.bitwise_and(old, common)
    # The pillars are above the luck cycles and most added notes. Compare
    # their area first, while still checking small replacements on the board.
    core = slice(0, round(new.shape[0] * .64))
    if min(cv2.countNonZero(new[core]), cv2.countNonZero(old[core])) >= 75:
        new, old, spread, old_spread = new[core], old[core], spread[core], old_spread[core]
    n, m = cv2.countNonZero(new), cv2.countNonZero(old)
    if min(n, m) < 75:
        return False
    a = cv2.countNonZero(cv2.bitwise_and(new, old_spread)) / n
    b = cv2.countNonZero(cv2.bitwise_and(old, spread)) / m
    if max(a, b) < .78 or min(a, b) < .53:
        return False
    if min(a, b) < .88:
        return True
    # A cluster of strokes removed and replaced in the same area can be a
    # changed character even when most of the board stays identical.
    gone = np.uint8((old > 0) & (spread == 0))
    added = np.uint8((new > 0) & (old_spread == 0))
    removed = cv2.boxFilter(gone, cv2.CV_16U, (19, 19), normalize=False)
    inserted = cv2.boxFilter(added, cv2.CV_16U, (19, 19), normalize=False)
    return not np.any((removed >= 18) & (inserted >= 18))


def retained_writing(earlier, later):
    """Detect a board whose original upper strokes remain under new notes."""
    old, _, old_visible = earlier
    new, spread, visible = later
    upper = slice(0, round(old.shape[0] / 2))
    common = cv2.bitwise_and(old_visible[upper], visible[upper])
    if cv2.countNonZero(common) < .78 * common.size:
        return False
    old = cv2.bitwise_and(old[upper], common)
    new = cv2.bitwise_and(new[upper], common)
    before = cv2.countNonZero(old)
    after = cv2.countNonZero(new)
    if before < 55 or not 1.07 * before <= after <= 2.2 * before:
        return False
    if cv2.countNonZero(cv2.bitwise_and(old, spread[upper])) < .94 * before:
        return False
    # If a second set of columns is written beside the first, its added ink
    # lies outside the old writing area instead of over it.
    x, _, width, _ = cv2.boundingRect(old)
    outside = new.copy()
    outside[:, max(0, x - 12):x + width + 12] = 0
    return cv2.countNonZero(outside) <= .13 * after


def merge_annotated_states(groups, candidates):
    merged = []
    for group, frames in sorted(zip(groups, candidates), key=lambda item: item[0]["intervals"][0][0]):
        if merged:
            earlier, old_frames = merged[-1]
            start = group["intervals"][0][0]
            last = max((end for a, end in earlier["intervals"] if a < start), default=-60)
            # The two samples chosen for reading can be far from the moment
            # the teacher adds handwriting. Check the frames at the change.
            if start <= last + 18:
                before = [sig for t, _, sig in old_frames if start - 6 * STEP <= t < start]
                after = [sig for t, _, sig in frames if start <= t < start + 6 * STEP]
                matches = [[retained_writing(old, new) for new in after] for old in before]
                stable = sum(any(row) for row in matches) >= 2 and sum(map(any, zip(*matches))) >= 2
                if not stable:
                    first = [(t, sig) for t, _, sig in old_frames if t in earlier["samples"]]
                    second = [(t, sig) for t, _, sig in frames if t in group["samples"]]
                    stable = any(a < b and retained_writing(old, new) for a, old in first for b, new in second)
            else:
                stable = False
            if stable:
                intervals = []
                for begin, end in sorted(earlier["intervals"] + group["intervals"], key=lambda span: span[0]):
                    if intervals and begin <= intervals[-1][1]:
                        intervals[-1] = (intervals[-1][0], max(end, intervals[-1][1]))
                    else:
                        intervals.append((begin, end))
                earlier["intervals"] = intervals
                old_frames.extend(frames)
                continue
        merged.append((group, frames))
    return [group for group, _ in merged]


def group_frames(samples, duration):
    """Require a stable change before starting a new chart state."""
    states, assignments = [], []
    pending = []
    last = None
    for t, signature in samples:
        ink, _, visible = signature
        coverage = cv2.countNonZero(visible) / visible.size
        count = cv2.countNonZero(ink)
        if coverage < .54 or count < 90:
            assignments.append(None)
            pending.clear()
            continue
        match = None
        if last is not None:
            anchor = states[last][0]
            if same_writing(signature, anchor) or retained_writing(anchor, signature):
                match = last
        if match is None:
            match = next((i for i, (anchor, _) in enumerate(states) if i != last and same_writing(signature, anchor)), None)
        if match is not None:
            states[match][1].append((t, coverage, signature))
            assignments.append(match)
            last = match
            pending.clear()
        else:
            assignments.append(None)
            if coverage < .76:
                pending.clear()
                continue
            if pending and not same_writing(signature, pending[0][1]):
                pending.clear()
            pending.append((t, signature, coverage))
            if len(pending) == 3:
                last = len(states)
                anchor = max(pending, key=lambda frame: frame[2])[1]
                states.append((anchor, [(second, clear, frame) for second, frame, clear in pending]))
                assignments[-3:] = [last] * 3
                pending.clear()

    # Reuse the same reading when the lecturer briefly covers the board and
    # the same state is visible both before and after.
    previous = None
    for i, state in enumerate(assignments):
        if state is None:
            continue
        if previous is not None and state == assignments[previous] and i - previous <= 5:
            assignments[previous + 1:i] = [state] * (i - previous - 1)
        previous = i

    grouped = [{"intervals": [], "samples": []} for _ in states]
    start = 0
    for i, state in enumerate([*assignments, None]):
        if i and state != assignments[i - 1]:
            old = assignments[i - 1]
            if old is not None and i - start >= 2:
                grouped[old]["intervals"].append((start * STEP, min(i * STEP, duration)))
            start = i
    active_groups, active_frames = [], []
    for group, (_, candidates) in zip(grouped, states):
        if not group["intervals"]:
            continue
        best = max(c for _, c, _ in candidates)
        clean = [t for t, coverage, _ in candidates if coverage >= best - .04]
        if len(clean) < 2:
            clean = [t for t, _, _ in sorted(candidates, key=lambda item: -item[1])[:2]]
        clean.sort()
        long_a, long_b = max(group["intervals"], key=lambda span: span[1] - span[0])
        in_longest = [t for t in clean if long_a <= t < long_b]
        pool = in_longest if len(in_longest) >= 2 else clean
        # Prefer early-to-mid clear views inside the longest interval, skipping the
        # very first frame when enough frames exist (teacher may still be mid-writing).
        first_idx = 1 if len(pool) >= 4 else 0
        first = pool[first_idx]
        partner = next((second for second in pool[first_idx + 1:] if second - first >= 2 * STEP), pool[-1])
        group["samples"] = [first, partner]
        active_groups.append(group)
        active_frames.append(candidates)
    return merge_annotated_states(active_groups, active_frames)


def grouped_board_frames(video, directory):
    manifest = Path(directory) / "nhom-khung.json"
    if manifest.is_file():
        previous = json.loads(manifest.read_text(encoding="utf-8"))
        if previous.get("version") == 6:
            return previous
    board = board_reference(video)
    if board is None:
        return None
    duration, rect, background = board
    left, top, right, bottom = rect
    reference = cv2.GaussianBlur(background, (9, 9), 0)
    width, height = SIZE
    command = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(video), "-map", "0:v:0",
               "-vf", f"fps=1/{STEP}:start_time=0:round=up,scale={width}:{height}:flags=area",
               "-pix_fmt", "gray", "-an", "-threads", "1", "-f", "rawvideo", "pipe:1"]
    with tempfile.TemporaryFile() as errors, subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors) as process:
        def samples():
            for i, buffer in enumerate(iter(lambda: process.stdout.read(width * height), b"")):
                if len(buffer) != width * height or i * STEP >= duration:
                    continue
                gray = np.frombuffer(buffer, dtype=np.uint8).reshape(height, width)
                yield i * STEP, writing_signature(gray[top:bottom, left:right], reference)

        groups = group_frames(samples(), duration)
        if process.wait():
            errors.seek(0)
            raise RuntimeError(errors.read().decode(errors="replace").strip() or "Không đọc được khung bảng Bát Tự.")
    plan = {"version": 6, "size": SIZE, "rect": rect, "groups": groups}
    temp = manifest.with_suffix(".tmp")
    temp.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(manifest)
    return plan
