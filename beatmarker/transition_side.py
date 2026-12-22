"""Beat-matched transition between two selected clips. Runs inside Resolve (Workspace > Scripts).

prepare() reads the two clips and their beats; apply() renders the song(s) that change tempo with
stretch.py in .venv, puts the renders on new audio tracks and disables (never deletes) the
original clips, so the old state is one click away.
"""

from datetime import datetime
import json
import math
from pathlib import Path
import re

from beatmarker import resolve_side, transition
from beatmarker.resolve_side import Skip, number

ROOT = resolve_side.ROOT
STRETCH = ROOT / "beatmarker" / "stretch.py"
RENDERS = ROOT / "renders"
SETTINGS = ROOT / "last_transition.json"
BIN = "BeatMarker renders"
DEFAULTS = {"who": "incoming", "sync_bars": 16, "ramp_bars": 8, "final_bpm": None, "pitch": "keep"}


def remembered():
    settings = dict(DEFAULTS)
    try:
        settings.update(json.loads(SETTINGS.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return settings


def remember(choices):
    try:
        SETTINGS.write_text(json.dumps(choices), encoding="utf-8")
    except OSError:
        pass


def audio_items(items):
    """The clips on audio tracks (a selection often includes the linked video too)."""
    found = []
    for item in items:
        try:
            kind = item.GetTrackTypeAndIndex()[0]
        except Exception:  # noqa: BLE001 - older Resolve: no track info, keep the clip
            kind = "audio"
        if kind == "audio":
            found.append(item)
    return found


def prepare(resolve):
    """Context for the dialog, or a message string when the selection cannot be used."""
    config = resolve_side.load_config()
    project = resolve.GetProjectManager().GetCurrentProject()
    timeline = project.GetCurrentTimeline() if project else None
    if not timeline:
        return "Open a timeline first."
    if not hasattr(timeline, "GetSelectedClips"):
        return ("Your version of DaVinci Resolve does not expose Timeline.GetSelectedClips(). "
                "BeatMarker requires DaVinci Resolve Studio 21.0.4 or newer.")
    items = audio_items(timeline.GetSelectedClips() or [])
    if len(items) != 2:
        return ("Select exactly two songs on audio tracks: the one that is playing (outgoing) and the "
                "one that comes in after it, overlapping where the mix should happen.")
    fps = resolve_side.frame_rate(timeline.GetSetting("timelineFrameRate"))
    items.sort(key=lambda i: number(i.GetStart(True)) or 0)
    log = [f"transition timeline={timeline.GetName()} fps={fps}"]
    songs, analyses = [], {}
    for item in items:
        raw_speed = item.GetSpeed() if hasattr(item, "GetSpeed") else None
        speed = raw_speed.get("Percentage", 100.0) if isinstance(raw_speed, dict) else 100.0
        if abs(float(speed) - 100.0) > 0.01:
            return f"{item.GetName()} plays at {float(speed):g}% speed. Set both songs to 100%; the transition sets the tempo."
        try:
            path, result, window = resolve_side.song_of(item, fps, config, analyses, log)
        except Skip as skip:
            return str(skip)
        start, end = window[1], window[2]
        if end < start:
            return f"{item.GetName()} plays reversed; transitions need both songs playing forwards."
        bpm = result["cleanup"].get("bpm") or result.get("bpm")
        if len(result["labels"]) < 2 or not bpm:
            return f"{item.GetName()}: not enough beats were detected to build a beat-matched transition."
        songs.append({"item": item, "name": item.GetName(), "path": path, "result": result,
                      "window": (start, end), "frame": number(item.GetStart(True)),
                      "end_frame": number(item.GetEnd(True)) if hasattr(item, "GetEnd") else None,
                      "labels": result["labels"], "per_bar": result["cleanup"]["beats_per_bar"],
                      "bpm": bpm})
    out, inc = songs
    if out["end_frame"] is not None and inc["frame"] >= out["end_frame"]:
        return (f"{inc['name']} starts after {out['name']} ends. Overlap them on the timeline by about the "
                "length you want the two songs to play together.")
    return {"timeline": timeline, "project": project, "fps": fps, "config": config, "out": out, "in": inc, "log": log}


def offset(song, fps):
    """Timeline second at which second 0 of the song's file plays (clip at 100% speed)."""
    return song["frame"] / fps - song["window"][0]


def run_stretch(job, timeout, label):
    RENDERS.mkdir(exist_ok=True)
    job_file = Path(job["out"]).with_suffix(".json")
    job_file.write_text(json.dumps(job), encoding="utf-8")
    child = resolve_side.run_child([STRETCH, job_file], timeout, label)
    for line in reversed(child.stdout.splitlines()):
        if line.startswith("STRETCH_RESULT:"):
            result = json.loads(line[len("STRETCH_RESULT:"):])
            if not result.get("ok"):
                raise RuntimeError(result.get("error", "render failed"))
            job_file.unlink(missing_ok=True)
            return result
    raise RuntimeError("The renderer gave no result: " + (child.stderr or "")[-500:])


def render_song(song, beats, times, fps, tag, pitch, timeout):
    """Render one song so beats[i] plays at timeline second times[i]; returns placement info."""
    start, end = song["window"]
    pairs = transition.timemap(beats, times, start, end)
    begin = math.floor(pairs[0][1] * fps + 1e-6) / fps  # a whole frame: the render starts with silence up to it
    stem = re.sub(r"( - (in|out) \w+ - \d{8}-\d{6})+$", "", Path(song["path"]).stem)[:60]  # a render of a render
    out = RENDERS / f"{stem} - {tag} - {datetime.now():%Y%m%d-%H%M%S}.wav"
    beats = [t - begin for t in times]
    downbeats = [t - begin for t, label in zip(times, song["labels"]) if label[2] == 1]
    label = (f"Rendering {song['name']} at its new tempo ({'keep key' if pitch == 'keep' else 'vinyl'}). "
             "Only the part that changes tempo is stretched; this takes a few seconds per 10 s of it.")
    result = run_stretch({"file": song["path"], "start": start, "end": end, "map": pairs, "timeline_start": begin,
                          "pitch": pitch, "out": str(out), "beats": beats, "downbeats": downbeats}, timeout, label)
    return {"file": result["out"], "seconds": result["seconds"], "begin": begin}


def delete_empty_tracks(timeline, log):
    """Remove empty audio and video tracks (track 1 always stays), like Resolve's Delete Empty
    Tracks, so trying a transition several times does not pile up tracks."""
    removed = 0
    for kind in ("audio", "video"):
        for index in range(timeline.GetTrackCount(kind), 1, -1):
            if not timeline.GetItemListInTrack(kind, index):
                removed += bool(timeline.DeleteTrack(kind, index))
    log.append(f"empty tracks removed: {removed}")
    return removed


MIX_TAG = "beatmarker-mix"


def mark_mix_points(ctx, points):
    """Timeline markers at the transition's key moments; earlier ones over these clips are replaced.
    points: [(timeline second, name, note)]."""
    timeline, fps = ctx["timeline"], ctx["fps"]
    first = timeline.GetStartFrame()
    low = int(ctx["out"]["frame"]) - first
    high = int(ctx["in"]["end_frame"] or ctx["in"]["frame"] + 10 ** 7) - first
    for frame, info in (timeline.GetMarkers() or {}).items():
        if str(info.get("customData", "")) == MIX_TAG and low <= frame <= high:
            timeline.DeleteMarkerAtFrame(frame)
    for seconds, name, note in points:
        timeline.AddMarker(int(round(seconds * fps)) - first, "Fuchsia", name, note, 1, MIX_TAG)


def render_folder(media_pool):
    root = media_pool.GetRootFolder()
    for folder in root.GetSubFolderList() or []:
        if folder.GetName() == BIN:
            return folder
    return media_pool.AddSubFolder(root, BIN) or root


def place(ctx, song, render, times, track_name, log):
    """Import a render, put it on a new audio track at its frame, disable the original clip and mark
    the render's beats."""
    timeline, fps = ctx["timeline"], ctx["fps"]
    media_pool = ctx["project"].GetMediaPool()
    previous = media_pool.GetCurrentFolder()
    media_pool.SetCurrentFolder(render_folder(media_pool))
    imported = media_pool.ImportMedia([render["file"]]) or []
    if previous:
        media_pool.SetCurrentFolder(previous)
    if not imported:
        raise RuntimeError(f"Resolve could not import {render['file']}")
    if not timeline.AddTrack("audio", "stereo"):
        raise RuntimeError("Resolve could not add an audio track.")
    track = timeline.GetTrackCount("audio")
    timeline.SetTrackName("audio", track, track_name)
    record = int(round(render["begin"] * fps))
    last = int(math.floor(render["seconds"] * fps)) - 1
    placed = media_pool.AppendToTimeline([{"mediaPoolItem": imported[0], "startFrame": 0, "endFrame": last,
                                           "mediaType": 2, "trackIndex": track, "recordFrame": record}]) or []
    if not placed:
        raise RuntimeError(f"Resolve could not place the render on audio track {track}.")
    song["item"].SetClipEnabled(False)
    labels = [(t - render["begin"], bar, n, index, unsure)
              for t, (_, bar, n, index, unsure) in zip(times, song["labels"])]
    log.append(f"{song['name']}: render={render} track={track} record={record} last={last}")
    added = resolve_side.add_markers(placed[0], labels, (0.0, render["seconds"]), song["per_bar"], ctx["config"], log)
    return track, added


def apply(ctx, choices):
    """Render, place and report. choices: who, sync_bars, ramp_bars, final_bpm (None = own), pitch."""
    fps, out, inc, log = ctx["fps"], ctx["out"], ctx["in"], ctx["log"]
    per_bar = inc["per_bar"]
    sync, ramp = int(choices["sync_bars"]) * per_bar, int(choices["ramp_bars"]) * per_bar
    out_offset, in_offset = offset(out, fps), offset(inc, fps)
    k, j = transition.meeting_point(out["labels"], inc["labels"], out_offset, in_offset, in_start=inc["window"][0])
    out_beats = [label[0] + out_offset for label in out["labels"]]
    in_beats = [label[0] for label in inc["labels"]]
    result = transition.plan(out_beats, in_beats, k, j, sync=sync, ramp=ramp, who=choices["who"],
                             final_bpm=choices.get("final_bpm"))
    report = result["report"]
    log.append(f"choices={choices} meet out_beat={k} in_beat={j} report={report}")
    timeout = ctx["config"]["analysis_timeout_seconds"]
    lines = []
    out_render = None
    if choices["who"] != "incoming":  # render everything first, so Cancel leaves the timeline untouched
        out_render = render_song(out, [label[0] for label in out["labels"]], result["outgoing"], fps,
                                 "out " + choices["who"], choices["pitch"], timeout)
    render = render_song(inc, in_beats, result["incoming"], fps, "in " + choices["who"], choices["pitch"], timeout)
    if ctx["config"].get("delete_empty_tracks", False):
        delete_empty_tracks(ctx["timeline"], log)
    if out_render:
        track, _ = place(ctx, out, out_render, result["outgoing"], "Beat-matched out", log)
        lines.append(f"{out['name']}: eased to {report['shared_bpm']:g} BPM, on new audio track A{track}.")
    track, _ = place(ctx, inc, render, result["incoming"], "Beat-matched in", log)
    lines.append(f"{inc['name']}: plays at {report['shared_bpm']:g} BPM for {choices['sync_bars']} bars "
                 f"({report['sync_seconds']:.1f} s), then eases to {report['final_bpm']:g} BPM over "
                 f"{choices['ramp_bars']} bars ({report['ramp_seconds']:.1f} s); on new audio track A{track}.")
    points = [(report["meet_at"], "Mix: songs meet", f"Both at {report['shared_bpm']:g} BPM from here"),
              (report["sync_end_at"], "Mix: incoming eases", f"Towards {report['final_bpm']:g} BPM"),
              (report["ramp_end_at"], "Mix: incoming at its tempo", f"{report['final_bpm']:g} BPM from here")]
    if report.get("outgoing_ramp_at") is not None:
        points.insert(0, (report["outgoing_ramp_at"], "Mix: outgoing eases", f"Towards {report['shared_bpm']:g} BPM"))
    mark_mix_points(ctx, points)
    meet = report["meet_at"] - ctx["timeline"].GetStartFrame() / fps
    lines.append(f"The songs meet on a bar start at {int(meet // 60)}:{meet % 60:05.2f} into the timeline. "
                 "Fuchsia timeline markers show where they meet, where the incoming song starts easing and where "
                 "it reaches its tempo. The original clips are disabled, not deleted. Fade them in and out as you like.")
    return "\n".join(lines)


def write_log(ctx):
    try:
        resolve_side.LOG.write_text("\n".join(ctx["log"]) + "\n", encoding="utf-8")
    except OSError:
        pass
