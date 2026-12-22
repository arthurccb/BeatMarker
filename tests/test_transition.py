import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from beatmarker import transition  # noqa: E402


def grid(bpm, count, start=0.0):
    return [start + k * 60.0 / bpm for k in range(count)]


OUT = grid(128, 400, start=10.0)   # outgoing, on the timeline
IN = grid(120, 300, start=1.0)     # incoming, in its file
OUT_AT, IN_AT = 256, 8             # incoming bar 3 meets outgoing bar 65


def gaps(times, first, last):
    return [times[i + 1] - times[i] for i in range(first, last)]


class Incoming(unittest.TestCase):
    def setUp(self):
        self.result = transition.plan(OUT, IN, OUT_AT, IN_AT, sync=32, ramp=16)
        self.times = self.result["incoming"]

    def test_outgoing_is_untouched(self):
        self.assertEqual(self.result["outgoing"], OUT)

    def test_sync_beats_land_on_outgoing_beats(self):
        for m in range(-IN_AT, 32):
            self.assertAlmostEqual(self.times[IN_AT + m], OUT[OUT_AT + m], places=9)

    def test_ramp_eases_to_own_tempo(self):
        ramp = gaps(self.times, IN_AT + 31, IN_AT + 31 + 16)
        self.assertTrue(all(b >= a for a, b in zip(ramp, ramp[1:])))  # 128 -> 120 BPM: gaps grow
        self.assertLess(ramp[0] - 60 / 128, 0.002)
        self.assertLess(60 / 120 - ramp[-1], 0.002)

    def test_after_ramp_original_tempo(self):
        for gap in gaps(self.times, IN_AT + 31 + 16, len(IN) - 1):
            self.assertAlmostEqual(gap, 0.5, places=9)

    def test_report(self):
        report = self.result["report"]
        self.assertAlmostEqual(report["outgoing_bpm"], 128, places=2)
        self.assertAlmostEqual(report["incoming_bpm"], 120, places=2)
        self.assertAlmostEqual(report["final_bpm"], 120, places=2)
        self.assertAlmostEqual(report["sync_seconds"], 32 * 60 / 128, places=3)


class OtherModes(unittest.TestCase):
    def test_outgoing_leads(self):
        result = transition.plan(OUT, IN, OUT_AT, IN_AT, sync=32, ramp=16, who="outgoing")
        out, inc = result["outgoing"], result["incoming"]
        first = OUT_AT - IN_AT  # where the incoming song's first beat plays
        self.assertEqual(out[:first - 16], OUT[:first - 16])  # untouched before its ramp
        for gap in gaps(out, first, len(out) - 1):
            self.assertAlmostEqual(gap, 0.5, places=9)  # then at the incoming tempo
        for gap in gaps(inc, 0, len(inc) - 1):
            self.assertAlmostEqual(gap, 0.5, places=9)  # incoming plays as recorded
        self.assertAlmostEqual(inc[IN_AT], out[OUT_AT], places=9)

    def test_meet_in_the_middle(self):
        result = transition.plan(OUT, IN, OUT_AT, IN_AT, sync=32, ramp=16, who="middle")
        out, inc = result["outgoing"], result["incoming"]
        middle = 60 / 124
        self.assertAlmostEqual(out[OUT_AT + 1] - out[OUT_AT], middle, places=9)
        for m in range(32):
            self.assertAlmostEqual(inc[IN_AT + m], out[OUT_AT + m], places=9)
        self.assertAlmostEqual(inc[-1] - inc[-2], 0.5, places=9)

    def test_chosen_final_tempo(self):
        result = transition.plan(OUT, IN, OUT_AT, IN_AT, sync=32, ramp=16, final_bpm=125)
        inc = result["incoming"]
        self.assertAlmostEqual(inc[-1] - inc[-2], 60 / 125, places=9)

    def test_unknown_mode(self):
        with self.assertRaises(ValueError):
            transition.plan(OUT, IN, OUT_AT, IN_AT, who="sideways")

    def test_invalid_final_bpm_rejected(self):
        for bad in (0, -120, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                transition.plan(OUT, IN, OUT_AT, IN_AT, final_bpm=bad)

    def test_single_beat_rejected_cleanly(self):
        with self.assertRaises(ValueError):
            transition.plan([1.0], IN, 0, 0)


class LiveTiming(unittest.TestCase):
    def test_follows_a_drifting_outgoing_song(self):
        drifting, t = [], 10.0
        for k in range(400):
            drifting.append(t)
            t += 0.47 + 0.01 * ((k * 7) % 5 - 2) / 2  # +-1% wobble
        times = transition.plan(drifting, IN, OUT_AT, IN_AT, sync=32, ramp=16)["incoming"]
        for m in range(32):
            self.assertAlmostEqual(times[IN_AT + m], drifting[OUT_AT + m], places=9)

    def test_sync_past_the_end_of_the_outgoing_song(self):
        short = OUT[:OUT_AT + 10]
        times = transition.plan(short, IN, OUT_AT, IN_AT, sync=32, ramp=16)["incoming"]
        self.assertAlmostEqual(times[IN_AT + 9], short[-1], places=9)
        self.assertAlmostEqual(times[IN_AT + 11] - times[IN_AT + 10], 60 / 128, places=6)  # tempo held


class Timemap(unittest.TestCase):
    def test_ends_are_added_and_stretched_like_their_gap(self):
        beats, times = [1.0, 2.0, 3.0], [11.0, 13.0, 14.0]
        pairs = transition.timemap(beats, times, 0.5, 3.5)
        self.assertEqual(pairs, [(0.5, 10.0), (1.0, 11.0), (2.0, 13.0), (3.0, 14.0), (3.5, 14.5)])

    def test_window_inside(self):
        self.assertEqual(transition.timemap([1.0, 2.0, 3.0], [11.0, 13.0, 14.0], 1.5, 2.0),
                         [(1.5, 12.0), (2.0, 13.0)])


class Meeting(unittest.TestCase):
    @staticmethod
    def labels(times):
        return [(t, i // 4 + 1, i % 4 + 1, i, False) for i, t in enumerate(times)]

    def test_first_incoming_bar_meets_nearest_outgoing_bar(self):
        out = self.labels(grid(120, 200))       # timeline offset 0
        inc = self.labels(grid(120, 100, 0.25))  # first bar start at 0.25 s in its file
        # incoming file starts at 40.0 on the timeline, so its bar 1 plays at 40.25; nearest
        # outgoing bar start is 40.0 (beat 80)
        self.assertEqual(transition.meeting_point(out, inc, 0.0, 40.0), (80, 0))

    def test_in_point_skips_earlier_bars(self):
        out = self.labels(grid(120, 200))
        inc = self.labels(grid(120, 100))
        self.assertEqual(transition.meeting_point(out, inc, 0.0, 30.0, in_start=1.2)[1], 4)


if __name__ == "__main__":
    unittest.main()
