"""Dubbing must use the same subtitle text that generated its audio tasks."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

import core._8_1_audio_task as audio_tasks
import core._8_2_dub_chunks as dub_chunks
from core.utils.task_literals import parse_task_literal


class DubbingSubtitleSourceTests(unittest.TestCase):
    def test_display_rewrite_does_not_break_dubbing_matching(self):
        audio_text = "cung Điền Trạch trong giai đoạn Thiếu niên (1–12 tuổi) có Kỵ không?"
        display_text = "cung Điền Trạch trong giai đoạn Thiếu niên 1–12 tuổi có Kỵ không?"
        source_text = "少小限的田宅是不是有忌？"
        original_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as directory:
            try:
                os.chdir(directory)
                Path('output/audio').mkdir(parents=True)
                for name, text in [
                    ('audio/trans_subs_for_audio.srt', audio_text),
                    ('audio/src_subs_for_audio.srt', source_text),
                    ('trans.srt', display_text),
                    ('src.srt', source_text),
                ]:
                    Path('output', name).write_text(
                        f'1\n00:00:05,000 --> 00:00:10,000\n{text}\n\n', encoding='utf-8',
                    )
                with patch.object(audio_tasks, 'load_key', return_value=0.5):
                    tasks = audio_tasks.process_srt()
                tasks.to_excel('output/audio/tts_tasks.xlsx', index=False)
                with patch.object(dub_chunks, 'analyze_subtitle_timing_and_speed', side_effect=lambda df: df), \
                        patch.object(dub_chunks, 'process_cutoffs', side_effect=lambda df: df):
                    dub_chunks.gen_dub_chunks()
                result = pd.read_excel('output/audio/tts_tasks.xlsx')
                self.assertEqual(parse_task_literal(result.iloc[0]['lines']), [tasks.iloc[0]['text']])
                self.assertEqual(parse_task_literal(result.iloc[0]['src_lines']), [source_text])
            finally:
                os.chdir(original_cwd)
