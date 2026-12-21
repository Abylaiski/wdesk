import os
import sys
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_DIR = os.path.join(REPO_ROOT, "server")
CLI_DIR = os.path.join(REPO_ROOT, "cli")
for p in (SERVER_DIR, CLI_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import windows_desktop_mcp as mcp  # noqa: E402
import wdesk  # noqa: E402


class DesktopMcpP0V53Tests(unittest.TestCase):
    def test_expect_condition_uses_text_key_without_json_false_positives(self) -> None:
        fake_active = {"hwnd": 123, "title": "TestApp", "process": "test.exe", "rect": [0, 0, 800, 600]}
        fake_uia_text = {"window": "TestApp", "mode": "cache_request", "line_count": 1, "text": "Hello World"}
        with mock.patch.object(mcp, "_get_active_window_info", return_value=fake_active), \
             mock.patch.object(mcp.UIA, "query", return_value=fake_uia_text), \
             mock.patch.object(mcp, "_check_user_takeover"):
            # Must NOT match JSON metadata key "cache_request" or "mode"
            res_false = mcp._expect_condition(text_contains="cache_request", timeout_ms=200, poll_ms=80)
            self.assertEqual(res_false["status"], "unverified")
            # Must match actual extracted text
            res_true = mcp._expect_condition(text_contains="hello world", timeout_ms=200, poll_ms=80)
            self.assertEqual(res_true["status"], "confirmed")

    def test_launch_app_enforces_app_policy(self) -> None:
        import json
        out = mcp.handle_tool_call("desktop_launch_app", {"target": r"C:\Program Files\KeePassXC\keepassxc.exe"})
        payload = json.loads(out[0]["text"])
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "refused")
        self.assertIn("keepassxc.exe", payload["reason"].lower())

    def test_sanitize_screen_text_strips_bidi_and_unicode_tags(self) -> None:
        dirty = "Safe\u202eHidden\U000e0041\U000e0042Text"
        self.assertEqual(mcp._sanitize_screen_text(dirty), "SafeHiddenText")

    def test_send_inputs_flags_uipi_block_when_zero_sent(self) -> None:
        inp = mcp._mouse_event(mcp.MOUSEEVENTF_LEFTDOWN)
        with mock.patch.object(mcp.user32, "SendInput", return_value=0):
            sent = mcp._send_inputs([inp])
        self.assertEqual(sent, 0)
        self.assertTrue(mcp.STATE.last_send_input_blocked)

    def test_daemon_file_path_matches_between_server_and_cli(self) -> None:
        self.assertEqual(os.path.normcase(mcp._get_daemon_file_path()), os.path.normcase(wdesk.DAEMON_FILE))
        if os.environ.get("LOCALAPPDATA"):
            self.assertIn("wdesk", mcp._get_daemon_file_path().lower())

    def test_ocr_snapshot_supports_negative_secondary_monitor_coords(self) -> None:
        from PIL import Image
        fake_active = {"hwnd": 456, "title": "LeftMon", "process": "app.exe", "rect": [-1800, 100, -200, 900]}
        captured_bboxes = []

        def fake_grab(bbox=None, all_screens=False):
            captured_bboxes.append((bbox, all_screens))
            return Image.new("RGB", (100, 50), color=(255, 255, 255))

        with mock.patch.object(mcp, "_get_active_window_info", return_value=fake_active), \
             mock.patch.object(mcp, "_get_monitor_rect_for_hwnd", return_value=(-1920, 0, 1920, 1080)), \
             mock.patch.object(mcp, "_get_virtual_desktop_rect", return_value=(-1920, 0, 2560, 1440)), \
             mock.patch.object(mcp.ImageGrab, "grab", side_effect=fake_grab), \
             mock.patch.object(mcp.OCR, "recognize", return_value={"ok": True, "lang": "en-US", "count": 0, "lines": []}):
            mcp._build_ocr_snapshot(active_window_only=True, mutate_state=False)

        self.assertEqual(len(captured_bboxes), 1)
        bbox, all_screens = captured_bboxes[0]
        self.assertTrue(all_screens)
        self.assertEqual(bbox, (-1800, 100, -200, 900))


if __name__ == "__main__":
    unittest.main()
