"""Unit tests for resolve_side helpers (frame-rate parsing, version guards)."""

import sys
from pathlib import Path
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from beatmarker import resolve_side, transition_side  # noqa: E402


class FrameRate(unittest.TestCase):
    def test_parses_numeric_and_drop_frame_strings(self):
        self.assertEqual(resolve_side.frame_rate(24), 24.0)
        self.assertEqual(resolve_side.frame_rate("23.976"), 23.976)
        self.assertEqual(resolve_side.frame_rate("29.97 DF"), 29.97)
        self.assertEqual(resolve_side.frame_rate("59.94 DF"), 59.94)
        self.assertEqual(resolve_side.frame_rate(None, 30.0), 30.0)
        self.assertEqual(resolve_side.frame_rate("invalid", 25.0), 25.0)


class ResolveVersionGuard(unittest.TestCase):
    def _resolve_without_selected_clips(self):
        class OldTimeline:
            pass
        project = mock.Mock(GetCurrentTimeline=lambda: OldTimeline())
        resolve = mock.Mock()
        resolve.GetProjectManager.return_value.GetCurrentProject.return_value = project
        return resolve

    def test_mark_selected_reports_old_resolve(self):
        message = resolve_side.mark_selected(self._resolve_without_selected_clips())
        self.assertIn("21.0.4", message)

    def test_transition_prepare_reports_old_resolve(self):
        message = transition_side.prepare(self._resolve_without_selected_clips())
        self.assertIn("21.0.4", message)


if __name__ == "__main__":
    unittest.main()
