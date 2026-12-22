"""Entry point for Resolve's Workspace > Scripts > Utility > BeatMarker transition item. Not run by hand."""

from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
for _name in [m for m in sys.modules if m == "beatmarker" or m.startswith("beatmarker.")]:
    del sys.modules[_name]  # always run the current code

from beatmarker import dialogs, resolve_side, transition_side  # noqa: E402

if "resolve" not in globals():
    raise RuntimeError("Start this from Resolve: Workspace > Scripts > Utility > BeatMarker - Beat-match transition.")

_fusion, _bmd = globals().get("fusion"), globals().get("bmd")
resolve_side.progress = dialogs.Progress(_fusion, _bmd)
ctx = None
try:
    ctx = transition_side.prepare(resolve)
    if isinstance(ctx, str):
        message = ctx
    else:
        settings = transition_side.remembered()
        out, inc = ctx["out"], ctx["in"]
        choices = dialogs.ask_transition(_fusion, _bmd, out["name"], out["bpm"], inc["name"], inc["bpm"],
                                         inc["per_bar"], settings)
        if choices is None:
            message = None
        else:
            transition_side.remember(choices)
            message = transition_side.apply(ctx, choices)
except dialogs.Cancelled:
    message = "Cancelled. Nothing was added to the timeline."
except Exception as exc:  # noqa: BLE001 - the user has no console open
    message = f"Something went wrong: {type(exc).__name__}: {exc}\n\n{traceback.format_exc()[-1500:]}"
resolve_side.progress.close()
if isinstance(ctx, dict):
    ctx["log"].extend(resolve_side.progress.notes)
    transition_side.write_log(ctx)
if message:
    dialogs.show(_fusion, _bmd, message)
