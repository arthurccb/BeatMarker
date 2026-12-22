"""Small windows in Resolve's own UI toolkit (fusion.UIManager). Runs inside Resolve."""

import math

WHO = [("incoming", "Incoming follows: it plays at the outgoing tempo, then eases to its own"),
       ("outgoing", "Outgoing leads: it eases to the incoming tempo before the mix"),
       ("middle", "Meet in the middle: both move to the tempo halfway between")]
PITCH = [("keep", "Keep key (tempo changes, pitch stays)"),
         ("vinyl", "Vinyl (pitch follows tempo, like a turntable)")]
MIN_BPM, MAX_BPM = 20.0, 400.0


def show(fusion, bmd, text):
    """A message with an OK button; also printed to the console."""
    print(f"BeatMarker: {text}")
    try:
        ui = fusion.UIManager
        dispatcher = bmd.UIDispatcher(ui)
        window = dispatcher.AddWindow({"ID": "BeatMarker", "WindowTitle": "BeatMarker", "Geometry": [300, 300, 560, 200]},
                                      ui.VGroup([ui.Label({"ID": "Text", "Text": text, "WordWrap": True}),
                                                 ui.Button({"ID": "OK", "Text": "OK"})]))

        def close(event):
            dispatcher.ExitLoop()
        window.On.OK.Clicked = close
        window.On.BeatMarker.Close = close
        window.Show()
        dispatcher.RunLoop()
        window.Hide()
    except Exception:  # noqa: BLE001 - the console line above is the fallback
        pass


class Cancelled(Exception):
    """The user pressed Cancel in the progress window."""


class Progress:
    """A window that says what is happening while a child process works, with the elapsed time and a
    Cancel button. Resolve keeps drawing while it is open. Falls back to a plain wait when Resolve's
    UI toolkit is not available."""

    def __init__(self, fusion, bmd):
        self.fusion, self.bmd = fusion, bmd
        self.window = self.dispatcher = self.items = None
        self.notes = []  # how each wait ended, for last_run.log

    def _open(self):
        if self.window is None:
            ui = self.fusion.UIManager
            self.dispatcher = self.bmd.UIDispatcher(ui)
            self.window = self.dispatcher.AddWindow(
                {"ID": "BMProgress", "WindowTitle": "BeatMarker - working", "Geometry": [320, 320, 560, 150]},
                ui.VGroup([ui.Label({"ID": "Label", "Text": "", "WordWrap": True}),
                           ui.Label({"ID": "Time", "Text": "", "Weight": 0}),
                           ui.HGroup({"Weight": 0}, [ui.HGap(), ui.Button({"ID": "Cancel", "Text": "Cancel"})])]))
            self.items = self.window.GetItems()
            self.timer = ui.Timer({"ID": "BMTick", "Interval": 250})
        self.window.Show()

    def run(self, command, timeout, label):
        import subprocess
        import threading
        import time
        try:
            self._open()
        except Exception:  # noqa: BLE001 - no UI toolkit: just wait
            return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        child = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                 encoding="utf-8", errors="replace",
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        output, state = {}, {"cancelled": False, "timed_out": False, "looping": False, "done": False, "closed_by": None}
        reader = threading.Thread(target=lambda: output.update(zip(("out", "err"), child.communicate())), daemon=True)
        reader.start()
        started = time.time()
        self.items["Label"].Text = label
        self.items["Time"].Text = "0 s"

        def update():
            elapsed = time.time() - started
            self.items["Time"].Text = f"{elapsed:.0f} s"
            if elapsed > timeout and child.poll() is None:
                state["timed_out"] = True
                child.kill()

        def finish(by):
            if not state["done"]:
                state["closed_by"] = state["closed_by"] or by
                self.dispatcher.ExitLoop()

        def tick(event):  # Resolve's ui.Timer; it does not fire in every version, hence watch() too
            update()
            if not reader.is_alive():
                finish("timer")

        def watch():
            while not state["done"]:
                time.sleep(0.5)
                try:
                    update()
                    if not reader.is_alive() and state["looping"]:
                        finish("watcher")
                except Exception:  # noqa: BLE001 - the window may be gone already
                    pass

        def cancel(event):
            if child.poll() is None:
                state["cancelled"] = True
                child.kill()
            finish("cancel button")
        self.dispatcher.On.BMTick.Timeout = tick
        self.window.On.Cancel.Clicked = cancel
        self.window.On.BMProgress.Close = cancel
        threading.Thread(target=watch, daemon=True).start()
        try:
            self.timer.Start()
        except Exception:  # noqa: BLE001 - the watcher thread does the job
            pass
        if reader.is_alive():
            state["looping"] = True
            self.dispatcher.RunLoop()
        state["done"] = True
        try:
            self.timer.Stop()
        except Exception:  # noqa: BLE001
            pass
        reader.join()
        self.notes.append(f"progress: {label[:50]!r} took {time.time() - started:.1f} s, "
                          f"window closed by {state['closed_by'] or 'finishing before it opened'}")
        if state["cancelled"]:
            raise Cancelled()
        if state["timed_out"]:
            raise TimeoutError(f"Timed out after {timeout} s. You can raise analysis_timeout_seconds in config.json.")
        return subprocess.CompletedProcess(command, child.returncode, output.get("out", ""), output.get("err", ""))

    def close(self):
        if self.window is not None:
            self.window.Hide()


