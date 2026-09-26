"""Add "Beat Markers - Mark selected clips" to Resolve's Workspace > Scripts menu."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MENU = Path(os.environ["APPDATA"]) / "Blackmagic Design" / "DaVinci Resolve" / "Support" / "Fusion" / "Scripts" / "Utility"
STUB = f'''# Installed by Beat Markers (install_menu.py). Safe to delete to remove the menu item.
import runpy
runpy.run_path(r"{ROOT / 'resolve_menu.py'}", init_globals={{"resolve": resolve, "fusion": globals().get("fusion"), "bmd": globals().get("bmd")}})
'''

if __name__ == "__main__":
    MENU.mkdir(parents=True, exist_ok=True)
    target = MENU / "Beat Markers - Mark selected clips.py"
    target.write_text(STUB, encoding="utf-8")
    print(f"Installed {target}")
