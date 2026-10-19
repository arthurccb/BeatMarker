"""Pure logic: clean up detected beats, build a steady bar grid and turn it into clip-marker frames.
No Resolve calls, no numpy (this runs inside Resolve's own Python)."""

from bisect import bisect_left

MARKER_TAG = "beatmarker"
GRID_MIN_SHARE = 0.6   # grid "auto": steady when this share of beats sits on one constant tempo
GRID_MAX_RMS = 0.018   # ...and they sit on it this tightly (seconds; the tracker's 20 ms raster alone gives ~10 ms)


def median(values):
    ordered = sorted(values)
    if not ordered:
        return 0.0
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def local_gap(beats, index, window=8, skip=None):
    """Typical beat spacing around gap `index` (gap i runs from beats[i] to beats[i + 1])."""
    low, high = max(0, index - window), min(len(beats) - 1, index + window + 1)
    return median([beats[i + 1] - beats[i] for i in range(low, high) if i != skip])


def source_window(candidates, file_duration, tolerance=0.05):
    """Pick the first (name, start_sec, end_sec) candidate that lies inside the file.

    Resolve reports a clip's used source range in several ways whose units are not documented well;
    the first one that fits the file's length wins, and its name is reported so a trial can show it."""
    for name, start, end in candidates:
        if start is None or end is None or start == end:
            continue
        low, high = min(start, end), max(start, end)
        if low >= -tolerance and high <= file_duration + tolerance:
            return name, float(start), float(end)
    return None


def remove_doubles(beats, ratio=0.4, window=8):
    """Drop the extra hit when the tracker reports one beat twice (a gap far below the local spacing).
    Of the pair, the one that fits the neighbouring beats worse goes."""
    beats = list(beats)
    removed = 0
    i = 0
    while i < len(beats) - 1:
        spacing = local_gap(beats, i, window, skip=i)
        if spacing and beats[i + 1] - beats[i] < ratio * spacing:
            before = beats[i - 1] if i > 0 else None
            after = beats[i + 2] if i + 2 < len(beats) else None

            def misfit(t):
                return ((abs(t - before - spacing) if before is not None else 0)
                        + (abs(after - t - spacing) if after is not None else 0))
            del beats[i if misfit(beats[i]) > misfit(beats[i + 1]) else i + 1]
            removed += 1
            i = max(i - 1, 0)
            continue
        i += 1
    return beats, removed


def fold_double_time(beats, min_run=8, merge_gap=2):
    """Where the tracker counts half-beats for a while (gaps about half the usual spacing), walk the
    stretch at the normal spacing and keep only the beats on that grid. Short interruptions inside
    the stretch (a skipped half-beat) are bridged; beats missing on the grid are added later by
    fill_missed."""
    if len(beats) < 3:
        return list(beats), 0
    gaps = [b - a for a, b in zip(beats, beats[1:])]
    main = median(gaps)
    half = [0.35 * main <= g <= 0.65 * main for g in gaps]
    runs, i = [], 0
    while i < len(half):
        if half[i]:
            end = i
            while end < len(half) and half[end]:
                end += 1
            if runs and i - runs[-1][1] <= merge_gap:
                runs[-1] = (runs[-1][0], end, runs[-1][2] + end - i)
            else:
                runs.append((i, end, end - i))
            i = end
        else:
            i += 1
    drop = set()
    for first, end, count in runs:  # gaps first..end-1 are (mostly) half-beats; beats first..end inside
        if count < min_run:
            continue
        nearby = [g for k, g in enumerate(gaps[max(0, first - 24):end + 24], max(0, first - 24))
                  if not half[k] and 0.8 * main <= g <= 1.25 * main]
        spacing = median(nearby) or main
        inside = list(range(first + 1, end + 1))
        kept, last = set(), beats[first]
        while True:
            expected = last + spacing
            if expected > beats[end] + 0.3 * spacing:
                break
            nearest = min(inside, key=lambda k: abs(beats[k] - expected))
            if abs(beats[nearest] - expected) <= 0.3 * spacing:
                kept.add(nearest)
                last = beats[nearest]
            else:
                last = expected
        drop.update(k for k in inside if k not in kept)
    return [t for k, t in enumerate(beats) if k not in drop], len(drop)


