"""Pure logic: turn beat times in a media file into clip-marker frames. No Resolve calls, no numpy
(this runs inside Resolve's own Python)."""

MARKER_TAG = "beatmarker"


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


def beat_labels(beats, downbeats, tolerance=0.03):
    """For each beat: (time, number within its bar, is downbeat). Beats before the first downbeat
    are numbered backwards from it so the count stays musical."""
    down_index = [i for i, t in enumerate(beats) if any(abs(t - d) <= tolerance for d in downbeats)]
    labels = []
    last_down = None
    first_down = down_index[0] if down_index else 0
    down_set = set(down_index)
    for i, t in enumerate(beats):
        if i in down_set:
            last_down = i
        if last_down is None:
            bar_length = (down_index[1] - down_index[0]) if len(down_index) > 1 else 4
            number = (i - first_down) % bar_length + 1
        else:
            number = i - last_down + 1
        labels.append((t, number, i in down_set, i - first_down))
    return labels


def marker_frames(beats, downbeats, window, duration_frames, origin_offset=0, mode="beats", every=1):
    """Markers for one clip as [(frame, number_in_bar, is_downbeat)].

    window: (start_sec, end_sec) of the file used by the clip (end < start for reversed clips).
    duration_frames: clip length on the timeline. origin_offset: frames added to each clip-relative
    position (0 when marker frames count from the clip's first visible frame).
    mode: "beats" (all beats, downbeats flagged), "downbeats" (bar starts only).
    every: keep every Nth beat, counted from the first downbeat of the song."""
    start, end = window
    span = end - start
    if span == 0 or duration_frames <= 0:
        return []
    every = max(1, int(every))
    placed = {}
    for time, number, is_down, index in beat_labels(beats, downbeats):
        if mode == "downbeats" and not is_down:
            continue
        if mode != "downbeats" and index % every:
            continue
        position = (time - start) / span * duration_frames
        frame = int(round(position))
        if position < -0.5 or frame >= duration_frames:
            continue
        frame = max(frame, 0) + origin_offset
        if frame not in placed or is_down:
            placed[frame] = (frame, number, is_down)
    return [placed[f] for f in sorted(placed)]
