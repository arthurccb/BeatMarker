"""Pure logic: the time map for a beat-matched transition between two songs.
No Resolve calls, no numpy (this runs inside Resolve's own Python).

Times: the outgoing song's beats are given where they play on the timeline (seconds); the incoming
song's beats are given in its own file (seconds). The result says, for every beat of each song,
where it should play on the timeline after the transition is applied. A renderer stretches the
audio between consecutive beats to match, so beats land on the sample.

Who moves:
- "incoming": the incoming song plays at the outgoing tempo for `sync` beats, then eases to its own
  tempo (or a chosen BPM) over `ramp` beats. The outgoing song is untouched.
- "outgoing": the outgoing song eases to the incoming tempo over the `ramp` beats before the incoming
  song's first beat and stays there; the incoming song plays at its own tempo.
- "middle": the outgoing song eases to the tempo halfway between the two before the incoming song's
  first beat;
  the incoming song plays at that tempo for `sync` beats, then eases to its own.
"""

from bisect import bisect_left
import math

WHO = ("incoming", "outgoing", "middle")


def median(values):
    ordered = sorted(values)
    if not ordered:
        return 0.0
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def local_period(times, index, window=8):
    """Typical beat spacing around beat `index`."""
    low, high = max(0, index - window), min(len(times) - 1, index + window)
    return median([times[i + 1] - times[i] for i in range(low, high)])


def ease(x):
    """Smooth start and end (smoothstep): the tempo change has no sudden jolt at either end."""
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def ramp_ratio(step, steps, start, end):
    """Stretch ratio for gap `step` (0-based) of a `steps`-gap ramp from `start` to `end`."""
    if steps <= 0:
        return end
    return start + (end - start) * ease((step + 0.5) / steps)


def walk(beats, first, first_time, ratio):
    """Output times for beats[first:], starting with beats[first] at first_time, where the gap after
    beat i is stretched by ratio(i) (output seconds per source second)."""
    times = [first_time]
    for i in range(first, len(beats) - 1):
        times.append(times[-1] + (beats[i + 1] - beats[i]) * ratio(i))
    return times


def walk_back(beats, last, last_time, ratio):
    """Output times for beats[:last + 1], ending with beats[last] at last_time; ratio(i) stretches
    the gap after beat i."""
    times = [last_time]
    for i in range(last - 1, -1, -1):
        times.append(times[-1] - (beats[i + 1] - beats[i]) * ratio(i))
    return times[::-1]


def follow(leader, beats, lead_index, index, sync, ramp, final_ratio=1.0):
    """Output times for `beats` (one song, in its file) so that beats[index + m] plays exactly on
    leader[lead_index + m] for every m before `sync`, including the beats before `index`. After that
    the stretch eases from the tempo it had in sync to `final_ratio` over `ramp` beats and stays
    there. Beyond the leader's beats the last known ratio continues."""
    n = len(beats)
    out = [None] * n
    for j in range(0, min(n, index + sync)):
        k = lead_index + j - index
        if 0 <= k < len(leader):
            out[j] = leader[k]
    synced = [j for j in range(n) if out[j] is not None]
    if not synced:
        raise ValueError("the songs do not overlap at the meeting point")
    first, last = synced[0], synced[-1]

    def ratio_between(a, b):
        return (out[b] - out[a]) / (beats[b] - beats[a]) if b > a else 1.0
    head = ratio_between(first, min(first + 4, last))
    sync_ratio = ratio_between(max(first, last - 4), last)
    before = walk_back(beats, first, out[first], lambda i: head)
    out[:first + 1] = before

    sync_end = index + sync - 1  # the ramp starts here, even if the leader ended earlier

    def after(i):
        step = i - sync_end
        if step < 0:
            return sync_ratio
        return ramp_ratio(step, ramp, sync_ratio, final_ratio) if step < ramp else final_ratio
    out[last:] = walk(beats, last, out[last], after)
    return out, sync_ratio


