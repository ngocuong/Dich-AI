"""Failed videos keep their working files instead of deleting them."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import batch_vietsub as batch


class BatchRecoveryTests(unittest.TestCase):
    def test_failed_video_keeps_subtitles_and_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'output'
            output.mkdir()
            (output / 'trans.srt').write_text('Phụ đề đã dịch', encoding='utf-8')
            (output / 'source.mp4').write_bytes(b'original video')
            current = root / '.dang-lam.txt'
            key = 'https://www.youtube.com/watch?v=GUgB0mGXQxc'
            current.write_text(key)
            with patch.multiple(batch, OUT=output, CURRENT=current, FAILED=root / 'failed'):
                batch.preserve_failed(key, ValueError('Matching failed'))
            saved = list((root / 'failed').iterdir())
            self.assertEqual(len(saved), 1)
            self.assertEqual((saved[0] / 'output/trans.srt').read_text(), 'Phụ đề đã dịch')
            self.assertEqual((saved[0] / 'output/source.mp4').read_bytes(), b'original video')
            self.assertEqual((saved[0] / 'nguon.txt').read_text(), key)
            self.assertEqual((saved[0] / 'loi.txt').read_text(), 'Matching failed')
            self.assertFalse(current.exists())

    def test_repeated_failures_do_not_overwrite_previous_work(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.multiple(batch, OUT=root / 'output', CURRENT=root / '.current', FAILED=root / 'failed'):
                for text in ['bản đầu', 'bản sau']:
                    batch.OUT.mkdir()
                    (batch.OUT / 'trans.srt').write_text(text, encoding='utf-8')
                    batch.preserve_failed('https://youtu.be/GUgB0mGXQxc', 'error')
            self.assertEqual(
                {p.read_text() for p in (root / 'failed').glob('*/output/trans.srt')},
                {'bản đầu', 'bản sau'},
            )
