import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from PIL import Image

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_DIR = os.path.join(REPO_ROOT, "server")
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

import windows_desktop_mcp as mcp  # noqa: E402


class WdeskV64CompetitorUpgradesTests(unittest.TestCase):
    def setUp(self) -> None:
        mcp.STATE.uia_cache.clear()
        mcp.STATE.last_post_snap_sig = ""
        mcp.STATE.no_change_streak = 0

    def test_release_stuck_modifiers_only_releases_held_keys(self) -> None:
        sent = []
        # Simulate only VK_LCONTROL (0xA2) and VK_LSHIFT (0xA0) held down
        def fake_state(vk: int) -> int:
            return 0x8000 if vk in (0xA2, 0xA0) else 0

        with mock.patch.object(mcp.user32, "GetAsyncKeyState", side_effect=fake_state), \
             mock.patch.object(mcp, "_send_inputs", side_effect=lambda evs: sent.extend(evs)):
            released = mcp._release_stuck_modifiers()
        self.assertEqual(released, [0xA2, 0xA0])
        self.assertEqual(len(sent), 2)

    def test_set_window_state_calls_show_window_and_checks_policy(self) -> None:
        with mock.patch.object(mcp, "_get_window_process", return_value="notepad.exe"), \
             mock.patch.object(mcp, "_get_window_title", return_value="Untitled - Notepad"), \
             mock.patch.object(mcp.POLICY, "check_input_allowed", return_value=(True, "")), \
             mock.patch.object(mcp.user32, "ShowWindow") as m_sw:
            res = mcp._set_window_state("maximize", hwnd=12345)
        m_sw.assert_called_once_with(12345, 3)
        self.assertEqual(res["op"], "maximize")

        with mock.patch.object(mcp, "_get_window_process", return_value="keepassxc.exe"), \
             mock.patch.object(mcp, "_get_window_title", return_value="KeePassXC"), \
             mock.patch.object(mcp.POLICY, "check_input_allowed", return_value=(False, "blocked")):
            with self.assertRaises(mcp.PolicyRefusedError):
                mcp._set_window_state("minimize", hwnd=99999)

    def test_uia_snapshot_uses_unchanged_cache_and_invalidates(self) -> None:
        fake_uia = {
            "mode": "cache",
            "content_count": 6,
            "nodes": [
                {"name": "OK", "type": "Button", "value": "", "is_password": False, "rect": [10, 10, 80, 40], "center": [45, 25]},
                {"name": "Cancel", "type": "Button", "value": "", "is_password": False, "rect": [90, 10, 160, 40], "center": [125, 25]},
            ],
        }
        sig = (42, 0, 0, 800, 600, "Demo", "", 40, 123456)
        with mock.patch.object(mcp.UIA, "query", return_value=fake_uia) as m_uia, \
             mock.patch.object(mcp, "_is_self_host_hwnd", return_value=False), \
             mock.patch.object(mcp, "_window_uia_signature", return_value=sig), \
             mock.patch.object(mcp, "_get_active_window_info", return_value={"hwnd": 42, "title": "Demo", "process": "app.exe"}), \
             mock.patch.object(mcp, "_get_monitor_rect_for_hwnd", return_value=(0, 0, 1920, 1080)), \
             mock.patch.object(mcp, "_get_cursor_pos", return_value=(100, 100)):
            first = mcp._build_uia_snapshot(hwnd=42, max_elements=40)
            second = mcp._build_uia_snapshot(hwnd=42, max_elements=40)
            self.assertEqual(m_uia.call_count, 1)
            self.assertEqual(first["uia_mode"], "cache")
            self.assertEqual(second["uia_mode"], "unchanged_cache")
            self.assertGreater(second["snapshot_id"], first["snapshot_id"])

            mcp.STATE.invalidate_uia_cache(42)
            third = mcp._build_uia_snapshot(hwnd=42, max_elements=40)
            self.assertEqual(m_uia.call_count, 2)
            self.assertEqual(third["uia_mode"], "cache")

    def test_no_change_loop_circuit_breaker(self) -> None:
        fake_snap = {
            "snapshot_id": 1,
            "uia_mode": "cache",
            "active_window": {"hwnd": 77, "title": "App", "process": "app.exe"},
            "elements_count": 5,
            "content_count": 5,
            "elements": ['[1] Button "Submit" (100,100)'],
        }
        with mock.patch.object(mcp, "_enforce_input_policy", return_value={"hwnd": 77, "title": "App", "process": "app.exe"}), \
             mock.patch.object(mcp, "_get_active_window_info", return_value={"hwnd": 77, "title": "App", "process": "app.exe"}), \
             mock.patch.object(mcp, "_check_user_takeover"), \
             mock.patch.object(mcp, "_do_click", return_value={"op": "click"}), \
             mock.patch.object(mcp, "_build_uia_snapshot", return_value=fake_snap), \
             mock.patch.object(mcp.OVERLAY, "show"), \
             mock.patch.object(mcp.OVERLAY, "hide"), \
             mock.patch.object(mcp.RAWINPUT, "ensure_started"), \
             mock.patch.object(mcp.RAWINPUT, "reset_window"):
            # Call 1 sets baseline (streak=0), Calls 2 & 3 -> 1,2, Call 4 -> streak=3 triggers loop_warning
            payloads = []
            for _ in range(4):
                out = mcp.handle_tool_call("desktop_batch", {
                    "actions": [{"op": "click", "x": 100, "y": 100}],
                    "delay_ms": 0,
                    "return_mode": "uia",
                    "keep_overlay": False,
                })
                payloads.append(json.loads(out[0]["text"]))
        self.assertNotIn("loop_warning", payloads[0])
        self.assertTrue(payloads[3].get("loop_warning"))
        self.assertEqual(payloads[3].get("no_change_streak"), 3)

    def test_opt_in_redacted_audit_log(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log_file = os.path.join(td, "audit.jsonl")
            with mock.patch.dict(os.environ, {"WINDOWS_DESKTOP_AUDIT_LOG": log_file}), \
                 mock.patch.object(mcp, "_handle_tool_call_unlocked", return_value=[{"type": "text", "text": "{}"}]):
                mcp.handle_tool_call("desktop_batch", {
                    "actions": [{"op": "type", "text": "SuperSecret123!"}],
                    "api_key": "sk-test-secret",
                })
            with open(log_file, "r", encoding="utf-8") as f:
                row = json.loads(f.readline())
            self.assertEqual(row["tool"], "desktop_batch")
            self.assertEqual(row["status"], "ok")
            self.assertIn("<redacted:", row["args"]["actions"][0]["text"])
            self.assertIn("<redacted:", row["args"]["api_key"])
            self.assertNotIn("SuperSecret123!", json.dumps(row))
            self.assertNotIn("sk-test-secret", json.dumps(row))

    def test_capture_screenshot_print_window_mode(self) -> None:
        dummy_img = Image.new("RGB", (640, 480), color=(20, 30, 40))
        with mock.patch.object(mcp, "_capture_window_printwindow", return_value=(dummy_img, (100, 100, 640, 480))), \
             mock.patch.object(mcp, "_get_cursor_pos", return_value=(200, 200)), \
             mock.patch.object(mcp, "_get_active_window_info", return_value={"hwnd": 1, "title": "Other", "process": "x.exe"}):
            meta, b64 = mcp._capture_screenshot(window_hwnd=555, max_width=640)
        self.assertEqual(meta["capture_mode"], "print_window")
        self.assertEqual(meta["window_hwnd"], 555)
        self.assertTrue(len(b64) > 100)

    def test_batch_schema_includes_window_state_and_menu_path(self) -> None:
        batch_tool = next(t for t in mcp.TOOLS if t["name"] == "desktop_batch")
        ops = set(batch_tool["inputSchema"]["properties"]["actions"]["items"]["properties"]["op"]["enum"])
        for expected in ("minimize", "maximize", "restore", "click_menu_path"):
            self.assertIn(expected, ops)


if __name__ == "__main__":
    unittest.main()
