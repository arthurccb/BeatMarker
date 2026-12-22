"""The Resolve side of transitions against stand-ins for Resolve's objects (no Resolve, no render)."""

import sys
from pathlib import Path
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from beatmarker import resolve_side, transition_side  # noqa: E402

FPS = 24.0


class Pool:
    def __init__(self, path):
        self.path = path

    def GetClipProperty(self, key):
        return {"File Path": self.path, "FPS": FPS}.get(key)


class Item:
    def __init__(self, name, path, start, source_start, seconds, track="audio"):
        self.name, self.pool, self.track = name, Pool(path), track
        self.start, self.source_start, self.frames = start, source_start, seconds * FPS
        self.enabled, self.markers = True, {}

    def GetName(self): return self.name
    def GetMediaPoolItem(self): return self.pool
    def GetStart(self, subframe=False): return self.start
    def GetEnd(self, subframe=False): return self.start + self.frames
    def GetDuration(self, subframe=False): return self.frames
    def GetLeftOffset(self, subframe=False): return self.source_start * FPS
    def GetSourceStartTime(self): return self.source_start
    def GetSourceEndTime(self): return self.source_start + self.frames / FPS
    def GetSourceStartFrame(self): return self.source_start * FPS
    def GetSourceEndFrame(self): return self.source_start * FPS + self.frames - 1
    def GetSpeed(self): return {"Percentage": 100.0}
    def GetTrackTypeAndIndex(self): return [self.track, 1]
    def SetClipEnabled(self, on): self.enabled = on; return True
    def GetMarkers(self): return dict(self.markers)
    def DeleteMarkerAtFrame(self, frame): return self.markers.pop(frame, None) is not None

    def AddMarker(self, frame, color, name, note, duration, data):
        self.markers[frame] = {"color": color, "name": name, "customData": data}
        return True


class MediaPool:
    def __init__(self):
        self.placed = []

    def GetRootFolder(self): return mock.Mock(GetSubFolderList=lambda: [])
    def GetCurrentFolder(self): return None
    def SetCurrentFolder(self, folder): return True
    def AddSubFolder(self, parent, name): return mock.Mock()
    def ImportMedia(self, paths): return [mock.Mock(path=paths[0])]

    def AppendToTimeline(self, infos):
        info = infos[0]
        item = Item("render", "", info["recordFrame"], 0.0, (info["endFrame"] + 1) / FPS)
        self.placed.append((info, item))
        return [item]


class Timeline:
    def __init__(self, items):
        self.items, self.tracks, self.names, self.markers = items, 2, {}, {}
        self.contents = {("audio", 1): ["out"], ("audio", 2): ["in"]}

    def GetItemListInTrack(self, kind, index): return self.contents.get((kind, index), [])
    def DeleteTrack(self, kind, index): self.tracks -= kind == "audio"; return True
    def GetMarkers(self): return dict(self.markers)
    def DeleteMarkerAtFrame(self, frame): return self.markers.pop(frame, None) is not None

    def AddMarker(self, frame, color, name, note, duration, data):
        self.markers[frame] = {"color": color, "name": name, "customData": data}
        return True

    def GetSelectedClips(self): return self.items
    def GetSetting(self, key): return FPS
    def GetName(self): return "test"
    def GetStartFrame(self): return 86400
    def AddTrack(self, kind, sub):
        self.tracks += 1
        self.contents[(kind, self.tracks)] = ["render"]
        return True
    def GetTrackCount(self, kind): return self.tracks
    def SetTrackName(self, kind, index, name): self.names[index] = name; return True


def grid(bpm, seconds, start=0.25):
    beats, t = [], start
    while t < seconds:
        beats.append(round(t, 4))
        t += 60.0 / bpm
    return beats


