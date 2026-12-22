"""Find beats and downbeats in a media file. Runs in the project's .venv (not inside Resolve).

    .venv\\Scripts\\python.exe beatmarker\\analyze.py <media file> [device]

Decodes the audio with ffmpeg, runs the beat_this tracker and prints one line
"BEATS_RESULT:<json>" with {"ok", "beats", "downbeats", "bpm", "duration", "cached"}.
Times are seconds from the first audio sample of the file. Results are cached per file
(path + size + modified time) in cache/, so re-marking the same song is instant.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache"
PREFIX = "BEATS_RESULT:"
SAMPLE_RATE = 22050
CACHE_VERSION = 1


def cache_file(path):
    stat = os.stat(path)
    key = f"{CACHE_VERSION}|{os.path.abspath(path).lower()}|{stat.st_size}|{int(stat.st_mtime)}"
    return CACHE / (hashlib.sha1(key.encode("utf-8")).hexdigest() + ".json")


def find_ffmpeg():
    found = os.environ.get("BEATMARKER_FFMPEG") or shutil.which("ffmpeg")
    if not found:
        raise RuntimeError("ffmpeg was not found. Install it (winget install ffmpeg) or set BEATMARKER_FFMPEG.")
    return found


def decode(path):
    """Mono float32 samples at SAMPLE_RATE, starting at the file's first audio sample."""
    import numpy as np
    command = [find_ffmpeg(), "-v", "error", "-nostdin", "-i", str(path), "-vn", "-map", "0:a:0",
               "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"]
    child = subprocess.run(command, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if child.returncode != 0:
        raise RuntimeError("ffmpeg could not read the audio: " + child.stderr.decode("utf-8", "replace").strip()[-500:])
    signal = np.frombuffer(child.stdout, dtype=np.float32)
    if signal.size == 0:
        raise RuntimeError("The file has no audio stream.")
    return signal


def estimate_bpm(beats):
    if len(beats) < 3:
        return None
    gaps = sorted(b - a for a, b in zip(beats, beats[1:]))
    median = gaps[len(gaps) // 2]
    return round(60.0 / median, 2) if median > 0 else None


def resolve_device(setting=None):
    """Choose the PyTorch device ('cuda' if available when set to 'auto', otherwise 'cpu')."""
    choice = (setting or os.environ.get("BEATMARKER_DEVICE") or "auto").strip().lower()
    if choice == "auto":
        import torch
        return "cuda" if torch.cuda.is_available() else "cpu"
    return choice


def analyze(path, device="auto"):
    target = cache_file(path)
    if target.is_file():
        result = json.loads(target.read_text(encoding="utf-8"))
        result["cached"] = True
        return result
    from beat_this.inference import Audio2Beats
    signal = decode(path)
    tracker = Audio2Beats(checkpoint_path="final0", device=resolve_device(device), dbn=False)
    beats, downbeats = tracker(signal, SAMPLE_RATE)
    beats = [round(float(t), 4) for t in beats]
    result = {"ok": True, "file": str(path), "beats": beats,
              "downbeats": [round(float(t), 4) for t in downbeats],
              "bpm": estimate_bpm(beats), "duration": round(signal.size / SAMPLE_RATE, 4)}
    CACHE.mkdir(exist_ok=True)
    target.write_text(json.dumps(result), encoding="utf-8")
    result["cached"] = False
    return result


def main(argv):
    if len(argv) not in (2, 3):
        print(PREFIX + json.dumps({"ok": False, "error": "usage: analyze.py <media file> [device]"}))
        return 2
    try:
        device = argv[2] if len(argv) == 3 else "auto"
        result = analyze(argv[1], device=device)
    except Exception as exc:  # noqa: BLE001 - the Resolve side shows this text to the user
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    print(PREFIX + json.dumps(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
