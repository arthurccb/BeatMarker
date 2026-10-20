# Beat Markers for DaVinci Resolve (trial)

Select clips on the timeline, run **Workspace > Scripts > Utility > Beat Markers - Mark selected clips**, and each
clip gets clip markers on its beats in a repeating colour cycle: Red, Yellow, Green, Cyan, Blue,
Purple, Pink, Cream. In 4/4 the cycle is two bars, so each colour recurs every 8 beats; in 3/4 and
6/8 it is 6 beats. Red always starts a bar. Beats the tracker was unsure about (intros or
breakdowns without a clear pulse) are **Cocoa** instead, so you can see where to double-check. Marker names read "Bar 12 . 3". The script finds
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
| `beats_per_bar` | `"auto"` (3, 4 or 6, from where the tracker hears bar starts), or a number to force it |
| `cycle_bars` | `"auto"` (two bars of 3 or 4 beats, one bar of 6), or a number of bars |
| `colors` | the colour cycle; its length sets the cycle (8 = two bars of 4). Resolve colours: Blue, Cyan, Green, Yellow, Red, Pink, Purple, Fuchsia, Rose, Lavender, Sky, Mint, Lemon, Sand, Cocoa, Cream |
| `unsure_color` | colour for unreliable beats (default Cocoa); `null` to use the normal cycle colour |
| `remove_doubles` | drop a beat reported twice a few frames apart |
| `fold_double_time` | where the tracker counts half-beats for a while, keep only the beats on the song's normal spacing. Turn off for songs that really double their tempo |
| `fill_missed_beats` | add beats where the tracker skipped one to three, or counted every other beat for a stretch |
| `grid` | `"auto"`, `"steady"` or `"follow"`: see "Steady grid" below |
| `replace_previous` | remove this tool's earlier markers first |
| `marker_origin` | `"source"` (default: marker frames count from the start of the media file, in the clip's own speed-adjusted frames, which is how Resolve keeps clip markers on the same audio when you trim) or `"clip"` (from the clip's first visible frame; only for testing) |

## Cleanup
The tracker finds each beat on its own, so real tempo changes are followed automatically, but it
also makes small mistakes. After analysis (cleanup settings apply without re-analysing):
1. **Double hits**: a beat reported twice (two markers a few frames apart) loses the one that fits the neighbouring beats worse.
2. **Half-beat stretches**: a run of at least 8 gaps at half the usual spacing is walked at the normal spacing, keeping only the beats on that grid.
3. **Missed beats and half-speed stretches**: a gap of almost exactly 2-4 times the usual spacing nearby gets the missing beats evenly spaced. This also fills passages where the tracker counted every other beat (sparse piano, vocals only). Gradual slowdowns such as a ritardando stay below 2x and are left as played.
4. **Beats per bar**: 3 or 6 is chosen when the tracker's bar starts are more often a multiple of 3 beats apart than of 4.
5. **Bar count**: detected downbeats are treated as evidence. The count holds one position in the bar and only moves when downbeats disagree several bars in a row, so a stretch where the tracker marks every other beat still gives 4-beat bars.

6. **Unsure beats**: a beat next to a gap that is more than 25% off the steady spacing nearby *and* unlike the gaps on either side is marked in `unsure_color`. A live player's timing and a gradual ritardando pass this check; a pulse-less intro does not.

## Steady grid
The tracker reports beats on a 20 ms raster and loses the pulse in breakdowns, polyrhythms or sparse
intros. Most electronic music runs at one exact tempo, so with `grid` `"auto"` the script fits one
constant tempo through all detected beats, the way DJ software builds a beatgrid. If at least 60% of
the beats sit on it within 40 ms, the markers follow that grid: exact to the millisecond, and
unbroken through passages the tracker lost. Grid beats the tracker didn't hear for two or more beats
in a row are marked unsure. Songs that drift or change tempo (live playing, ritardandos) keep the
cleaned, detected beats as before. `"steady"` forces the grid and `"follow"` turns it off.

`last_run.log` lists what the cleanup changed per song, including `grid_fit` (fitted BPM, share of beats on it, spread).

## Beat-matched transitions
Put the incoming song on another audio track so it overlaps the outgoing one roughly where the mix
should happen, select both, and run **Workspace > Scripts > Utility > Beat Markers - Beat-match
transition**. Both clips must play forwards at 100% speed. A window asks:

| setting | meaning |
|---|---|
| Who changes tempo | **Incoming follows** (it plays at the outgoing tempo, then eases to its own), **Outgoing leads** (it eases to the incoming tempo before the incoming song starts) or **Meet in the middle** |
| Together for (bars) | how long both play at the same tempo, from the incoming song's first bar |
| Ease over (bars) | how long the incoming song takes to reach its final tempo (0 = jump) |
| Incoming ends at BPM | empty = the song's own tempo |
| Pitch | **Keep key** ([Rubber Band](https://breakfastquay.com/rubberband/) R3 engine) or **Vinyl** (pitch follows tempo) |

The incoming song's first bar start at or after its in point is snapped to the nearest outgoing bar
start. Empty audio and video tracks are deleted first (track 1 always stays), so repeated tries do
not pile up tracks. The song(s) that change are rendered to `renders/` with every beat on the exact
sample (on a click track all beats land within 1 ms); only the part that changes tempo goes through
the stretcher, the rest is copied. The renders are imported into a **Beat Markers renders** bin, put
on new audio tracks ("Beat-matched in" / "out") with beat markers, and the original clips are
disabled, not deleted. Fuchsia timeline markers show where the songs meet, where the incoming song
starts easing and where it reaches its tempo (and, when the outgoing song moves, where it starts
easing); running again over the same clips replaces them. Fades are up to you. The last choices are
remembered. A render's beats are stored with it, so using a render in a new transition needs no
analysis.

While a new song is analysed or a render is made, a small window shows what is happening and for how
long, with a Cancel button. Analysing a new song takes 20-60 s on the CPU; cached songs are instant.

How it works: `beatmarker/transition.py` maps every beat of both songs to its new timeline time;
`beatmarker/stretch.py` (in `.venv`) renders through that map; `beatmarker/transition_side.py`
reads the clips and places the renders.

## Setup
Run `setup.cmd` once. It needs Python 3 and ffmpeg on PATH, and downloads the Rubber Band command-line tool (GPL) into `tools/`. On first use the model (~80 MB) downloads to `%USERPROFILE%\.cache\torch`.

## Tests
`python -m unittest discover -s tests -v`

## Open questions for the first trial
- **Marker origin.** Settled by a trial: on a trimmed clip, markers counted from the first visible frame came out shifted, so `TimelineItem.AddMarker` counts from the start of the source media. A 110% clip showed that it counts in the clip's own frames (source frames divided by the speed), not raw source frames. Still to check: reversed clips.
- **Source range.** `last_run.log` records which way of reading the clip's source range was used (`source time`, `source frames` or `left offset`) and the raw values, so a mismatch can be diagnosed.
- Resolve is busy while a new song is analysed (a few seconds per song on CPU); cached songs are instant.