def ask_transition(fusion, bmd, out_name, out_bpm, in_name, in_bpm, per_bar, settings):
    """Transition settings from the user, or None when cancelled."""
    try:
        ui = fusion.UIManager
        dispatcher = bmd.UIDispatcher(ui)
    except Exception as exc:  # noqa: BLE001 - Resolve Free 19.1+ disables UIManager
        raise RuntimeError(
            "DaVinci Resolve's UI toolkit (UIManager) is not available. "
            "BeatMarker's transition dialog requires DaVinci Resolve Studio."
        ) from exc

    def row(label, widget):
        return ui.HGroup({"Weight": 0}, [ui.Label({"Text": label, "Weight": 0.35}), widget])
    final = settings.get("final_bpm")
    window = dispatcher.AddWindow(
        {"ID": "BeatMatch", "WindowTitle": "BeatMarker - Beat-match transition", "Geometry": [300, 250, 620, 350]},
        ui.VGroup([
            ui.Label({"Text": f"Outgoing: {out_name} ({out_bpm:g} BPM)\nIncoming: {in_name} ({in_bpm:g} BPM)",
                      "WordWrap": True, "Weight": 0}),
            row("Who changes tempo", ui.ComboBox({"ID": "Who", "Weight": 0.65})),
            row("Together for (bars)", ui.SpinBox({"ID": "Sync", "Minimum": 1, "Maximum": 512,
                                                    "Value": int(settings["sync_bars"]), "Weight": 0.65})),
            row("Ease over (bars)", ui.SpinBox({"ID": "Ramp", "Minimum": 0, "Maximum": 512,
                                                 "Value": int(settings["ramp_bars"]), "Weight": 0.65})),
            row("Incoming ends at BPM", ui.LineEdit({"ID": "Final", "Text": f"{final:g}" if final else "",
                                                     "PlaceholderText": f"its own tempo ({in_bpm:g})", "Weight": 0.65})),
            row("Pitch", ui.ComboBox({"ID": "Pitch", "Weight": 0.65})),
            ui.Label({"ID": "Info", "Text": "", "WordWrap": True, "Weight": 0}),
            ui.HGroup({"Weight": 0}, [ui.Label({"Text": "Homerius · homerius.org", "Weight": 0}), ui.HGap(),
                                      ui.Button({"ID": "Cancel", "Text": "Cancel"}),
                                      ui.Button({"ID": "OK", "Text": "Make transition"})]),
        ]))
    items = window.GetItems()
    items["Who"].AddItems([text for _, text in WHO])
    keys = [key for key, _ in WHO]
    items["Who"].CurrentIndex = keys.index(settings["who"]) if settings["who"] in keys else 0
    items["Pitch"].AddItems([text for _, text in PITCH])
    items["Pitch"].CurrentIndex = 1 if settings.get("pitch") == "vinyl" else 0
    answer = {}

    def info(event=None):
        who = WHO[items["Who"].CurrentIndex][0]
        shared = {"incoming": out_bpm, "outgoing": in_bpm, "middle": (out_bpm + in_bpm) / 2}[who]
        bar = 60.0 / shared * per_bar
        sync, ramp = items["Sync"].Value, items["Ramp"].Value
        items["Info"].Text = (f"Together at {shared:.1f} BPM for {sync * bar:.1f} s, then the incoming song eases "
                              f"over {ramp * bar:.1f} s. The mix starts on the incoming song's first bar.")

    def ok(event):
        text = items["Final"].Text.strip().replace(",", ".")
        try:
            final_bpm = float(text) if text else None
        except ValueError:
            items["Info"].Text = "Type a number for the final BPM, or leave it empty for the song's own tempo."
            return
        if final_bpm is not None and (not math.isfinite(final_bpm) or not MIN_BPM <= final_bpm <= MAX_BPM):
            items["Info"].Text = (f"Final BPM must be between {MIN_BPM:g} and {MAX_BPM:g}, "
                                  "or leave it empty for the song's own tempo.")
            return
        answer.update({"who": WHO[items["Who"].CurrentIndex][0], "sync_bars": int(items["Sync"].Value),
                       "ramp_bars": int(items["Ramp"].Value), "final_bpm": final_bpm,
                       "pitch": PITCH[items["Pitch"].CurrentIndex][0]})
        dispatcher.ExitLoop()

    def cancel(event):
        dispatcher.ExitLoop()
    window.On.OK.Clicked = ok
    window.On.Cancel.Clicked = cancel
    window.On.BeatMatch.Close = cancel
    window.On.Who.CurrentIndexChanged = info
    window.On.Sync.ValueChanged = info
    window.On.Ramp.ValueChanged = info
    info()
    window.Show()
    dispatcher.RunLoop()
    window.Hide()
    return answer or None
