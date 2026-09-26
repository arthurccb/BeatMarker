"""Entry point for Resolve's Workspace > Scripts > Beat Markers item. Not run by hand."""

from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
for _name in [m for m in sys.modules if m == "beatmarker" or m.startswith("beatmarker.")]:
    del sys.modules[_name]  # always run the current code

from beatmarker import resolve_side  # noqa: E402


def show(fusion, bmd, text):
    print(f"Beat Markers: {text}")
    try:
        ui = fusion.UIManager
        dispatcher = bmd.UIDispatcher(ui)
        window = dispatcher.AddWindow({"ID": "BeatMarkers", "WindowTitle": "Beat Markers", "Geometry": [300, 300, 560, 200]},
                                      ui.VGroup([ui.Label({"ID": "Text", "Text": text, "WordWrap": True}),
                                                 ui.Button({"ID": "OK", "Text": "OK"})]))

        def close(event):
            dispatcher.ExitLoop()
        window.On.OK.Clicked = close
        window.On.BeatMarkers.Close = close
        window.Show()
        dispatcher.RunLoop()
        window.Hide()
    except Exception:  # noqa: BLE001 - the console line above is the fallback
        pass


if "resolve" not in globals():
    raise RuntimeError("Start this from Resolve: Workspace > Scripts > Beat Markers - Mark selected clips.")

try:
    message = resolve_side.mark_selected(resolve)
except Exception as exc:  # noqa: BLE001 - the user has no console open
    message = f"Something went wrong: {type(exc).__name__}: {exc}\n\n{traceback.format_exc()[-1500:]}"
show(globals().get("fusion"), globals().get("bmd"), message)
