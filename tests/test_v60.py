import json
import os
import sys
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_DIR = os.path.join(REPO_ROOT, "server")
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

import windows_desktop_mcp as mcp  # noqa: E402


class DesktopMcpV60Tests(unittest.TestCase):
    def test_rawinput_physical_takeover_aborts(self) -> None:
        with mock.patch.object(mcp, "_is_escape_pressed", return_value=False), \
             mock.patch.object(mcp.RAWINPUT, "physical_takeover_detected", return_value=True):
            with self.assertRaises(mcp.UserAbortError) as ctx:
                mcp._check_user_takeover(expected_pos=(100, 100), check_mouse=True)
            self.assertIn("RAWINPUT", str(ctx.exception))

    def test_map_virtual_key_ex_us_qwerty_used(self) -> None:
        with mock.patch.object(mcp.user32, "MapVirtualKeyExW", return_value=0x2E) as m_ex:
            ev = mcp._key_vk_event(0x43, False)  # 'C'
        m_ex.assert_called_once()
        self.assertEqual(ev.ki.wScan, 0x2E)
        self.assertTrue(ev.ki.dwFlags & mcp.KEYEVENTF_SCANCODE)

    def test_active_window_info_includes_gui_thread_caret_and_menu(self) -> None:
        info = mcp._get_active_window_info()
        if info.get("hwnd"):
            self.assertIn("has_caret", info)
            self.assertIn("in_menu_mode", info)

    def test_delta_diff_uia_snapshot_returns_added_and_removed(self) -> None:
        fake_active = {"hwnd": 9991, "title": "App", "process": "app.exe", "rect": [0, 0, 800, 600]}
        first_tree = {
            "mode": "cache_request",
            "content_count": 6,
            "nodes": [
                {"type": "Button", "name": "Save", "value": "", "center": [100, 200], "rect": [80, 180, 120, 220]},
                {"type": "Button", "name": "Cancel", "value": "", "center": [200, 200], "rect": [180, 180, 220, 220]},
            ],
        }
        second_tree = {
            "mode": "cache_request",
            "content_count": 6,
            "nodes": [
                {"type": "Button", "name": "Save", "value": "", "center": [100, 200], "rect": [80, 180, 120, 220]},
                {"type": "Button", "name": "Confirm", "value": "", "center": [300, 200], "rect": [280, 180, 320, 220]},
            ],
        }
        mcp.STATE.prev_elements_by_hwnd.pop(9991, None)
        with mock.patch.object(mcp, "_get_active_window_info", return_value=fake_active), \
             mock.patch.object(mcp, "_get_monitor_rect_for_hwnd", return_value=(0, 0, 1920, 1080)), \
             mock.patch.object(mcp, "_get_cursor_pos", return_value=(10, 10)), \
             mock.patch.object(mcp.UIA, "query", side_effect=[first_tree, second_tree]):
            snap1 = mcp._build_uia_snapshot(hwnd=9991, diff_only=False)
            self.assertIn("elements", snap1)
            snap2 = mcp._build_uia_snapshot(hwnd=9991, diff_only=True)
            self.assertTrue(snap2.get("diff_mode"))
            self.assertEqual(snap2.get("unchanged_count"), 1)
            self.assertTrue(any("Confirm" in x for x in snap2.get("added", [])))
            self.assertTrue(any("Cancel" in x for x in snap2.get("removed", [])))

    def test_batch_dry_run_validates_without_clicking(self) -> None:
        mcp.STATE.refs = {
            1: {"ref": 1, "type": "Button", "name": "Seven", "center_screen": [500, 500], "rect_screen": [480, 480, 520, 520]}
        }
        snap = mcp.STATE.next_snapshot(100)
        with mock.patch.object(mcp, "_enforce_input_policy", return_value={"hwnd": 100, "process": "calc.exe", "title": "Calculator"}), \
             mock.patch.object(mcp, "_get_active_window_info", return_value={"hwnd": 100, "process": "calc.exe", "title": "Calculator"}), \
             mock.patch.object(mcp, "_do_click_screen") as m_click, \
             mock.patch.object(mcp.OVERLAY, "show"), \
             mock.patch.object(mcp.OVERLAY, "hide"):
            out = mcp.handle_tool_call("desktop_batch", {
                "actions": [{"op": "click_ref", "ref": 1}],
                "snapshot_id": snap,
                "dry_run": True,
                "return_mode": "none",
                "keep_overlay": False,
            })
        m_click.assert_not_called()
        payload = json.loads(out[0]["text"])
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["status"], "dry_run")
        self.assertEqual(payload["steps"][0]["target_name"], "Seven")

    def test_invoke_ref_zero_mouse_and_fallback(self) -> None:
        mcp.STATE.refs = {
            1: {"ref": 1, "type": "Button", "name": "OK", "center_screen": [300, 300], "rect_screen": [280, 280, 320, 320]}
        }
        snap = mcp.STATE.next_snapshot(200)
        with mock.patch.object(mcp, "_enforce_input_policy", return_value={"hwnd": 200, "process": "app.exe", "title": "App"}), \
             mock.patch.object(mcp, "_get_active_window_info", return_value={"hwnd": 200, "process": "app.exe", "title": "App"}), \
             mock.patch.object(mcp, "_check_user_takeover"), \
             mock.patch.object(mcp.RAWINPUT, "ensure_started"), \
             mock.patch.object(mcp.OVERLAY, "show"), \
             mock.patch.object(mcp.OVERLAY, "status"), \
             mock.patch.object(mcp.OVERLAY, "hide"), \
             mock.patch.object(mcp.UIA, "query", return_value={"ok": True, "pattern": "invoke", "element": "OK"}), \
             mock.patch.object(mcp, "_do_click_screen") as m_click:
            out = mcp.handle_tool_call("desktop_batch", {
                "actions": [{"op": "invoke_ref", "ref": 1}],
                "snapshot_id": snap,
                "return_mode": "none",
                "keep_overlay": False,
            })
        m_click.assert_not_called()
        payload = json.loads(out[0]["text"])
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["steps"][0]["zero_mouse"])

    def test_desktop_confirm_non_mcp_gate(self) -> None:
        with mock.patch.object(mcp.OVERLAY, "hide"), \
             mock.patch.object(mcp.user32, "MessageBoxW", return_value=mcp.IDYES):
            out = mcp.handle_tool_call("desktop_confirm", {"message": "Delete temp files?"})
        payload = json.loads(out[0]["text"])
        self.assertTrue(payload["approved"])
        self.assertEqual(payload["decision"], "yes")
        self.assertTrue(payload["non_mcp_gate"])


if __name__ == "__main__":
    unittest.main()
