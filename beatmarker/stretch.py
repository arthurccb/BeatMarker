"""Render one song through a beat time map. Runs in the project's .venv (not inside Resolve).

    .venv\\Scripts\\python.exe beatmarker\\stretch.py <job.json>

The job is {"file", "start", "end", "map", "timeline_start", "pitch", "out"}:
file/start/end: the source file and the part of it to render (seconds).
map: [[source second, timeline second], ...] at every beat (transition.timemap).
timeline_start: the timeline second the output's first sample will play at; the output starts with
  silence up to the first mapped point, so beats land on the sample even though Resolve places
  clips on whole frames.
pitch: "keep" (tempo changes, key stays: Rubber Band R3 engine) or "vinyl" (pitch follows tempo,
  like a turntable: direct resampling).
out: the WAV to write (32-bit float stereo, 48 kHz).

Prints one line "STRETCH_RESULT:<json>" with {"ok", "out", "seconds", "error"}.
"""

import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from beatmarker.analyze import find_ffmpeg  # noqa: E402

RUBBERBAND = ROOT / "tools" / "rubberband" / "rubberband-r3.exe"
PREFIX = "STRETCH_RESULT:"
RATE = 48000
CHANNELS = 2  # mono sources play on both sides
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run(command):
    child = subprocess.run(command, capture_output=True, creationflags=NO_WINDOW)
    if child.returncode != 0:
        raise RuntimeError(f"{Path(command[0]).name} failed: " + child.stderr.decode("utf-8", "replace").strip()[-500:])
    return child.stdout


def decode(path, start, end, count):
    """[frames, channels] float32 samples of path[start:end] at RATE, sample exact."""
    import numpy as np
    raw = run([find_ffmpeg(), "-v", "error", "-nostdin", "-i", str(path), "-vn", "-map", "0:a:0",
               "-af", f"aresample={RATE},atrim=start={start:.6f}:end={end:.6f}",
               "-ac", str(count), "-f", "f32le", "-"])
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, count)


def write_wav(path, samples):
    """32-bit float WAV."""
    import numpy as np
    data = np.ascontiguousarray(samples, dtype="<f4")
    frames, count = data.shape
    size = data.nbytes
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 36 + size) + b"WAVE")
        f.write(b"fmt " + struct.pack("<IHHIIHH", 16, 3, count, RATE, RATE * count * 4, count * 4, 32))
        f.write(b"data" + struct.pack("<I", size))
        f.write(data.tobytes())


def read_wav(path, count):
    import numpy as np
    raw = run([find_ffmpeg(), "-v", "error", "-nostdin", "-i", str(path), "-f", "f32le", "-ac", str(count), "-"])
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, count)


def keep_key(samples, points, frames_out, work):
    """Rubber Band R3 with a time map: every point lands on its output sample exactly."""
    source, target = Path(work) / "in.wav", Path(work) / "out.wav"
    timemap = Path(work) / "map.txt"
    write_wav(source, samples)
    # A "0 0" key frame makes Rubber Band compute 0/0 and leave the first stretch out; the start
    # of the file is always a key frame anyway.
    timemap.write_text("".join(f"{s} {t}\n" for s, t in points if s > 0 and t > 0), encoding="ascii")
    if not RUBBERBAND.is_file():
        raise RuntimeError(f"Rubber Band is missing ({RUBBERBAND}). Run setup.cmd.")
    run([str(RUBBERBAND), "-q", "--fine", "--ignore-clipping", "-M", str(timemap),
         "-D", f"{frames_out / RATE:.9f}", str(source), str(target)])
    return read_wav(target, samples.shape[1])


def vinyl(samples, points, frames_out):
    """Varispeed: read the source faster or slower, so pitch moves with tempo."""
    import numpy as np
    src = np.array([s for s, _ in points], dtype=np.float64)
    dst = np.array([t for _, t in points], dtype=np.float64)
    position = np.interp(np.arange(frames_out, dtype=np.float64), dst, src)
    base = np.floor(position).astype(np.int64)
    frac = (position - base)[:, None]
    last = len(samples) - 1

    def at(offset):
        return samples[np.clip(base + offset, 0, last)].astype(np.float64)
    p0, p1, p2, p3 = at(-1), at(0), at(1), at(2)  # Catmull-Rom cubic between p1 and p2
    out = p1 + 0.5 * frac * (p2 - p0 + frac * (2 * p0 - 5 * p1 + 4 * p2 - p3 + frac * (3 * (p1 - p2) + p3 - p0)))
    return out.astype(np.float32)


def render(job):
    import numpy as np
    start, end = float(job["start"]), float(job["end"])
    count = CHANNELS
    samples = decode(job["file"], start, end, count)
    lead = float(job["map"][0][1]) - float(job["timeline_start"])
    if lead < 0:
        raise RuntimeError("timeline_start is after the first mapped point")
    first_out = float(job["map"][0][1])
    points = [(int(round((float(s) - start) * RATE)), int(round((float(t) - first_out) * RATE)))
              for s, t in job["map"]]
    points = [(min(max(s, 0), len(samples)), t) for s, t in points]
    if any(b[0] <= a[0] or b[1] <= a[1] for a, b in zip(points, points[1:])):
        raise RuntimeError("the time map must keep moving forward")
    frames_out = points[-1][1]
    if job.get("pitch", "keep") == "vinyl":
        body = vinyl(samples, points, frames_out)
    else:
        with tempfile.TemporaryDirectory(prefix="beatmarker-") as work:
            body = keep_key(samples, points, frames_out, work)
    pad = np.zeros((int(round(lead * RATE)), count), dtype=np.float32)
    out = Path(job["out"])
    out.parent.mkdir(parents=True, exist_ok=True)
    write_wav(out, np.concatenate([pad, body[:frames_out]]))
    return {"ok": True, "out": str(out), "seconds": round((len(pad) + min(len(body), frames_out)) / RATE, 4)}


def main(argv):
    if len(argv) != 2:
        print(PREFIX + json.dumps({"ok": False, "error": "usage: stretch.py <job.json>"}))
        return 2
    try:
        result = render(json.loads(Path(argv[1]).read_text(encoding="utf-8")))
    except Exception as exc:  # noqa: BLE001 - the Resolve side shows this text to the user
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    print(PREFIX + json.dumps(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
