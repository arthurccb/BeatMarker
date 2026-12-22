import sys
from pathlib import Path
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from beatmarker import stretch  # noqa: E402


class ChangedSpan(unittest.TestCase):
    def test_nothing_changes(self):
        self.assertIsNone(stretch.changed_span([(0, 0), (100, 100), (200, 200)], 10))

    def test_only_the_changed_part_with_margins(self):
        points = [(0, 0), (1000, 1000), (2000, 1900), (3000, 2800), (4000, 3800), (5000, 4800)]
        span = stretch.changed_span(points, 100)
        self.assertEqual(span, [(900, 900), (1000, 1000), (2000, 1900), (3000, 2800), (3100, 2900)])

    def test_margin_stops_at_the_ends(self):
        points = [(0, 0), (1000, 900), (2000, 1900)]
        self.assertEqual(stretch.changed_span(points, 5000), [(0, 0), (1000, 900), (2000, 1900)])


class KeepKeyPart(unittest.TestCase):
    def test_short_changed_span_smaller_than_fade_does_not_crash(self):
        samples = np.ones((2000, 2), dtype=np.float32)
        points = [(0, 0), (1000, 1000), (1100, 1050), (2000, 1950)]
        # Mock keep_key to return a tiny stretched buffer (< fade=960)
        with mock.patch.object(stretch, "changed_span", return_value=[(950, 950), (1000, 1000), (1100, 1050), (1150, 1100)]), \
             mock.patch.object(stretch, "keep_key", side_effect=lambda s, p, n, w: np.full((n, 2), 0.5, dtype=np.float32)):
            out = stretch.keep_key_part(samples, points, 1950, work="unused", fade=960)
        self.assertEqual(out.shape, (1950, 2))
        self.assertTrue(np.isfinite(out).all())


if __name__ == "__main__":
    unittest.main()
