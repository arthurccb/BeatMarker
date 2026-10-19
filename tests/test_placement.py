import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from beatmarker import placement  # noqa: E402

BEATS = [i * 0.5 for i in range(40)]  # 120 BPM, 20 s
DOWN = BEATS[::4]
COLORS = ["Red", "Yellow", "Green", "Cyan", "Blue", "Purple", "Pink", "Cream"]


def labels(beats=BEATS, downbeats=DOWN, **config):
    return placement.clean(beats, downbeats, config)[0]


def frames(window, duration, **options):
    return [f for f, _, _, _ in placement.marker_frames(labels(), window, duration, **options)]


class Window(unittest.TestCase):
    def test_first_fitting_candidate_wins(self):
        options = [("source time", 3600.0, 3610.0), ("source frames", 2.0, 12.0)]
        self.assertEqual(placement.source_window(options, 20.0), ("source frames", 2.0, 12.0))

    def test_none_fit(self):
        self.assertIsNone(placement.source_window([("a", None, 3.0), ("b", 30.0, 40.0)], 20.0))


class Cleanup(unittest.TestCase):
    def test_double_hit_is_removed(self):
        beats, removed = placement.remove_doubles(BEATS[:10] + [5.08] + BEATS[10:])
        self.assertEqual((beats, removed), (BEATS, 1))

    def test_double_hit_keeps_the_one_on_the_grid(self):
        beats, _ = placement.remove_doubles(BEATS[:10] + [4.92] + BEATS[10:])
        self.assertIn(5.0, beats)
        self.assertNotIn(4.92, beats)

    def test_half_beat_stretch_is_folded(self):
        halves = [10.0 + k * 0.25 for k in range(20)]  # 10.0 .. 14.75 counted twice as fast
        beats = [t for t in BEATS if t < 10] + halves + [t for t in BEATS if t >= 15]
        folded, dropped = placement.fold_double_time(beats)
        self.assertEqual(folded, BEATS)
        self.assertEqual(dropped, 10)

    def test_half_beat_stretch_with_a_skipped_half(self):
        halves = [10.0 + k * 0.25 for k in range(20) if k != 9]  # 12.25 missing
        beats = [t for t in BEATS if t < 10] + halves + [t for t in BEATS if t >= 15]
        folded, _ = placement.fold_double_time(beats)
        self.assertEqual(folded, BEATS)

    def test_missed_beat_is_filled(self):
        beats, added = placement.fill_missed([t for t in BEATS if t != 7.0])
        self.assertEqual((beats, added), (BEATS, 1))

    def test_half_speed_stretch_is_filled(self):
        sparse = [t for t in BEATS if t < 5 or t > 12 or (t * 2) % 2 == 0]  # 5-12 s: every other beat
        beats, added = placement.fill_missed(sparse)
        self.assertEqual(beats, BEATS)
        self.assertEqual(added, 7)

    def test_gradual_slowdown_is_left_alone(self):
        slowing = [0.5 * i for i in range(20)] + [9.5 + 0.55 * k + 0.02 * k * k for k in range(1, 10)]
        self.assertEqual(placement.fill_missed(slowing), (slowing, 0))

    def test_steady_tempo_is_left_alone(self):
        self.assertEqual(labels(), labels(remove_doubles=False, fold_double_time=False, fill_missed_beats=False))


class Bars(unittest.TestCase):
    def test_every_other_beat_marked_still_gives_4_beat_bars(self):
        downbeats = BEATS[:16:2] + BEATS[16::4]  # tracker hears 2-beat bars for the first 8 s
        starts = placement.bar_starts(BEATS, downbeats)
        self.assertEqual([i for i, s in enumerate(starts) if s], list(range(0, 40, 4)))

    def test_stray_downbeat_does_not_shift_the_count(self):
        starts = placement.bar_starts(BEATS, DOWN + [BEATS[21]])
        self.assertEqual([i for i, s in enumerate(starts) if s], list(range(0, 40, 4)))

    def test_lasting_shift_is_followed(self):
        downbeats = BEATS[0:20:4] + BEATS[22::4]  # a 2-beat bar at 10 s, then the count moves
        starts = [i for i, s in enumerate(placement.bar_starts(BEATS, downbeats)) if s]
        self.assertEqual(starts, [0, 4, 8, 12, 16, 22, 26, 30, 34, 38])

    def test_pickup_beats_before_first_bar(self):
        found = placement.label_beats([0.0, 0.5, 1.0, 1.5, 2.0], [False, False, True, False, False])
        self.assertEqual([(bar, n) for _, bar, n, _ in found], [(0, 3), (0, 4), (1, 1), (1, 2), (1, 3)])


