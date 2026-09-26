# Beat Markers for DaVinci Resolve (trial)

Select clips on the timeline, run **Workspace > Scripts > Beat Markers - Mark selected clips**, and each
clip gets clip markers on its beats (red = downbeat / bar start, blue = other beats). The script finds
each clip's audio file on its own; there is nothing to browse for.

## How it works
1. `resolve_menu.py` runs inside Resolve and reads the selected clips, their source files and the part of each file they play (trim, speed and reverse included).
2. For each file it calls `beatmarker/analyze.py` in `.venv`. That decodes the audio with ffmpeg and runs [beat_this](https://github.com/CPJKU/beat_this), a neural beat and downbeat tracker, on the CPU. Results are cached in `cache/`.
3. Beat times are converted to frames within each clip and added as clip markers. Markers from the previous run (tagged `beatmarker:` in their custom data) are replaced; your own markers are never touched.

Resolve's scripting API has no beat detection of its own (checked against the 21.1 API reference), so the analysis runs outside Resolve.

## Settings (`config.json`)
| key | values |
|---|---|
| `mode` | `"beats"` (all beats) or `"downbeats"` (bar starts only) |
| `every` | keep every Nth beat, counted from the first downbeat (e.g. `2` = half-time) |
| `beat_color`, `downbeat_color` | Resolve marker colours: Blue, Cyan, Green, Yellow, Red, Pink, Purple, Fuchsia, Rose, Lavender, Sky, Mint, Lemon, Sand, Cocoa, Cream |
| `replace_previous` | remove this tool's earlier markers first |
| `marker_origin` | `"clip"` or `"source"`: see "Open questions" |

## Setup
Run `setup.cmd` once. It needs Python 3 and ffmpeg on PATH. On first use the model (~80 MB) downloads to `%USERPROFILE%\.cache\torch`.

## Tests
`python -m unittest discover -s tests -v`

## Open questions for the first trial
- **Marker origin.** It isn't documented whether `TimelineItem.AddMarker` counts frames from the clip's first *visible* frame or from the start of its source media. The default `"clip"` assumes the first. If markers on a **trimmed** clip are shifted by the trimmed amount, set `"marker_origin": "source"`.
- **Source range.** `last_run.log` records which way of reading the clip's source range was used (`source time`, `source frames` or `left offset`) and the raw values, so a mismatch can be diagnosed.
- Resolve is busy while a new song is analysed (a few seconds per song on CPU); cached songs are instant.
