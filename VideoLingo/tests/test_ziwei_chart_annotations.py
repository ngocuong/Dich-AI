from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cv2
import numpy as np
from PIL import Image, ImageFont

from core.ziwei_chart import (
    _annotation_reference, _chart_annotations, _draw_annotations, _resolve_hoi_stem, _same_annotations,
    render_translated_chart,
)


class ChartAnnotationTests(unittest.TestCase):
    def test_arrow_changes_are_detected_without_treating_cyan_selection_as_an_arrow(self):
        bounds = (30, 30, 350, 230)
        empty = np.full((260, 380, 3), 235, dtype=np.uint8)
        selected = empty.copy()
        cv2.rectangle(selected, (105, 77), (270, 178), (220, 190, 150), -1)
        drawn = empty.copy()
        cv2.arrowedLine(drawn, (110, 180), (264, 85), (180, 20, 20), 2, tipLength=.05)
        cv2.arrowedLine(drawn, (105, 30), (105, 20), (180, 20, 20), 2)

        def annotations(frame):
            return _annotation_reference(_chart_annotations(frame, bounds))

        self.assertTrue(_same_annotations(annotations(empty), annotations(selected)))
        self.assertFalse(_same_annotations(annotations(empty), annotations(drawn)))

    def test_red_arrows_are_part_of_the_chart_state(self):
        frame = np.full((260, 380, 3), 235, dtype=np.uint8)
        bounds = (30, 30, 350, 230)
        blue = frame.copy()
        red = frame.copy()
        cv2.arrowedLine(blue, (125, 90), (265, 165), (180, 20, 20), 3)
        cv2.arrowedLine(red, (125, 90), (265, 165), (20, 20, 180), 3)

        def reference(image):
            return _annotation_reference(_chart_annotations(image, bounds))

        self.assertFalse(_same_annotations(reference(red), reference(frame)))
        self.assertFalse(_same_annotations(reference(blue), reference(red)))

    def test_draw_arrows_inside_the_chart_and_beyond_all_four_edges(self):
        arrows = [
            {"from": [25, 75], "to": [75, 25], "zh": "科"},
            {"from": [20, 0], "to": [20, -3], "zh": "自化權"},
            {"from": [70, 100], "to": [70, 103], "zh": "自化忌"},
            {"from": [0, 40], "to": [-3, 40], "zh": "", "color": "red"},
            {"from": [100, 40], "to": [103, 40], "zh": "自化祿"},
        ]
        image = _draw_annotations(Image.new("RGB", (1600, 1000), "white"), arrows, "chart", ImageFont.load_default())
        self.assertEqual(image.getpixel((950, 602)), (36, 57, 139))
        self.assertEqual(image.getpixel((470, 82)), (36, 57, 139))
        self.assertEqual(image.getpixel((1270, 1122)), (36, 57, 139))
        self.assertEqual(image.getpixel((130, 502)), (168, 39, 54))
        self.assertEqual(image.getpixel((1770, 502)), (36, 57, 139))

    def test_resolve_missing_hoi_stem_from_tuat_when_ty_agrees(self):
        for chinese, tuat, hoi, ty_zh, ty_vi in (
            ("甲戌", "Giáp Tuất", "Ất Hợi", "丙子", "Bính Tý"),
            ("丙戌", "Bính Tuất", "Đinh Hợi", "戊子", "Mậu Tý"),
        ):
            cells = [
                {"row": 3, "col": 4, "zh": chinese},
                {"row": 4, "col": 4, "zh": "亥"},
                {"row": 4, "col": 3, "zh": ty_zh},
            ]
            lines = {(3, 4): [tuat], (4, 4): ["Hợi", "Chưa xác minh thiên can vì bị che."], (4, 3): [ty_vi]}
            _resolve_hoi_stem(cells, lines)
            self.assertEqual(lines[(4, 4)], [hoi])

    def test_leave_hoi_stem_unresolved_when_ty_conflicts(self):
        cells = [
            {"row": 3, "col": 4, "zh": "丙戌"},
            {"row": 4, "col": 4, "zh": "亥"},
            {"row": 4, "col": 3, "zh": "庚子"},
        ]
        lines = {(3, 4): ["Bính Tuất"], (4, 4): ["Hợi", "Chưa xác minh thiên can."], (4, 3): ["Canh Tý"]}
        _resolve_hoi_stem(cells, lines)
        self.assertEqual(lines[(4, 4)], ["Hợi", "Chưa xác minh thiên can."])

    @unittest.skipUnless(Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf").exists(), "chart font unavailable")
    def test_khoa_at_an_arrow_head_does_not_become_a_star_in_the_next_palace(self):
        cells = [{"row": row, "col": col, "zh": "空宮", "vi": ["Vô chính diệu"]}
                 for row in range(1, 5) for col in range(1, 5) if row in (1, 4) or col in (1, 4)]
        palace = cells[2]
        palace.update(zh="奴僕宮\n七殺\n廉貞祿", vi=["Cung Nô Bộc", "Thất Sát", "Liêm Trinh (Hóa Lộc)"])
        data = {"cells": cells, "arrows": [{"from": [25, 75], "to": [72, 28], "zh": "科"}],
                "arrow_coordinates": "chart"}
        with TemporaryDirectory() as directory:
            expected, actual = Path(directory) / "expected.png", Path(directory) / "actual.png"
            render_translated_chart(data, expected)
            palace["vi"].extend(["Khoa", "Kỵ Khoa"])
            palace["zh"] += "\n科\n忌科"
            render_translated_chart(data, actual)
            self.assertEqual(actual.read_bytes(), expected.read_bytes())


if __name__ == "__main__":
    unittest.main()