def fill_missed(beats, window=16, max_missing=3, tolerance=0.2):
    """Insert beats where the tracker skipped some: single gaps of almost exactly 2-4 beats, and whole
    stretches where it switched to counting every other beat (common in quiet or sparse passages).

    The reference spacing is the typical gap nearby, ignoring gaps far from the song's usual spacing,
    so a stretch of doubled gaps is measured against the beat around it, not against itself. Gradual
    tempo changes (a ritardando) stay below 2x and are left alone."""
    if len(beats) < 3:
        return list(beats), 0
    gaps = [b - a for a, b in zip(beats, beats[1:])]
    main = median(gaps)
    filled = list(beats)
    added = 0
    for i, gap in enumerate(gaps):
        nearby = [g for g in gaps[max(0, i - window):i + window + 1] if 0.6 * main <= g <= 1.6 * main]
        spacing = median(nearby) or main
        ratio = gap / spacing
        steps = round(ratio)
        if 2 <= steps <= max_missing + 1 and abs(ratio - steps) <= tolerance:
            step = gap / steps
            filled.extend(round(beats[i] + step * k, 4) for k in range(1, steps))
            added += steps - 1
    return sorted(filled), added


def detect_meter(beats, downbeats):
    """Beats per bar from how far apart the tracker put its downbeats: 3, 4 or 6.

    A count of 2 is read as 4 (the tracker often halves bars in sparse passages); 3 wins only when
    downbeat gaps are more often multiples of 3 than of 4, and becomes 6 when most are multiples of 6."""
    if len(beats) < 8 or len(downbeats) < 4:
        return 4
    index = [bisect_left(beats, t - 0.05) for t in downbeats]
    steps = [b - a for a, b in zip(index, index[1:]) if b > a]
    if not steps:
        return 4

    def share(m):
        return sum(1 for s in steps if s % m == 0) / len(steps)
    if share(3) <= share(4):
        return 4
    return 6 if share(6) >= 0.6 else 3


def bar_starts(beats, downbeats, beats_per_bar=4, switch_cost=4.0):
    """Which beats start a bar, on a steady grid of `beats_per_bar`.

    Detected downbeats are evidence, not orders: the count keeps one position in the bar and only
    shifts it when enough downbeats disagree in a row (a Viterbi path whose every shift costs
    `switch_cost`). So a stretch where the tracker marked every other beat, or a few stray
    downbeats, cannot turn the bars into 2-beat bars."""
    n = len(beats)
    if not n:
        return []
    spacing = median([b - a for a, b in zip(beats, beats[1:])]) or 0.5
    votes = [False] * n
    for t in downbeats:
        j = bisect_left(beats, t)
        nearest = min((k for k in (j - 1, j) if 0 <= k < n), key=lambda k: abs(beats[k] - t))
        if abs(beats[nearest] - t) <= 0.35 * spacing:
            votes[nearest] = True

    def score(i, phase):
        on_grid = i % beats_per_bar == phase
        if votes[i]:
            return 1.0 if on_grid else -0.5
        return -0.5 if on_grid else 0.0
    phases = range(beats_per_bar)
    best = [score(0, p) for p in phases]
    back = []
    for i in range(1, n):
        stay_or_switch = [max(phases, key=lambda q: best[q] - (0 if q == p else switch_cost)) for p in phases]
        back.append(stay_or_switch)
        best = [best[q] - (0 if q == p else switch_cost) + score(i, p) for p, q in zip(phases, stay_or_switch)]
    phase = max(phases, key=lambda p: best[p])
    path = [phase]
    for step in reversed(back):
        phase = step[phase]
        path.append(phase)
    path.reverse()
    return [i % beats_per_bar == path[i] for i in range(n)]


def label_beats(beats, starts, beats_per_bar=4):
    """[(time, bar, beat_in_bar, index)]. Bar 1 starts at the first bar start; index counts beats
    from there. Pickup beats before it belong to bar 0 and are numbered backwards from it."""
    first = starts.index(True) if True in starts else 0
    labels = []
    bar, number = 0, 0
    for i, t in enumerate(beats):
        if i < first:
            labels.append((t, 0, (i - first) % beats_per_bar + 1, i - first))
            continue
        if starts[i] or i == first:
            bar, number = bar + 1, 1
        else:
            number += 1
        labels.append((t, bar, number, i - first))
    return labels


