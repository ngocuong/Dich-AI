import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import call, patch

import cv2
import numpy as np
from PIL import Image

import bat_tu_groups
import bat_tu_overlay
import demo


def signatures():
    base = np.zeros((100, 180), np.uint8)
    for x in (12, 31, 50, 69, 88, 107, 148, 167):
        cv2.rectangle(base, (x, 19), (x + 4, 46), 255, -1)
    old = base.copy()
    new = base.copy()
    cv2.rectangle(old, (122, 24), (124, 39), 255, -1)
    cv2.rectangle(new, (133, 24), (135, 39), 255, -1)

    def signature(mask):
        return mask, cv2.dilate(mask, bat_tu_groups.NEAR_STROKE), np.full_like(mask, 255)

    return signature(old), signature(new)


class BatTuGroupingTests(unittest.TestCase):
    def test_writing_over_existing_pillars_does_not_start_another_reading(self):
        old, changed = signatures()
        ink = old[0].copy()
        cv2.line(ink, (15, 24), (162, 46), 255, 2)
        cv2.line(ink, (28, 45), (144, 19), 255, 2)
        annotated = ink, cv2.dilate(ink, bat_tu_groups.NEAR_STROKE), old[2]
        self.assertTrue(bat_tu_groups.retained_writing(old, annotated))
        self.assertFalse(bat_tu_groups.retained_writing(old, changed))
        step = bat_tu_groups.STEP
        frames = [old] * 5 + [annotated] * 5 + [changed] * 5
        groups = bat_tu_groups.group_frames(((i * step, frame) for i, frame in enumerate(frames)), len(frames) * step)
        self.assertEqual([group["intervals"] for group in groups], [[(0, 10 * step)], [(10 * step, 15 * step)]])

    def test_repeated_board_uses_one_state_and_stable_change_is_kept(self):
        old, new = signatures()
        self.assertFalse(bat_tu_groups.same_writing(new, old))
        samples = enumerate([old] * 5 + [new] * 4 + [old] * 4)
        step = bat_tu_groups.STEP
        groups = bat_tu_groups.group_frames(((i * step, picture) for i, picture in samples), 13 * step)
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0]["intervals"], [(0, 5 * step), (9 * step, 13 * step)])
        self.assertEqual(groups[1]["intervals"], [(5 * step, 9 * step)])
        self.assertTrue(all(len(group["samples"]) == 2 for group in groups))

    def test_recurring_state_and_retry_reuse_one_pair_of_model_readings(self):
        plan = {"groups": [{"samples": [6, 36], "intervals": [[0, 24], [30, 42]]}]}
        reading = {"co": True, "can": list("丙乙丙辛"), "chi": list("辰未寅卯"), "dai_van": []}
        def read_frames(_, names):
            return [{**reading, "t": int(Path(name).stem[1:])} for name in names], 1000

        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            path = directory / "moc-bat-tu.json"
            with (
                patch.object(bat_tu_groups, "grouped_board_frames", return_value=plan),
                patch.object(bat_tu_overlay, "sample_at", return_value=(["t00006.jpg", "t00036.jpg"], 42, 1280, 720)),
                patch.object(bat_tu_overlay, "run_codex", side_effect=read_frames) as read,
            ):
                entries, _ = bat_tu_overlay.auto_detect("video.mp4", None, path, backend="codex",
                                                         evidence_dir=directory, grouped=True)
                again, spent = bat_tu_overlay.auto_detect("video.mp4", None, path, backend="codex",
                                                            evidence_dir=directory, grouped=True)
            self.assertEqual(read.call_args_list, [call(directory, ["t00006.jpg"]), call(directory, ["t00036.jpg"])])
            self.assertEqual(entries, again)
            self.assertEqual(spent, 0)
            images, intervals = bat_tu_overlay.render_cards(entries, directory)
            self.assertEqual(len(images), 1)
            self.assertEqual(intervals, [(0, 24, 0), (30, 42, 0)])

    def test_identical_pillars_skip_second_check_but_one_changed_branch_is_kept(self):
        plan = {"groups": [
            {"samples": [6, 12], "intervals": [[0, 24]]},
            {"samples": [30, 36], "intervals": [[24, 42]]},
            {"samples": [48, 54], "intervals": [[42, 60]]},
        ]}
        names = [f"t{t:05d}.jpg" for group in plan["groups"] for t in group["samples"]]

        def read_frames(_, selected):
            rows = []
            for name in selected:
                t = int(Path(name).stem[1:])
                rows.append({"t": t, "co": True, "can": list("丙乙丙辛"),
                             "chi": list("辰未寅卯" if t < 42 else "午未寅卯")})
            return rows, 0

        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            with (
                patch.object(bat_tu_groups, "grouped_board_frames", return_value=plan),
                patch.object(bat_tu_overlay, "sample_at", return_value=(names, 60, 1280, 720)),
                patch.object(bat_tu_overlay, "run_gemini", side_effect=read_frames) as read,
            ):
                entries, _ = bat_tu_overlay.auto_detect("video.mp4", None, directory / "moc-bat-tu.json",
                                                        backend="gemini", evidence_dir=directory, grouped=True)
            self.assertEqual(read.call_args_list, [call(directory, [names[0], names[2], names[4]]),
                                                   call(directory, [names[5]])])
            self.assertEqual([(row["start"], row["end"], row["chi"][0]) for row in entries],
                             [(0, 24, "辰"), (24, 42, "辰"), (42, 60, "午")])

    def test_archive_reuse_requires_the_same_video_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = "Playlist"
            archive = root / "Ket-qua" / folder / "La-so-tieng-Viet/001-video"
            archive.mkdir(parents=True)
            Image.new("RGB", (20, 20)).save(archive / "chart.png")
            manifest = archive / "moc-chen.json"
            source = "https://www.youtube.com/watch?v=U6gahPARXAE"
            manifest.write_text(json.dumps({"nguon": source, "dich_vu": "codex",
                                            "images": ["chart.png"], "intervals": [[1, 8, 0]]}))
            job = root / "job"
            job.mkdir()
            (job / "playlist.json").write_text(json.dumps({"folder": folder}))
            demo.save_auto_chart(job, {"provider": "gemini", "layout": "corner-left"})
            with patch.object(demo, "ROOT", root), patch.object(demo, "job_source", return_value=source):
                demo.prepare_auto_chart(job, "not-a-video.mp4", bazi_topic=True)
            output = job / "la-so-vi.json"
            spec = json.loads(output.read_text())
            self.assertEqual((spec["provider"], spec["layout"], spec["intervals"]),
                             ("codex", "corner-left", [[1, 8, 0]]))
            output.unlink()
            with (
                patch.object(demo, "ROOT", root),
                patch.object(demo, "job_source", return_value="https://www.youtube.com/watch?v=267yWOH466Q"),
            ):
                self.assertFalse(demo.restore_playlist_chart(job, folder))
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
