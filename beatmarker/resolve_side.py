"""Mark beats on the selected timeline clips. Runs inside Resolve (Workspace > Scripts)."""

import json
import os
from pathlib import Path
import re
import subprocess

from beatmarker import analyze as analyzer, placement

ROOT = Path(__file__).resolve().parent.parent
ANALYZER_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
ANALYZER = ROOT / "beatmarker" / "analyze.py"
CONFIG = ROOT / "config.json"
LOG = ROOT / "last_run.log"
progress = None  # set by the menu items: shows a window while a child process works (dialogs.Progress)
DEFAULTS = {"mode": "beats", "every": 1, "beats_per_bar": "auto", "cycle_bars": "auto",
            "colors": ["Red", "Yellow", "Green", "Cyan", "Blue", "Purple", "Pink", "Cream"], "unsure_color": "Cocoa",
            "remove_doubles": True, "fold_double_time": True, "fill_missed_beats": True,
            "grid": "auto", "replace_previous": True, "marker_origin": "source", "device": "auto",
            "delete_empty_tracks": False, "analysis_timeout_seconds": 900}


def load_config():
    config = dict(DEFAULTS)
    try:
        config.update(json.loads(CONFIG.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return config


def run_child(command, timeout, label):
    """Run a .venv script; with a progress window when the menu item set one up."""
    if not ANALYZER_PYTHON.is_file():
        raise RuntimeError(f"The analyzer environment is missing ({ANALYZER_PYTHON}). Run setup.cmd in {ROOT}.")
    command = [str(ANALYZER_PYTHON)] + [str(part) for part in command]
    if progress is not None:
        return progress.run(command, timeout, label)
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def analyze(path, timeout, device="auto"):
    try:  # cached songs are read here directly: no child process at all
        cached = analyzer.cache_file(path)
        if cached.is_file():
            result = json.loads(cached.read_text(encoding="utf-8"))
            result["cached"] = True
            return result
    except (OSError, ValueError):
        pass
    child = run_child([ANALYZER, path, device], timeout,
                      f"Finding the beats in {Path(path).name}. A new song takes 20-60 seconds "
                      "(first run may also download the ~78 MB model); after that it is cached.")
    for line in reversed(child.stdout.splitlines()):
        if line.startswith("BEATS_RESULT:"):
            result = json.loads(line[len("BEATS_RESULT:"):])
            if not result.get("ok"):
                raise RuntimeError(result.get("error", "analysis failed"))
            return result
    raise RuntimeError("The analyzer gave no result: " + (child.stderr or "")[-500:])


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def frame_rate(value, default=25.0):
    """Parse Resolve timeline/clip frame rate strings such as 24, '23.976', or '29.97 DF'."""
    direct = number(value)
    if direct and direct > 0:
        return direct
    if isinstance(value, str):
        match = re.search(r"\d+(?:\.\d+)?", value)
        if match:
            parsed = float(match.group(0))
            if parsed > 0:
                return parsed
    return default


def candidates(item, pool_item, timeline_fps):
    """Ways Resolve can tell us which part of the file the clip plays, most trusted first."""
    source_fps = frame_rate(pool_item.GetClipProperty("FPS"), timeline_fps)
    left = number(item.GetLeftOffset(True)) or 0.0
    duration = number(item.GetDuration(True)) or 0.0
    start_frame, end_frame = number(item.GetSourceStartFrame()), number(item.GetSourceEndFrame())
    return [
        ("source time", number(item.GetSourceStartTime()), number(item.GetSourceEndTime())),
        ("source frames", start_frame / source_fps if start_frame is not None else None,
         (end_frame + 1) / source_fps if end_frame is not None else None),
        ("left offset", left / timeline_fps, (left + duration) / timeline_fps),
    ]


def remove_previous(item):
    removed = 0
    for frame, info in (item.GetMarkers() or {}).items():
        if str(info.get("customData", "")).startswith(placement.MARKER_TAG):
            removed += bool(item.DeleteMarkerAtFrame(frame))
    return removed


class Skip(Exception):
    """A clip this tool cannot use; the message says why."""


def song_of(item, timeline_fps, config, analyses, log):
    """(path, analysis with cleaned labels, (how, start_sec, end_sec) of the file the clip plays)."""
    name = item.GetName()
    pool_item = item.GetMediaPoolItem()
    path = pool_item.GetClipProperty("File Path") if pool_item else ""
    if not path or not os.path.isfile(path):
        raise Skip(f"{name}: skipped - no media file behind this clip (compound, Fusion or generated clip?).")
    if path not in analyses:
        result = analyze(path, config["analysis_timeout_seconds"], config.get("device", "auto"))
        result["labels"], result["cleanup"] = placement.clean(result["beats"], result["downbeats"], config)
        analyses[path] = result
    result = analyses[path]
    options = candidates(item, pool_item, timeline_fps)
    window = placement.source_window(options, result["duration"])
    log.append(f"{name}: file={path} duration={result['duration']} bpm={result['bpm']} cached={result['cached']} "
               f"cleanup={result['cleanup']}")
    log.append(f"  start={item.GetStart(True)} dur={item.GetDuration(True)} left={item.GetLeftOffset(True)} "
               f"speed={item.GetSpeed()} candidates={options} chosen={window}")
    if not window:
        raise Skip(f"{name}: skipped - could not work out which part of the file this clip plays (see last_run.log).")
    return path, result, window


def add_markers(item, labels, window, per_bar, config, log):
    """Beat markers on one clip; returns how many were added."""
    frames = placement.marker_frames(labels, window, number(item.GetDuration(True)) or 0,
                                     config["marker_origin"] == "source", config["mode"], config["every"])
    removed = remove_previous(item) if config["replace_previous"] else 0
    added = 0
    per_cycle = placement.cycle_bars(per_bar, config["cycle_bars"])
    unsure_color = config.get("unsure_color")
    for frame, bar, beat_number, unsure in frames:
        color = placement.color_for(bar, beat_number, config["colors"], per_bar, per_cycle)
        note = f"beat {beat_number} of {per_bar}"
        if unsure and unsure_color:
            color, note = unsure_color, note + " - unsure: the beat is irregular here"
        added += bool(item.AddMarker(frame, color, f"Bar {bar} . {beat_number}", note, 1,
                                     f"{placement.MARKER_TAG}:{bar}:{beat_number}"))
    log.append(f"  markers: planned={len(frames)} added={added} removed={removed} first={frames[:4]}")
    return added


def mark_item(item, timeline_fps, config, analyses, log):
    name = item.GetName()
    try:
        path, result, window = song_of(item, timeline_fps, config, analyses, log)
    except Skip as skip:
        return str(skip)
    per_bar = result["cleanup"]["beats_per_bar"]
    added = add_markers(item, result["labels"], window[1:], per_bar, config, log)
    bpm = result["cleanup"].get("bpm") or result.get("bpm")
    bpm = f", {bpm:g} BPM" if bpm else ""
    grid = " (steady grid)" if result["cleanup"].get("grid") == "steady" else ""
    return f"{name}: {added} markers{bpm}{grid}, {per_bar} beats per bar."


def mark_selected(resolve):
    config = load_config()
    project = resolve.GetProjectManager().GetCurrentProject()
    timeline = project.GetCurrentTimeline() if project else None
    if not timeline:
        return "Open a timeline first."
    if not hasattr(timeline, "GetSelectedClips"):
        return ("Your version of DaVinci Resolve does not expose Timeline.GetSelectedClips(). "
                "BeatMarker requires DaVinci Resolve Studio 21.0.4 or newer.")
    items = timeline.GetSelectedClips() or []
    if not items:
        return "Select one or more clips in the timeline, then run BeatMarker again."
    timeline_fps = frame_rate(timeline.GetSetting("timelineFrameRate"))
    analyses, lines, log = {}, [], [f"timeline={timeline.GetName()} fps={timeline_fps} config={config}"]
    for item in items:
        try:
            lines.append(mark_item(item, timeline_fps, config, analyses, log))
        except Exception as exc:  # noqa: BLE001 - one bad clip must not stop the others
            lines.append(f"{item.GetName()}: failed - {exc}")
            log.append(f"{item.GetName()}: {type(exc).__name__}: {exc}")
    try:
        LOG.write_text("\n".join(log) + "\n", encoding="utf-8")
    except OSError:
        pass
    return "\n".join(lines)