def unsure_beats(beats, window=8, tolerance=0.25):
    """Indexes of beats the tracker was not sure about: next to a gap more than `tolerance` off the
    steady spacing nearby and unlike the gaps on either side. A live player's +-10% and a gradual
    ritardando pass; an intro
    or breakdown without a clear pulse does not. A single sure beat between unsure ones counts as
    unsure too, so such passages read as one stretch."""
    n = len(beats)
    if n < 3:
        return set()
    gaps = [b - a for a, b in zip(beats, beats[1:])]
    main = median(gaps)
    off = []
    for i, gap in enumerate(gaps):
        nearby = [g for g in gaps[max(0, i - window):i + window + 1] if 0.6 * main <= g <= 1.6 * main]
        spacing = median(nearby) or main
        neighbours = [gaps[k] for k in (i - 1, i + 1) if 0 <= k < len(gaps)]
        flow = sum(neighbours) / len(neighbours)  # a ritardando changes gradually: close to its neighbours
        off.append(abs(gap - spacing) > tolerance * spacing and abs(gap - flow) > 0.5 * tolerance * flow)
    unsure = {i for i in range(n) if (i > 0 and off[i - 1]) or (i < n - 1 and off[i])}
    unsure |= {i for i in range(1, n - 1) if i - 1 in unsure and i + 1 in unsure}
    return unsure


def fit_grid(beats, tolerance=0.04):
    """The constant tempo grid most beats sit on, as {"period", "phase", "share", "rms"}: share is the
    fraction of beats within `tolerance` seconds of the grid, rms their spread (seconds).

    The tracker reports beats on a 20 ms raster and drifts where the music has no clear pulse; most
    electronic music runs at one exact tempo, so a grid fitted through all beats is far more precise
    than any single beat. The period is searched within 4% of the median spacing, then refined by a
    least-squares fit through the beats on the grid."""
    import math
    if len(beats) < 16:
        return None
    rough = median([b - a for a, b in zip(beats, beats[1:])])
    if rough <= 0:
        return None
    best = None
    for k in range(-80, 81):
        period = rough * (1 + k * 0.0005)
        x = sum(math.cos(2 * math.pi * t / period) for t in beats)
        y = sum(math.sin(2 * math.pi * t / period) for t in beats)
        strength = math.hypot(x, y)
        if best is None or strength > best[0]:
            best = (strength, period, math.atan2(y, x) / (2 * math.pi) * period)
    _, period, phase = best
    on = []
    for _ in range(4):
        on = []
        for t in beats:
            n = round((t - phase) / period)
            if abs(t - phase - n * period) <= tolerance:
                on.append((n, t))
        if len(on) < 8:
            return None
        mean_n = sum(n for n, _ in on) / len(on)
        mean_t = sum(t for _, t in on) / len(on)
        spread = sum((n - mean_n) ** 2 for n, _ in on)
        if not spread:
            return None
        period = sum((n - mean_n) * (t - mean_t) for n, t in on) / spread
        phase = mean_t - period * mean_n
    rms = math.sqrt(sum((t - phase - n * period) ** 2 for n, t in on) / len(on))
    return {"period": period, "phase": phase, "share": len(on) / len(beats), "rms": rms}


def steady_beats(grid, start, end):
    """Grid beat times from `start` to `end` (seconds)."""
    import math
    period, phase = grid["period"], grid["phase"]
    first, last = math.ceil((start - phase) / period), math.floor((end - phase) / period)
    return [round(phase + n * period, 5) for n in range(first, last + 1)]


def unsupported_beats(grid_beats, detected, tolerance=0.04):
    """Indexes of grid beats the tracker did not hear for at least two beats in a row: a stretch where
    the steady grid is extrapolated rather than confirmed, worth checking by ear."""
    detected = sorted(detected)
    alone = []
    for t in grid_beats:
        j = bisect_left(detected, t)
        alone.append(not any(abs(detected[k] - t) <= tolerance for k in (j - 1, j) if 0 <= k < len(detected)))
    n = len(grid_beats)
    return {i for i in range(n) if alone[i] and ((i > 0 and alone[i - 1]) or (i < n - 1 and alone[i + 1]))}


