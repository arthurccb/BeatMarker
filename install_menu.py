"""Install or remove BeatMarker items in DaVinci Resolve's Workspace > Scripts > Utility menu.

Usage:
    python install_menu.py              Install (or update) the Resolve menu items.
    python install_menu.py --uninstall  Remove the Resolve menu items.
"""

import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
ITEMS = {
    "BeatMarker - Mark selected clips.py": "resolve_menu.py",
    "BeatMarker - Beat-match transition.py": "resolve_transition.py",
}
LEGACY_ITEMS = (
    "Beat Markers - Mark selected clips.py",
    "Beat Markers - Beat-match transition.py",
)
STUB = '''# Installed by BeatMarker (install_menu.py). Safe to delete to remove the menu item.
import runpy
runpy.run_path(r"{script}", init_globals={{"resolve": resolve, "fusion": globals().get("fusion"), "bmd": globals().get("bmd")}})
'''


def menu_dir():
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise RuntimeError(
            "APPDATA is not set. BeatMarker's automatic menu installer currently supports Windows only."
        )
    return Path(appdata) / "Blackmagic Design" / "DaVinci Resolve" / "Support" / "Fusion" / "Scripts" / "Utility"


def install():
    menu = menu_dir()
    menu.mkdir(parents=True, exist_ok=True)
    for old_name in LEGACY_ITEMS:
        old = menu / old_name
        if old.is_file():
            old.unlink()
            print(f"Removed legacy menu item {old}")
    for name, script in ITEMS.items():
        target = menu / name
        target.write_text(STUB.format(script=ROOT / script), encoding="utf-8")
        print(f"Installed {target}")


def uninstall():
    menu = menu_dir()
    removed = 0
    for name in (*ITEMS.keys(), *LEGACY_ITEMS):
        target = menu / name
        if target.is_file():
            target.unlink()
            print(f"Removed {target}")
            removed += 1
    if not removed:
        print("No BeatMarker menu items were found.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Install or remove BeatMarker menu items in DaVinci Resolve.")
    parser.add_argument("--uninstall", action="store_true", help="Remove BeatMarker menu items from Resolve.")
    args = parser.parse_args(argv)
    try:
        if args.uninstall:
            uninstall()
        else:
            install()
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
