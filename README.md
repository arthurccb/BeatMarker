# BeatMarker

Automatic beat markers and beat-matched music transitions for **DaVinci Resolve Studio**, powered by [beat_this](https://github.com/CPJKU/beat_this) and [Rubber Band](https://breakfastquay.com/rubberband/) R3.

Built and open-sourced by [Homerius](https://homerius.org).

> **Note:** BeatMarker is an early public release. It has been used in real timelines, but so far has only been tested on two Windows machines — not extensively across a wide range of Resolve versions, hardware, or edge-case timelines. Original clips are never deleted (only disabled), and issues or PRs are very welcome.

## What it does

- **Mark selected clips:** Select one or more clips on your timeline and run **Workspace > Scripts > Utility > BeatMarker - Mark selected clips**. Each clip gets colour-coded clip markers on every beat (`Bar 12 . 3`), with automatic meter detection (4/4, 3/4, 6/8), steady beatgrid fitting for electronic music, tempo-following for live music, and **Cocoa** markers wherever the pulse is uncertain (intros, breakdowns).
- **Beat-match transitions:** Overlap two songs on audio tracks, select both, and run **Workspace > Scripts > Utility > BeatMarker - Beat-match transition**. BeatMarker aligns their bar starts, renders sample-accurate tempo ramps (**Keep key** via Rubber Band R3, or **Vinyl** varispeed), imports the renders onto new audio tracks with beat markers and Fuchsia mix-point markers, and disables (never deletes) your original clips.

## Requirements

- **OS:** Windows 10 / 11 (64-bit). macOS support is planned for a future release.
- **DaVinci Resolve Studio 21.0.4 or newer:**
  - `Timeline.GetSelectedClips()` requires Resolve 21.0.4+.
  - Resolve's `UIManager` dialog toolkit requires **DaVinci Resolve Studio** (disabled in DaVinci Resolve Free since 19.1).
- **Python 3.10+** (checked into `PATH` or installed with the `py` launcher).
- **FFmpeg** on `PATH` (e.g. `winget install Gyan.FFmpeg`), or set `BEATMARKER_FFMPEG` to your `ffmpeg.exe` path.

## Setup

1. Clone or download this repository into a permanent folder (Resolve's menu stubs point to it, and rendered transition audio lives in `renders/`).
2. Double-click **`setup.cmd`** (or run it from a terminal). It will:
   - Create a local `.venv` and install PyTorch (CPU), TorchAudio, NumPy, and `beat_this`.
   - Pre-download the `beat_this` `final0` checkpoint (~78 MB) into `%USERPROFILE%\.cache\torch`.
   - Download the **Rubber Band R3** command-line tool (GPLv2+) into `tools\rubberband\`.
   - Install the two menu items into DaVinci Resolve's `Utility` scripts folder.
3. Restart DaVinci Resolve Studio. The two commands now appear under **Workspace > Scripts > Utility**.

### Uninstall

Run:

```powershell
python install_menu.py --uninstall
```

Then delete the BeatMarker folder (keep `renders/` if any active Resolve projects still link to rendered transition WAVs inside it).

## Marking beats

Select one or more timeline clips and run **Workspace > Scripts > Utility > BeatMarker - Mark selected clips**.

![BeatMarker 8-colour beat markers and summary dialog in DaVinci Resolve Studio](docs/beat-markers.png)

- The colour cycle defaults to **Red, Yellow, Green, Cyan, Blue, Purple, Pink, Cream** (8 beats = two 4/4 bars; in 3/4 and 6/8 it cycles every 6 beats). **Red** always starts a bar.
- Beats where the pulse is uncertain are marked in **Cocoa** so you can quickly verify intros or breakdowns by ear.
- Markers from earlier BeatMarker runs (tagged `beatmarker:` in custom data) are replaced automatically; your own markers are never touched.
- Analysis results are cached in `cache/` per file (path + size + modified time). Analysing a new song takes ~20–60 s on CPU; cached songs are instant.

### Cleanup & steady grid

After neural beat detection, pure-Python cleanup runs before markers are placed (editing `config.json` re-applies cleanup without re-analysing):

1. **Double hits:** Drops duplicate beats reported a few frames apart, keeping the one that fits neighbouring beats better.
2. **Half-beat stretches:** Walks runs of half-beats at the song's normal spacing.
3. **Missed beats & half-speed stretches:** Fills gaps of ~2–4× the local beat spacing without touching gradual slowdowns (ritardandos).
4. **Meter & bar count:** Detects 3/4, 4/4, or 6/8 from downbeat spacing and holds a steady bar phase using Viterbi decoding so stray downbeats do not break the bar count.
5. **Steady grid (`"grid": "auto"`):** Electronic tracks run at a constant tempo, whereas the tracker reports beats on a 20 ms raster. When at least 60% of beats sit on a fitted constant grid within 40 ms (and tight RMS), BeatMarker snaps to that exact grid and marks extrapolated unsupported stretches as unsure. Tracks with live timing or tempo changes keep the cleaned detected beats automatically.

## Beat-matched transitions

Place the incoming song on another audio track overlapping the outgoing song roughly where the mix should start, select both audio clips (both must play forwards at 100% speed), and run **Workspace > Scripts > Utility > BeatMarker - Beat-match transition**.

![BeatMarker beat-match transition dialog](docs/transition-dialog.png)

![Beat-matched transition result in DaVinci Resolve Studio with Fuchsia mix-point markers and disabled original clip](docs/transition-timeline.png)

| Setting | Meaning |
|---|---|
| **Who changes tempo** | **Incoming follows** (matches outgoing tempo, then eases to its own), **Outgoing leads** (eases to incoming tempo before the mix), or **Meet in the middle** |
| **Together for (bars)** | How long both songs play at the shared tempo from the incoming song's first bar |
| **Ease over (bars)** | How long the tempo ramp takes (`0` = instant jump) |
| **Incoming ends at BPM** | Leave empty for the song's own tempo, or enter a target BPM (`20–400`) |
| **Pitch** | **Keep key** (Rubber Band R3 engine) or **Vinyl** (pitch follows tempo, like a turntable) |

- The incoming song's first bar start at or after its clip in-point is snapped to the nearest outgoing bar start.
- Only the portion that changes tempo goes through Rubber Band; unchanged sections are copied sample-accurately with 20 ms crossfades.
- Renders are saved as uncompressed 48 kHz 32-bit float stereo WAVs (~23 MB/min) in `renders/`, imported into a **BeatMarker renders** media pool bin, placed on new audio tracks (`Beat-matched in` / `Beat-matched out`) with beat markers, and your original clips are disabled (never deleted).
- **Fuchsia** timeline markers show where the songs meet, where easing starts, and where the target tempo is reached.
- Rendered clips cache their exact beat positions automatically, so chaining a transition onto a previous render needs no re-analysis.
- Your last dialog choices are remembered in `last_transition.json`.

## Settings (`config.json`)

| Key | Values / default |
|---|---|
| `mode` | `"beats"` (all beats) or `"downbeats"` (bar starts only) |
| `every` | Keep every Nth beat counted from bar 1 (e.g. `2` = half-time) |
| `beats_per_bar` | `"auto"` (3, 4, or 6) or a fixed integer |
| `cycle_bars` | `"auto"` (2 bars in 3/4 & 4/4; 1 bar in 6/8) or a fixed integer |
| `colors` | Colour cycle list. Valid Resolve colours: `Blue`, `Cyan`, `Green`, `Yellow`, `Red`, `Pink`, `Purple`, `Fuchsia`, `Rose`, `Lavender`, `Sky`, `Mint`, `Lemon`, `Sand`, `Cocoa`, `Cream` |
| `unsure_color` | `"Cocoa"` (or `null` to use normal cycle colours) |
| `remove_doubles` | `true` — drop double-detected hits |
| `fold_double_time` | `true` — fold double-time stretches back to normal spacing |
| `fill_missed_beats` | `true` — interpolate 1–3 missed beats / half-speed stretches |
| `grid` | `"auto"`, `"steady"`, or `"follow"` |
| `replace_previous` | `true` — replace previous BeatMarker clip markers before adding new ones |
| `marker_origin` | `"source"` (default: source-media-relative speed-adjusted frames so markers stay locked when trimming) or `"clip"` |
| `device` | `"auto"` (uses CUDA if your `.venv` has CUDA PyTorch installed, otherwise CPU), `"cpu"`, or `"cuda"` |
| `delete_empty_tracks` | `false` (default: never touch unrelated tracks). Set `true` to remove empty audio/video tracks above track 1 after rendering a transition |
| `analysis_timeout_seconds` | `900` — max seconds per analysis/render child process |

## Troubleshooting

- **Logs:** Every run writes diagnostics (source range candidates, BPM, `grid_fit`, marker counts, progress timing) to `last_run.log` in the BeatMarker folder. Also check **Workspace > Console** inside Resolve.
- **Custom tool paths:** Set environment variables `BEATMARKER_FFMPEG` (path to `ffmpeg.exe`), `BEATMARKER_RUBBERBAND` (path to `rubberband-r3.exe`), or `BEATMARKER_DEVICE` (`cpu` / `cuda`).
- **Disk usage:** `renders/` holds uncompressed WAV files referenced by your Resolve timelines. Clean up old renders once their projects are archived or consolidated.
- **Reversed clips:** Transitions require forward-playing clips at 100% speed. Clip marker placement on reversed clips is supported mathematically but less tested than forward/trimmed/retimed clips.

## Development & tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Architecture:
- `resolve_menu.py` / `resolve_transition.py` — thin entry points called by Resolve's Utility menu stubs.
- `beatmarker/placement.py` & `beatmarker/transition.py` — pure-Python logic (no Resolve API or NumPy dependencies).
- `beatmarker/resolve_side.py`, `beatmarker/transition_side.py`, `beatmarker/dialogs.py` — Resolve API & `UIManager` integration.
- `beatmarker/analyze.py` & `beatmarker/stretch.py` — worker scripts invoked inside `.venv` as subprocesses.

## License & third-party notices

BeatMarker is released under the [MIT License](LICENSE).

BeatMarker does **not** bundle third-party binaries in this repository; `setup.cmd` installs or downloads the following external tools and libraries directly on your machine:

- **[beat_this](https://github.com/CPJKU/beat_this)** (Institute of Computational Perception, JKU Linz) — MIT License (code and `final0` model weights). Paper: Francesco Foscarin, Jan Schlüter, and Gerhard Widmer, *"Beat This! Accurate Beat Tracking Without DBN Postprocessing"*, ISMIR 2024.
- **[Rubber Band Library / R3 CLI](https://breakfastquay.com/rubberband/)** (Particular Programs Ltd / Breakfast Quay) — GNU GPL v2 or later (with `libsndfile`, LGPL v2.1). Invoked solely as an external CLI executable (`rubberband-r3.exe`) for "Keep key" transitions; "Vinyl" mode and beat marking do not use Rubber Band.
- **[FFmpeg](https://ffmpeg.org/)** — LGPL v2.1+ / GPL v2+ depending on build. Invoked as an external CLI executable for audio decoding.
- **[PyTorch](https://pytorch.org/) / TorchAudio / NumPy** — BSD / Apache-2.0 / MIT permissive licenses (`soxr` transitive dependency: LGPL v2.1+).
