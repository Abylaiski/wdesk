import inspect
import os
import sys
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_DIR = os.path.join(REPO_ROOT, "server")
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

import windows_desktop_mcp as mcp  # noqa: E402


class WdeskV63PerfTests(unittest.TestCase):
    def test_do_type_batches_unicode_events_in_fast_mode(self) -> None:
        calls = []
        with mock.patch.object(mcp, "_check_user_takeover"), \
             mock.patch.object(mcp, "_send_inputs", side_effect=lambda evs: calls.append(len(evs))), \
             mock.patch.object(mcp.OVERLAY, "status"):
            old = mcp.STATE.fast_mode
            mcp.STATE.fast_mode = True
            try:
                res = mcp._do_type("a" * 40)
            finally:
                mcp.STATE.fast_mode = old
        self.assertEqual(res["length"], 40)
        # 40 chars in chunks of 32 -> exactly 2 batched SendInput calls instead of 40!
        self.assertEqual(len(calls), 2)
        self.assertEqual(sum(calls), 80)  # keydown + keyup per char

    def test_wait_for_window_uses_fast_poll_default(self) -> None:
        sig = inspect.signature(mcp._wait_for_window)
        self.assertLessEqual(sig.parameters["poll_ms"].default, 80)

    def test_do_type_uses_low_interval_default(self) -> None:
        sig = inspect.signature(mcp._do_type)
        self.assertLessEqual(sig.parameters["interval_ms"].default, 5)

    def test_build_uia_snapshot_reports_elements_complete(self) -> None:
        fake_uia = {
            "mode": "cache",
            "content_count": 2,
            "nodes": [
                {"name": "OK", "type": "Button", "value": "", "is_password": False, "rect": [10, 10, 80, 40], "center": [45, 25]},
                {"name": "Cancel", "type": "Button", "value": "", "is_password": False, "rect": [90, 10, 160, 40], "center": [125, 25]},
            ],
        }
        with mock.patch.object(mcp.UIA, "query", return_value=fake_uia), \
             mock.patch.object(mcp, "_get_active_window_info", return_value={"hwnd": 1, "title": "Test", "process": "app.exe"}), \
             mock.patch.object(mcp, "_get_monitor_rect_for_hwnd", return_value=(0, 0, 1920, 1080)), \
             mock.patch.object(mcp, "_get_cursor_pos", return_value=(100, 100)):
            snap_full = mcp._build_uia_snapshot(hwnd=1, max_elements=10)
            snap_trunc = mcp._build_uia_snapshot(hwnd=1, max_elements=2)
        self.assertTrue(snap_full["elements_complete"])
        self.assertFalse(snap_trunc["elements_complete"])


if __name__ == "__main__":
    unittest.main()