def plan(out_beats, in_beats, out_index, in_index, sync=64, ramp=32, who="incoming", final_bpm=None):
    """Timeline times for both songs' beats after the transition.

    out_beats: outgoing beats on the timeline (s). in_beats: incoming beats in its file (s).
    out_index / in_index: the beats that meet (normally both a bar 1).
    sync / ramp: lengths in beats. final_bpm: tempo the incoming song ends at (default: its own).
    Returns {"outgoing": [...], "incoming": [...], "report": {...}}; "outgoing" equals out_beats
    when who is "incoming"."""
    if who not in WHO:
        raise ValueError(f"who must be one of {WHO}")
    if not 0 <= out_index < len(out_beats) or not 0 <= in_index < len(in_beats):
        raise ValueError("meeting beat outside the song")
    if final_bpm is not None and (not math.isfinite(final_bpm) or final_bpm <= 0):
        raise ValueError("final_bpm must be a positive number")
    out_period = local_period(out_beats, out_index)
    in_period = local_period(in_beats, in_index)
    if out_period <= 0 or in_period <= 0:
        raise ValueError("not enough beats detected to calculate tempo")
    if who == "incoming":
        shared = out_period
    elif who == "outgoing":
        shared = in_period
    else:
        shared = 2 / (1 / out_period + 1 / in_period)  # halfway in BPM
    out_ratio = shared / out_period
    outgoing = list(out_beats)
    if who != "incoming":
        settled = max(0, out_index - in_index)  # at the shared tempo before the incoming song's first beat
        start = max(0, settled - ramp)
        steps = settled - start

        def out_stretch(i):
            step = i - start
            return ramp_ratio(step, steps, 1.0, out_ratio) if step < steps else out_ratio
        outgoing[start:] = walk(out_beats, start, out_beats[start], out_stretch)
    final_ratio = 1.0 if not final_bpm else (60.0 / final_bpm) / in_period
    incoming, sync_ratio = follow(outgoing, in_beats, out_index, in_index, sync, ramp, final_ratio)
    sync_end = incoming[min(in_index + sync, len(incoming) - 1)]
    ramp_end = incoming[min(in_index + sync + ramp, len(incoming) - 1)]
    report = {
        "who": who,
        "outgoing_bpm": round(60 / out_period, 3), "incoming_bpm": round(60 / in_period, 3),
        "shared_bpm": round(60 / shared, 3),
        "final_bpm": round(60 / (in_period * final_ratio), 3),
        "meet_at": round(outgoing[out_index], 4),
        "sync_end_at": round(sync_end, 4),
        "ramp_end_at": round(ramp_end, 4),
        "outgoing_ramp_at": round(outgoing[max(0, out_index - in_index - ramp)], 4) if who != "incoming" else None,
        "sync_seconds": round(sync_end - incoming[in_index], 3),
        "ramp_seconds": round(ramp_end - sync_end, 3),
        "incoming_sync_ratio": round(sync_ratio, 6),
        "outgoing_ratio": round(out_ratio, 6),
    }
    return {"outgoing": outgoing, "incoming": incoming, "report": report}


def timemap(beats, times, start, end):
    """(source second, output second) pairs for rendering beats[...] of one song from file second
    `start` to `end`: every beat inside, plus the two ends, stretched like their nearest gap."""
    if len(beats) < 2:
        raise ValueError("need at least two beats")
    pairs = [(b, t) for b, t in zip(beats, times) if start <= b <= end]
    first_ratio = (times[1] - times[0]) / (beats[1] - beats[0])
    last_ratio = (times[-1] - times[-2]) / (beats[-1] - beats[-2])

    def place(s):
        i = bisect_left(beats, s)
        if i == 0:
            return times[0] - (beats[0] - s) * first_ratio
        if i >= len(beats):
            return times[-1] + (s - beats[-1]) * last_ratio
        a, b = i - 1, i
        return times[a] + (s - beats[a]) * (times[b] - times[a]) / (beats[b] - beats[a])
    if not pairs or pairs[0][0] > start:
        pairs.insert(0, (start, place(start)))
    if pairs[-1][0] < end:
        pairs.append((end, place(end)))
    return pairs


def meeting_point(out_labels, in_labels, out_offset, in_offset, in_start=0.0):
    """Which beats meet: the incoming song's first bar start at or after `in_start` (file seconds,
    the clip's in point), and the outgoing bar start nearest to where that beat plays now.

    *_labels: [(time, bar, beat_in_bar, index, unsure)] from placement.clean, in file seconds.
    *_offset: timeline second at which the file's second 0 plays (clip at 100% speed)."""
    in_bars = [i for i, label in enumerate(in_labels) if label[2] == 1 and label[0] >= in_start]
    out_bars = [i for i, label in enumerate(out_labels) if label[2] == 1]
    if not in_bars or not out_bars:
        raise ValueError("no bar starts to align")
    in_index = in_bars[0]
    when = in_labels[in_index][0] + in_offset
    out_index = min(out_bars, key=lambda i: abs(out_labels[i][0] + out_offset - when))
    return out_index, in_index
