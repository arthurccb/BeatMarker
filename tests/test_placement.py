import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from beatmarker import placement  # noqa: E402

BEATS = [i * 0.5 for i in range(40)]  # 120 BPM, 20 s
DOWN = BEATS[::4]


class Window(unittest.TestCase):
    def test_first_fitting_candidate_wins(self):
        options = [("source time", 3600.0, 3610.0), ("source frames", 2.0, 12.0)]
        self.assertEqual(placement.source_window(options, 20.0), ("source frames", 2.0, 12.0))

    def test_none_fit(self):
        self.assertIsNone(placement.source_window([("a", None, 3.0), ("b", 30.0, 40.0)], 20.0))


class Frames(unittest.TestCase):
    def test_untrimmed_clip_at_25fps(self):
        frames = placement.marker_frames(BEATS, DOWN, (0.0, 20.0), 500)
        self.assertEqual([f for f, _, _ in frames[:5]], [0, 12, 25, 38, 50])  # 12.5 rounds to even
        self.assertEqual([(n, d) for _, n, d in frames[:5]], [(1, True), (2, False), (3, False), (4, False), (1, True)])

    def test_trimmed_clip_starts_counting_at_its_first_frame(self):
        frames = placement.marker_frames(BEATS, DOWN, (2.0, 4.0), 50)
        self.assertEqual([f for f, _, _ in frames], [0, 12, 25, 38])

    def test_origin_offset_is_added(self):
        frames = placement.marker_frames(BEATS, DOWN, (2.0, 4.0), 50, origin_offset=50)
        self.assertEqual(frames[0][0], 50)

    def test_double_speed_clip_packs_beats_closer(self):
        frames = placement.marker_frames(BEATS, DOWN, (0.0, 4.0), 50)  # 4 s of source in 2 s
        self.assertEqual([f for f, _, _ in frames], [0, 6, 12, 19, 25, 31, 38, 44])

    def test_reversed_clip(self):
        frames = placement.marker_frames(BEATS, DOWN, (4.0, 2.0), 50)
        self.assertEqual([f for f, _, _ in frames], [0, 12, 25, 38])
        self.assertTrue(frames[0][2])  # 4.0 s is a downbeat and plays first when reversed

    def test_downbeats_only_and_every_n(self):
        down = placement.marker_frames(BEATS, DOWN, (0.0, 20.0), 500, mode="downbeats")
        self.assertTrue(all(d for _, _, d in down))
        self.assertEqual(len(down), 10)
        halves = placement.marker_frames(BEATS, DOWN, (0.0, 20.0), 500, every=2)
        self.assertEqual(len(halves), 20)

    def test_pickup_beats_before_first_downbeat(self):
        labels = placement.beat_labels([0.0, 0.5, 1.0, 1.5, 2.0], [1.0])
        self.assertEqual([n for _, n, _, _ in labels], [3, 4, 1, 2, 3])


if __name__ == "__main__":
    unittest.main()
