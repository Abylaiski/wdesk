import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))
import windows_desktop_mcp as mcp


class DesktopMcpV42Tests(unittest.TestCase):
    def setUp(self):
        mcp.POLICY.reload_from_env()
        mcp.STATE.refs = {}
        mcp.STATE.snapshot_id = 0
        mcp.STATE.last_agent_cursor = None

    def test_app_policy_blocks_protected_and_env_readonly_processes(self):
        ok, reason = mcp.POLICY.check_input_allowed("CredentialUIBroker.exe")
        self.assertFalse(ok)
        self.assertIn("protected", reason.lower())

        ok2, _ = mcp.POLICY.check_input_allowed("notepad.exe")
        self.assertTrue(ok2)

        with mock.patch.dict(os.environ, {"WINDOWS_DESKTOP_READONLY_PROCESSES": "notepad.exe, bankapp.exe"}):
            mcp.POLICY.reload_from_env()
            ok3, reason3 = mcp.POLICY.check_input_allowed("notepad.exe")
            self.assertFalse(ok3)
            self.assertIn("read-only", reason3.lower())

    def test_user_takeover_esc_and_mouse_delta(self):
        with mock.patch.object(mcp, "_is_escape_pressed", return_value=True):
            with self.assertRaises(mcp.UserAbortError):
                mcp._check_user_takeover((100, 100), check_mouse=True)

        with mock.patch.object(mcp, "_is_escape_pressed", return_value=False), \
             mock.patch.object(mcp.RAWINPUT, "physical_takeover_detected", return_value=False):
            with mock.patch.object(mcp, "_get_cursor_pos", return_value=(300, 300)):
                with self.assertRaises(mcp.UserAbortError):
                    mcp._check_user_takeover((100, 100), check_mouse=True)
            with mock.patch.object(mcp, "_get_cursor_pos", return_value=(110, 105)):
                mcp._check_user_takeover((100, 100), check_mouse=True)

    def test_batch_refuses_stale_snapshot_id(self):
        mcp.STATE.refs = {1: {"ref": 1, "name": "Save", "center_screen": [500, 500]}}
        mcp.STATE.snapshot_id = 5
        with mock.patch.object(mcp.OVERLAY, "show"), mock.patch.object(mcp.OVERLAY, "hide"), \
             mock.patch.object(mcp, "_is_escape_pressed", return_value=False), \
             mock.patch.object(mcp, "_get_active_window_info", return_value={"hwnd": 100, "title": "Editor", "process": "code.exe"}):
            out = mcp.handle_tool_call("desktop_batch", {
                "snapshot_id": 4,
                "actions": [{"op": "click_ref", "ref": 1}],
                "return_mode": "none",
            })
            payload = json.loads(out[0]["text"])
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["status"], "refused")
            self.assertIn("Stale snapshot_id", payload["reason"])

    def test_batch_halts_on_unexpected_popup_hwnd_change(self):
        win_seq = [
            {"hwnd": 100, "title": "App", "process": "app.exe"},             # initial expected_hwnd
            {"hwnd": 999, "title": "Security Alert", "process": "dialog.exe"},  # step 1 popup!
        ]
        with mock.patch.object(mcp.OVERLAY, "show"), mock.patch.object(mcp.OVERLAY, "hide"), \
             mock.patch.object(mcp, "_is_escape_pressed", return_value=False), \
             mock.patch.object(mcp, "_get_active_window_info", side_effect=win_seq):
            out = mcp.handle_tool_call("desktop_batch", {
                "halt_on_popup": True,
                "actions": [
                    {"op": "wait", "ms": 20},
                    {"op": "type", "text": "hello"},
                ],
                "return_mode": "none",
            })
            payload = json.loads(out[0]["text"])
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["status"], "halted_popup")
            self.assertEqual(payload["interrupting_window"]["hwnd"], 999)

    def test_expect_confirmed_and_unverified(self):
        with mock.patch.object(mcp.OVERLAY, "show"), mock.patch.object(mcp.OVERLAY, "hide"), \
             mock.patch.object(mcp.OVERLAY, "status"), \
             mock.patch.object(mcp, "_is_escape_pressed", return_value=False), \
             mock.patch.object(mcp, "_get_active_window_info", return_value={"hwnd": 100, "title": "Settings - Network", "process": "SystemSettings.exe"}):
            out_ok = mcp.handle_tool_call("desktop_batch", {
                "actions": [{"op": "expect", "title_contains": "Network", "ms": 300}],
                "return_mode": "none",
            })
            p_ok = json.loads(out_ok[0]["text"])
            self.assertTrue(p_ok["ok"])
            self.assertEqual(p_ok["status"], "confirmed")

            out_fail = mcp.handle_tool_call("desktop_batch", {
                "actions": [{"op": "expect", "title_contains": "NonExistentWindow", "ms": 250}],
                "return_mode": "none",
            })
            p_fail = json.loads(out_fail[0]["text"])
            self.assertFalse(p_fail["ok"])
            self.assertEqual(p_fail["status"], "unverified")

    def test_live_windows_ocr_worker_reads_rendered_png(self):
        with tempfile.TemporaryDirectory() as tmp:
            img_path = os.path.join(tmp, "ocr_test.png")
            img = Image.new("RGB", (420, 120), color=(255, 255, 255))
            draw = ImageDraw.Draw(img)
            # Draw high-contrast large text using default or scaled bitmap
            draw.text((30, 40), "SUBMIT ORDER", fill=(0, 0, 0))
            img = img.resize((840, 240), Image.Resampling.NEAREST)
            img.save(img_path, format="PNG")

            res = mcp.OCR.recognize(img_path, origin_x=100, origin_y=200)
            self.assertTrue(res.get("ok"), f"OCR failed: {res}")
            joined = " ".join(ln.get("text", "") for ln in (res.get("lines") or [])).upper()
            self.assertIn("SUBMIT", joined)
            first = res["lines"][0]
            self.assertGreaterEqual(first["center"][0], 100)
            self.assertGreaterEqual(first["center"][1], 200)


if __name__ == "__main__":
    unittest.main()