class Unsure(unittest.TestCase):
    def test_steady_and_live_timing_are_sure(self):
        wobbly = [sum(0.5 + (0.04 if k % 3 == 0 else -0.02) for k in range(i)) for i in range(40)]
        self.assertEqual(placement.unsure_beats(BEATS), set())
        self.assertEqual(placement.unsure_beats(wobbly), set())

    def test_ritardando_is_sure(self):
        slowing = [0.5 * i for i in range(30)] + [14.5 + sum(0.5 * 1.06 ** j for j in range(1, k + 1)) for k in range(1, 10)]
        self.assertEqual(placement.unsure_beats(slowing), set())

    def test_irregular_stretch_is_unsure(self):
        messy = [0.0, 0.3, 0.9, 1.1, 1.8, 2.05, 2.8]
        beats = messy + [3.3 + 0.5 * k for k in range(30)]
        unsure = placement.unsure_beats(beats)
        self.assertTrue(set(range(0, 7)) <= unsure)
        self.assertFalse(unsure & set(range(9, len(beats))))

    def test_marker_carries_the_flag(self):
        messy = [0.0, 0.3, 0.9, 1.1, 1.8, 2.05, 2.8] + [3.3 + 0.5 * k for k in range(30)]
        found = placement.clean(messy, [0.0, 3.3], {"fill_missed_beats": False, "remove_doubles": False, "grid": "follow"})[0]
        placed = placement.marker_frames(found, (0.0, 18.3), 458)
        self.assertTrue(placed[0][3])
        self.assertFalse(placed[-1][3])


# 142 BPM, reported on the tracker's 20 ms raster, with a 30-beat stretch where it lost the pulse
TRUE_142 = [3.0 + k * 60 / 142 for k in range(200)]
HEARD_142 = [round(t / 0.02) * 0.02 for t in TRUE_142[:80]] + [TRUE_142[80] + 0.37 * k for k in range(1, 30)]     + [round(t / 0.02) * 0.02 for t in TRUE_142[110:]]


class Grid(unittest.TestCase):
    TRUE, HEARD = TRUE_142, HEARD_142

    def test_fit_recovers_exact_tempo_and_phase(self):
        grid = placement.fit_grid(self.HEARD)
        self.assertAlmostEqual(60 / grid["period"], 142, delta=0.01)
        self.assertLess(abs(placement.steady_beats(grid, 2.9, 3.1)[0] - 3.0), 0.003)
        self.assertGreater(grid["share"], 0.8)

    def test_steady_grid_bridges_the_lost_stretch(self):
        found, report = placement.clean(self.HEARD, self.HEARD[::4], {})
        self.assertEqual(report["grid"], "steady")
        times = [t for t, _, _, _, _ in found]
        self.assertEqual(len(times), 200)
        self.assertLess(max(abs(a - b) for a, b in zip(times, self.TRUE)), 0.003)
        unsure = [i for i, label in enumerate(found) if label[4]]
        self.assertTrue(unsure and min(unsure) >= 80 and max(unsure) <= 110)

    def test_drifting_tempo_is_followed(self):
        live, t = [], 0.0
        for k in range(120):
            live.append(round(t, 3))
            t += 0.5 * (1 + 0.15 * k / 120)  # slows down 15% over the song
        found, report = placement.clean(live, live[::4], {})
        self.assertEqual(report["grid"], "follow")
        self.assertEqual([x for x, _, _, _, _ in found], live)

    def test_grid_follow_keeps_detected_beats(self):
        self.assertEqual(placement.clean(self.HEARD, self.HEARD[::4], {"grid": "follow"})[1]["grid"], "follow")


