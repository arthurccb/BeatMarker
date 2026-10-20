"""The progress window against a stand-in for Resolve's UI toolkit whose timer never fires (as in
Resolve 21)."""

import sys
from pathlib import Path
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from beatmarker import dialogs  # noqa: E402


class Events:
    def __init__(self):
        self.handlers = {}

    def __getattr__(self, name):
        return self.handlers.setdefault(name, mock.Mock())


class Dispatcher:
    def __init__(self):
        self.exit = threading.Event()
        self.On = Events()
        self.window = mock.Mock()
        self.window.On = Events()
        self.items = {"Label": mock.Mock(), "Time": mock.Mock(), "Cancel": mock.Mock()}
        self.window.GetItems.return_value = self.items

    def AddWindow(self, props, layout):
        return self.window

    def RunLoop(self):
        self.exit.wait(20)

    def ExitLoop(self):
        self.exit.set()


def progress():
    dispatcher = Dispatcher()
    fusion = mock.Mock()
    bmd = mock.Mock()
    bmd.UIDispatcher.return_value = dispatcher
    return dialogs.Progress(fusion, bmd), dispatcher


class ProgressWindow(unittest.TestCase):
    def test_closes_by_itself_when_the_timer_never_fires(self):
        window, dispatcher = progress()
        result = window.run([sys.executable, "-c", "import time; time.sleep(1.2); print('done')"], 30, "Working")
        self.assertEqual(result.stdout.strip(), "done")
        self.assertIn("watcher", window.notes[-1])
        self.assertTrue(dispatcher.items["Time"].Text.endswith(" s"))

    def test_quick_child_needs_no_loop(self):
        window, _ = progress()
        result = window.run([sys.executable, "-c", "print('x')"], 30, "Quick")
        self.assertEqual(result.returncode, 0)

    def test_cancel_kills_the_child(self):
        window, dispatcher = progress()

        def press_cancel():
            import time
            time.sleep(0.8)
            dispatcher.window.On.Cancel.Clicked(None)
        threading.Thread(target=press_cancel, daemon=True).start()
        with self.assertRaises(dialogs.Cancelled):
            window.run([sys.executable, "-c", "import time; time.sleep(30)"], 60, "Long")


if __name__ == "__main__":
    unittest.main()
