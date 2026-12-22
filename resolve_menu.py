"""Entry point for Resolve's Workspace > Scripts > Utility > BeatMarker item. Not run by hand."""

from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
for _name in [m for m in sys.modules if m == "beatmarker" or m.startswith("beatmarker.")]:
    del sys.modules[_name]  # always run the current code

from beatmarker import dialogs, resolve_side  # noqa: E402

if "resolve" not in globals():
    raise RuntimeError("Start this from Resolve: Workspace > Scripts > Utility > BeatMarker - Mark selected clips.")

_fusion, _bmd = globals().get("fusion"), globals().get("bmd")
resolve_side.progress = dialogs.Progress(_fusion, _bmd)
try:
    message = resolve_side.mark_selected(resolve)
except dialogs.Cancelled:
    message = "Cancelled. Clips finished before that keep their markers."
except Exception as exc:  # noqa: BLE001 - the user has no console open
    message = f"Something went wrong: {type(exc).__name__}: {exc}\n\n{traceback.format_exc()[-1500:]}"
resolve_side.progress.close()
dialogs.show(_fusion, _bmd, message)