class Meter(unittest.TestCase):
    def test_four_four_with_some_two_beat_bars(self):
        self.assertEqual(placement.detect_meter(BEATS, BEATS[:16:2] + BEATS[16::4]), 4)

    def test_six_beat_bars(self):
        self.assertEqual(placement.detect_meter(BEATS, BEATS[::6] + BEATS[3:4]), 6)

    def test_three_beat_bars(self):
        self.assertEqual(placement.detect_meter(BEATS, BEATS[::3]), 3)

    def test_clean_uses_detected_meter(self):
        found, report = placement.clean(BEATS, BEATS[::6], {"beats_per_bar": "auto"})
        self.assertEqual(report["beats_per_bar"], 6)
        self.assertEqual([n for _, _, n, _, _ in found[:7]], [1, 2, 3, 4, 5, 6, 1])


class Colors(unittest.TestCase):
    def test_eight_beat_cycle_spans_two_bars(self):
        cycle = [placement.color_for(bar, n, COLORS) for _, bar, n, _, _ in labels()[:16]]
        self.assertEqual(cycle, COLORS + COLORS)

    def test_six_beat_bars_cycle_every_bar(self):
        per_cycle = placement.cycle_bars(6)
        self.assertEqual([placement.color_for(bar, n, COLORS, 6, per_cycle) for bar in (1, 2) for n in range(1, 7)],
                         COLORS[:6] * 2)

    def test_three_and_six_give_the_same_colours(self):
        as_three = [placement.color_for(bar, n, COLORS, 3, placement.cycle_bars(3)) for bar in (1, 2, 3, 4) for n in (1, 2, 3)]
        self.assertEqual(as_three, COLORS[:6] * 2)

    def test_pickup_beats_continue_the_cycle(self):
        self.assertEqual(placement.color_for(0, 4, COLORS), "Cream")


class Frames(unittest.TestCase):
    def test_untrimmed_clip_at_25fps(self):
        self.assertEqual(frames((0.0, 20.0), 500)[:5], [0, 12, 25, 38, 50])  # 12.5 rounds to even

    def test_trimmed_clip_starts_counting_at_its_first_frame(self):
        self.assertEqual(frames((2.0, 4.0), 50), [0, 12, 25, 38])

    def test_trimmed_clip_counts_from_the_start_of_the_file(self):
        self.assertEqual(frames((2.0, 4.0), 50, from_file_start=True), [50, 62, 75, 88])

    def test_faster_clip_counts_in_its_own_frames(self):  # 110%: 213.58 s of file in 4660 frames at 24 fps
        placed = frames((0.0, 213.58), 4660, from_file_start=True)
        self.assertEqual(placed[:3], [0, 11, 22])
        self.assertLess(placed[-1], 4660)

    def test_trimmed_clip_matches_untrimmed(self):
        # Resolve reports clip lengths with fractions of a frame; 24 fps, trimmed by 1.4 s
        whole = frames((0.0, 20.0), 480.0, from_file_start=True)
        trimmed = frames((1.4, 20.0), 446.4, from_file_start=True)
        self.assertEqual(trimmed, [f for f in whole if f >= 34])

    def test_trimmed_and_faster_clip(self):
        self.assertEqual(frames((2.0, 4.0), 25, from_file_start=True), [25, 31, 38, 44])

    def test_double_speed_clip_packs_beats_closer(self):
        self.assertEqual(frames((0.0, 4.0), 50), [0, 6, 12, 19, 25, 31, 38, 44])

    def test_reversed_clip(self):
        placed = placement.marker_frames(labels(), (4.0, 2.0), 50)
        self.assertEqual([f for f, _, _, _ in placed], [0, 12, 25, 38])
        self.assertEqual(placed[0][2], 1)  # 4.0 s starts a bar and plays first when reversed

    def test_downbeats_only_and_every_n(self):
        self.assertEqual(len(frames((0.0, 20.0), 500, mode="downbeats")), 10)
        self.assertEqual(len(frames((0.0, 20.0), 500, every=2)), 20)


if __name__ == "__main__":
    unittest.main()