class Transition(unittest.TestCase):
    def setUp(self):
        folder = Path(tempfile.mkdtemp())
        self.out_file, self.in_file = folder / "out.flac", folder / "in.flac"
        self.out_file.write_bytes(b"x")
        self.in_file.write_bytes(b"x")
        songs = {str(self.out_file): (grid(128, 200), 200.0), str(self.in_file): (grid(120, 180), 180.0)}

        def analyze(path, timeout, device="auto"):
            beats, duration = songs[path]
            return {"ok": True, "beats": beats, "downbeats": beats[::4], "bpm": None, "duration": duration, "cached": True}
        # outgoing at the timeline start; incoming from 10 s into its file, 150 s later
        self.out_item = Item("Out", str(self.out_file), 86400, 0.0, 200.0)
        self.in_item = Item("In", str(self.in_file), 86400 + 150 * FPS, 10.0, 170.0)
        video = Item("In video", str(self.in_file), 86400 + 150 * FPS, 10.0, 170.0, track="video")
        self.timeline = Timeline([self.in_item, video, self.out_item])
        self.pool = MediaPool()
        project = mock.Mock(GetCurrentTimeline=lambda: self.timeline, GetMediaPool=lambda: self.pool)
        self.resolve = mock.Mock()
        self.resolve.GetProjectManager.return_value.GetCurrentProject.return_value = project
        self.renders = []

        def run_stretch(job, timeout, label):
            self.renders.append(job)
            seconds = job["map"][-1][1] - job["timeline_start"]
            return {"ok": True, "out": job["out"], "seconds": seconds}
        self.patches = [mock.patch.object(resolve_side, "analyze", analyze),
                        mock.patch.object(transition_side, "run_stretch", run_stretch),
                        mock.patch.object(resolve_side, "load_config", lambda: dict(resolve_side.DEFAULTS))]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()

    def choices(self, **changes):
        return dict({"who": "incoming", "sync_bars": 8, "ramp_bars": 4, "final_bpm": None, "pitch": "keep"}, **changes)

    def test_prepare_orders_by_start_and_skips_video(self):
        ctx = transition_side.prepare(self.resolve)
        self.assertEqual((ctx["out"]["name"], ctx["in"]["name"]), ("Out", "In"))

    def test_incoming_follows(self):
        ctx = transition_side.prepare(self.resolve)
        message = transition_side.apply(ctx, self.choices())
        self.assertEqual(len(self.renders), 1)
        self.assertFalse(self.in_item.enabled)
        self.assertTrue(self.out_item.enabled)
        info, render = self.pool.placed[0]
        self.assertEqual((info["trackIndex"], info["mediaType"]), (3, 2))
        self.assertEqual(self.timeline.names[3], "Beat-matched in")
        job = self.renders[0]
        self.assertEqual(info["recordFrame"], round(job["timeline_start"] * FPS))
        # every marker on the render in the sync stretch sits on an outgoing beat
        out_frames = {round((t - 0.0) * FPS + 86400) for t in grid(128, 200)}
        bar_frames = sorted(f + info["recordFrame"] for f, m in render.markers.items())
        self.assertTrue(len(bar_frames) > 100)
        first_sync = [f for f in bar_frames if f >= 86400 + 150 * FPS][:8 * 4]
        self.assertTrue(all(min(abs(f - o) for o in out_frames) <= 1 for f in first_sync))
        self.assertIn("128 BPM", message)

    def test_render_knows_its_beats(self):
        ctx = transition_side.prepare(self.resolve)
        transition_side.apply(ctx, self.choices())
        job = self.renders[0]
        self.assertTrue(job["beats"] and job["downbeats"])
        self.assertTrue(set(job["downbeats"]) <= set(job["beats"]))

    def test_mix_points_are_marked_and_replaced(self):
        ctx = transition_side.prepare(self.resolve)
        transition_side.apply(ctx, self.choices())
        names = sorted(m["name"] for m in self.timeline.markers.values())
        self.assertEqual(names, ["Mix: incoming at its tempo", "Mix: incoming eases", "Mix: songs meet"])
        meet = [f for f, m in self.timeline.markers.items() if m["name"] == "Mix: songs meet"][0]
        self.assertTrue(140 * FPS <= meet <= 160 * FPS)  # frames count from the timeline start
        transition_side.apply(transition_side.prepare(self.resolve), self.choices(sync_bars=4))
        self.assertEqual(len(self.timeline.markers), 3)

    def test_empty_tracks_are_kept_by_default(self):
        for index in (3, 4, 5):
            self.timeline.contents[("audio", index)] = []
        self.timeline.tracks = 5
        transition_side.apply(transition_side.prepare(self.resolve), self.choices())
        self.assertEqual(self.timeline.tracks, 6)  # existing empty tracks stay untouched + new render track

    def test_empty_tracks_are_removed_when_enabled(self):
        for index in (3, 4, 5):
            self.timeline.contents[("audio", index)] = []
        self.timeline.tracks = 5
        ctx = transition_side.prepare(self.resolve)
        ctx["config"]["delete_empty_tracks"] = True
        transition_side.apply(ctx, self.choices())
        self.assertEqual(self.timeline.tracks, 3)  # 1 and 2 with songs, plus the new render track

    def test_render_of_a_render_keeps_a_short_name(self):
        ctx = transition_side.prepare(self.resolve)
        ctx["in"]["path"] = str(Path(ctx["in"]["path"]).with_name("Song - in incoming - 20261020-211330.wav"))
        transition_side.apply(ctx, self.choices())
        self.assertTrue(Path(self.renders[0]["out"]).name.startswith("Song - in incoming - "))
        self.assertEqual(Path(self.renders[0]["out"]).name.count(" - in incoming - "), 1)

    def test_outgoing_leads_renders_both(self):
        ctx = transition_side.prepare(self.resolve)
        transition_side.apply(ctx, self.choices(who="outgoing"))
        self.assertEqual(len(self.renders), 2)
        self.assertFalse(self.out_item.enabled)
        self.assertEqual(sorted(self.timeline.names.values()), ["Beat-matched in", "Beat-matched out"])

    def test_needs_two_songs(self):
        self.timeline.items = [self.out_item]
        self.assertIn("exactly two", transition_side.prepare(self.resolve))

    def test_songs_must_overlap(self):
        self.in_item.start = 86400 + 260 * FPS
        self.assertIn("Overlap", transition_side.prepare(self.resolve))


if __name__ == "__main__":
    unittest.main()
