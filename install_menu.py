"""Add the Beat Markers items to Resolve's Workspace > Scripts menu."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MENU = Path(os.environ["APPDATA"]) / "Blackmagic Design" / "DaVinci Resolve" / "Support" / "Fusion" / "Scripts" / "Utility"
ITEMS = {"Beat Markers - Mark selected clips.py": "resolve_menu.py",
         "Beat Markers - Beat-match transition.py": "resolve_transition.py"}
STUB = '''# Installed by Beat Markers (install_menu.py). Safe to delete to remove the menu item.
import runpy
runpy.run_path(r"{script}", init_globals={{"resolve": resolve, "fusion": globals().get("fusion"), "bmd": globals().get("bmd")}})
'''

if __name__ == "__main__":
    MENU.mkdir(parents=True, exist_ok=True)
    for name, script in ITEMS.items():
        target = MENU / name
        target.write_text(STUB.format(script=ROOT / script), encoding="utf-8")
        print(f"Installed {target}")
