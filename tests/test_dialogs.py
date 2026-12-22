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

    def test_timeout_kills_the_child_and_raises_timeout_error(self):
        window, _ = progress()
        with self.assertRaises(TimeoutError):
            window.run([sys.executable, "-c", "import time; time.sleep(30)"], 0.3, "Slow")


class TransitionDialog(unittest.TestCase):
    def test_missing_uimanager_reports_studio_requirement(self):
        with self.assertRaises(RuntimeError) as ctx:
            dialogs.ask_transition(None, None, "Out", 128, "In", 120, 4,
                                   {"who": "incoming", "sync_bars": 8, "ramp_bars": 4, "final_bpm": None, "pitch": "keep"})
        self.assertIn("DaVinci Resolve Studio", str(ctx.exception))

    def test_rejects_invalid_final_bpm_and_accepts_valid(self):
        dispatcher = Dispatcher()
        items = {
            "Who": mock.Mock(CurrentIndex=0),
            "Sync": mock.Mock(Value=8),
            "Ramp": mock.Mock(Value=4),
            "Final": mock.Mock(Text="-120"),
            "Pitch": mock.Mock(CurrentIndex=0),
            "Info": mock.Mock(Text=""),
        }
        dispatcher.window.GetItems.return_value = items
        fusion = mock.Mock()
        bmd = mock.Mock()
        bmd.UIDispatcher.return_value = dispatcher

        def drive():
            for bad in ("-120", "0", "nan", "inf", "5", "999"):
                items["Final"].Text = bad
                dispatcher.window.On.OK.Clicked(None)
                self.assertFalse(dispatcher.exit.is_set(), f"should reject {bad}")
                self.assertIn("between", items["Info"].Text)
            items["Final"].Text = "124.5"
            dispatcher.window.On.OK.Clicked(None)

        dispatcher.RunLoop = drive
        result = dialogs.ask_transition(fusion, bmd, "Out", 128, "In", 120, 4,
                                        {"who": "incoming", "sync_bars": 8, "ramp_bars": 4, "final_bpm": None, "pitch": "keep"})
        self.assertEqual(result["final_bpm"], 124.5)


if __name__ == "__main__":
    unittest.main()