def clean(beats, downbeats, config):
    """Cleaned beats as [(time, bar, beat_in_bar, index, unsure)] plus a short report of what the
    cleanup changed."""
    report = {"detected": len(beats)}
    beats = sorted(beats)
    if config.get("remove_doubles", True):
        beats, report["doubles_removed"] = remove_doubles(beats)
    if config.get("fold_double_time", True):
        beats, report["half_beats_folded"] = fold_double_time(beats)
    if config.get("fill_missed_beats", True):
        beats, report["missed_filled"] = fill_missed(beats)
    grid_mode = config.get("grid", "auto")
    grid = fit_grid(beats) if grid_mode in ("auto", "steady") else None
    steady = bool(grid) and (grid_mode == "steady" or (grid["share"] >= GRID_MIN_SHARE and grid["rms"] <= GRID_MAX_RMS))
    if grid:
        report["grid_fit"] = {"bpm": round(60 / grid["period"], 3), "share": round(grid["share"], 2),
                              "rms_ms": round(grid["rms"] * 1000, 1)}
    if steady:
        detected = beats
        beats = steady_beats(grid, detected[0] - grid["period"] / 2, detected[-1] + grid["period"] / 2)
        unsure = unsupported_beats(beats, detected)
        report["grid"] = "steady"
        report["bpm"] = round(60 / grid["period"], 3)
    else:
        unsure = unsure_beats(beats)
        report["grid"] = "follow"
        spacing = median([b - a for a, b in zip(beats, beats[1:])])
        report["bpm"] = round(60 / spacing, 2) if spacing else None
    per_bar = config.get("beats_per_bar", "auto")
    per_bar = detect_meter(beats, downbeats) if per_bar == "auto" else int(per_bar)
    labels = [label + (i in unsure,) for i, label in
              enumerate(label_beats(beats, bar_starts(beats, downbeats, per_bar), per_bar))]
    report["beats"] = len(labels)
    report["unsure"] = len(unsure)
    report["beats_per_bar"] = per_bar
    return labels, report


def cycle_bars(beats_per_bar, setting="auto"):
    """How many bars one colour cycle spans: two short bars (8 beats in 4/4, 6 in 3/4) or one long
    bar (6 beats in 6/8), so the cycle is always 6-8 beats and colour 1 always starts a bar."""
    if setting != "auto":
        return max(1, int(setting))
    return 1 if beats_per_bar >= 5 else 2


def color_for(bar, number, colors, beats_per_bar=4, bars_per_cycle=2):
    """Colour of a beat in a cycle of bars_per_cycle bars: colour 1 is beat 1 of the cycle's first
    bar and every colour recurs exactly one cycle later. Pickup beats (bar 0) end the cycle."""
    if not colors:
        return "Blue"
    return colors[(((bar - 1) % bars_per_cycle) * beats_per_bar + number - 1) % len(colors)]


def marker_frames(labels, window, duration_frames, source_fps=None, mode="beats", every=1):
    """Markers for one clip as [(frame, bar, beat_in_bar, unsure)].

    window: (start_sec, end_sec) of the file used by the clip (end < start for reversed clips).
    source_fps: when given, frames count source-media frames from the file's first frame, which is
    how Resolve stores clip markers (they stay on the same audio when the clip is trimmed or
    retimed). Without it, frames count from the clip's first visible frame over duration_frames,
    the clip's length on the timeline.
    mode: "beats" (all beats) or "downbeats" (bar starts only).
    every: keep every Nth beat, counted from the first bar start of the song."""
    start, end = window
    span = end - start
    if span == 0 or duration_frames <= 0:
        return []
    low, high = min(start, end), max(start, end)
    every = max(1, int(every))
    placed = {}
    for time, bar, number, index, unsure in labels:
        if mode == "downbeats" and number != 1:
            continue
        if mode != "downbeats" and index % every:
            continue
        if source_fps:
            if not low <= time < high:
                continue
            frame = int(round(time * source_fps))
        else:
            position = (time - start) / span * duration_frames
            frame = int(round(position))
            if position < -0.5 or frame >= duration_frames:
                continue
            frame = max(frame, 0)
        if frame not in placed or number == 1:
            placed[frame] = (frame, bar, number, unsure)
    return [placed[f] for f in sorted(placed)]
