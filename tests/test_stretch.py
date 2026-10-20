import sys
from pathlib import Path
import unittest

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


if __name__ == "__main__":
    unittest.main()
