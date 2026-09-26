# Beat Markers for DaVinci Resolve (trial)

Select clips on the timeline, run **Workspace > Scripts > Beat Markers - Mark selected clips**, and each
clip gets clip markers on its beats, coloured in a repeating 8-beat cycle (two bars of 4/4) so
the same colour recurs every 8 beats: Red, Yellow, Green, Cyan, Blue, Purple, Pink, Cream. Red is
always the first beat of a bar. Marker names read "Bar 12 . 3". The script finds
each clip's audio file on its own; there is nothing to browse for.

## How it works
1. `resolve_menu.py` runs inside Resolve and reads the selected clips, their source files and the part of each file they play (trim, speed and reverse included).
2. For each file it calls `beatmarker/analyze.py` in `.venv`. That decodes the audio with ffmpeg and runs [beat_this](https://github.com/CPJKU/beat_this), a neural beat and downbeat tracker, on the CPU. Results are cached in `cache/`.
3. The detected beats are cleaned up (see below), then converted to frames within each clip and added as clip markers. Markers from the previous run (tagged `beatmarker:` in their custom data) are replaced; your own markers are never touched.

Resolve's scripting API has no beat detection of its own (checked against the 21.1 API reference), so the analysis runs outside Resolve.

## Settings (`config.json`)
| key | values |
|---|---|
| `mode` | `"beats"` (all beats) or `"downbeats"` (bar starts only) |
| `every` | keep every Nth beat, counted from the first downbeat (e.g. `2` = half-time) |
| `beats_per_bar` | 4 for 4/4, 3 for waltzes |
| `colors` | the colour cycle; its length sets the cycle (8 = two bars of 4). Resolve colours: Blue, Cyan, Green, Yellow, Red, Pink, Purple, Fuchsia, Rose, Lavender, Sky, Mint, Lemon, Sand, Cocoa, Cream |
| `remove_doubles` | drop a beat reported twice a few frames apart |
| `fold_double_time` | where the tracker counts half-beats for a while, keep only the beats on the song's normal spacing. Turn off for songs that really double their tempo |
| `fill_missed_beats` | add a beat where the tracker skipped one to three |
| `replace_previous` | remove this tool's earlier markers first |
| `marker_origin` | `"clip"` or `"source"`: see "Open questions" |

## Cleanup
The tracker finds each beat on its own, so real tempo changes are followed automatically, but it
also makes small mistakes. After analysis (cleanup settings apply without re-analysing):
1. **Double hits**: a beat reported twice (two markers a few frames apart) loses the one that fits the neighbouring beats worse.
2. **Half-beat stretches**: a run of at least 8 gaps at half the usual spacing is walked at the normal spacing, keeping only the beats on that grid.
3. **Missed beats**: a gap of almost exactly 2-4 beats gets the missing beats evenly spaced.
4. **Bar count**: detected downbeats are treated as evidence. The count holds one position in the bar and only moves when downbeats disagree several bars in a row, so a stretch where the tracker marks every other beat still gives 4-beat bars.

`last_run.log` lists what the cleanup changed per song.

## Setup
Run `setup.cmd` once. It needs Python 3 and ffmpeg on PATH. On first use the model (~80 MB) downloads to `%USERPROFILE%\.cache\torch`.

## Tests
`python -m unittest discover -s tests -v`

## Open questions for the first trial
- **Marker origin.** It isn't documented whether `TimelineItem.AddMarker` counts frames from the clip's first *visible* frame or from the start of its source media. The default `"clip"` assumes the first. If markers on a **trimmed** clip are shifted by the trimmed amount, set `"marker_origin": "source"`.
- **Source range.** `last_run.log` records which way of reading the clip's source range was used (`source time`, `source frames` or `left offset`) and the raw values, so a mismatch can be diagnosed.
- Resolve is busy while a new song is analysed (a few seconds per song on CPU); cached songs are instant.
