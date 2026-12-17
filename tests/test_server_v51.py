import json
import os
import subprocess
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))
import windows_desktop_mcp as mcp


class DesktopMcpV51Tests(unittest.TestCase):
    def setUp(self):
        mcp.POLICY.reload_from_env()
        mcp.STATE.refs = {}
        mcp.STATE.snapshot_id = 0
        mcp.STATE.last_agent_cursor = None
        mcp.STATE.origin_x = 0
        mcp.STATE.origin_y = 0
        mcp.STATE.screen_w = 2560
        mcp.STATE.screen_h = 1440
        mcp.STATE.img_w = 1280
        mcp.STATE.img_h = 720

    def test_coordinate_spaces(self):
        self.assertEqual(mcp.STATE.to_screen_coords(640, 360, "image"), (1280, 720))
        self.assertEqual(mcp.STATE.to_screen_coords(500, 500, "normalized"), (1280, 720))
        self.assertEqual(mcp.STATE.to_screen_coords(1920, 1080, "screen"), (1920, 1080))
        self.assertEqual(mcp.STATE.to_image_coords(1280, 720), (640, 360))

    def test_bitblt_grab_and_sample_patch_live(self):
        img = mcp._bitblt_grab(0, 0, 64, 64)
        self.assertIsNotNone(img)
        assert img is not None
        self.assertEqual(img.size, (64, 64))
        patch = mcp._sample_patch(100, 100, radius=32)
        self.assertIsNotNone(patch)
        assert patch is not None
        self.assertEqual(len(patch), 64 * 64)

    def test_policy_enforced_on_drag_and_scroll(self):
        with mock.patch.object(
            mcp,
            "_get_active_window_info",
            return_value={"hwnd": 42, "title": "Windows Security", "process": "CredentialUIBroker.exe"},
        ), mock.patch.object(mcp.OVERLAY, "hide"):
            out_drag = mcp.handle_tool_call(
                "desktop_drag",
                {"start_x": 10, "start_y": 10, "end_x": 50, "end_y": 50},
            )
            p_drag = json.loads(out_drag[0]["text"])
            self.assertFalse(p_drag["ok"])
            self.assertEqual(p_drag["status"], "refused")

            out_scroll = mcp.handle_tool_call("desktop_scroll", {"clicks": -3})
            p_scroll = json.loads(out_scroll[0]["text"])
            self.assertFalse(p_scroll["ok"])
            self.assertEqual(p_scroll["status"], "refused")

    def test_instant_esc_abort_in_type_scroll_drag_and_wait_idle(self):
        with mock.patch.object(mcp, "_is_escape_pressed", return_value=True):
            with self.assertRaises(mcp.UserAbortError):
                mcp._do_type("hello world", interval_ms=0)
            with self.assertRaises(mcp.UserAbortError):
                mcp._do_scroll(-3)
            with self.assertRaises(mcp.UserAbortError):
                mcp._wait_idle(timeout_ms=500)
            with self.assertRaises(mcp.UserAbortError):
                mcp._wait_for_window("Notepad", timeout_ms=500)

        # Mid-drag Esc abort must still release the mouse button in finally
        sent_flags: list[int] = []

        def record_inputs(inputs):
            for inp in inputs:
                if inp.type == mcp.INPUT_MOUSE:
                    sent_flags.append(inp.mi.dwFlags)

        esc_calls = [False, True]  # Allow glide start, abort on first drag step
        with mock.patch.object(mcp, "_is_escape_pressed", side_effect=esc_calls), \
             mock.patch.object(mcp, "_glide_cursor"), \
             mock.patch.object(mcp, "_send_inputs", side_effect=record_inputs):
            with self.assertRaises(mcp.UserAbortError):
                mcp._do_drag(10, 10, 100, 100, duration_ms=100)
        self.assertIn(mcp.MOUSEEVENTF_LEFTDOWN, sent_flags)
        self.assertIn(mcp.MOUSEEVENTF_LEFTUP, sent_flags)

    def test_desktop_annotate_by_ref_rect_circle_text_and_clear(self):
        mcp.STATE.refs = {
            1: {
                "ref": 1,
                "name": "Proxy settings",
                "center_screen": [800, 400],
                "rect_screen": [720, 380, 880, 420],
            }
        }
        with mock.patch.object(mcp.OVERLAY, "show") as m_show, \
             mock.patch.object(mcp.OVERLAY, "annotate_rect") as m_rect, \
             mock.patch.object(mcp.OVERLAY, "annotate_circle") as m_circle, \
             mock.patch.object(mcp.OVERLAY, "clear_annotations") as m_clear:

            # Highlight by ref
            out = mcp.handle_tool_call("desktop_annotate", {"ref": 1, "label": "Click here", "color": "cyan"})
            p = json.loads(out[0]["text"])
            self.assertTrue(p["ok"])
            self.assertEqual(p["source"], "ref")
            self.assertEqual(p["color"], "cyan")
            m_show.assert_called()
            m_rect.assert_called_once()

            # Circle by image coordinates
            out_c = mcp.handle_tool_call(
                "desktop_annotate",
                {"action": "circle", "x": 100, "y": 100, "radius": 40, "label": "Look"},
            )
            pc = json.loads(out_c[0]["text"])
            self.assertTrue(pc["ok"])
            self.assertEqual(pc["action"], "circle")
            self.assertEqual(pc["center_screen"], [200, 200])
            m_circle.assert_called_once()

            # Clear annotations
            out_clr = mcp.handle_tool_call("desktop_annotate", {"action": "clear"})
            self.assertTrue(json.loads(out_clr[0]["text"])["ok"])
            m_clear.assert_called_once()

            # Unknown ref raises ValueError
            with self.assertRaises(ValueError):
                mcp.handle_tool_call("desktop_annotate", {"ref": 999})

    def test_clipboard_retry_recovers_from_transient_lock(self):
        open_results = [0, 0, 1]
        with mock.patch.object(mcp.user32, "OpenClipboard", side_effect=open_results):
            self.assertTrue(mcp._open_clipboard_with_retry(attempts=4, delay_s=0.001))

    def test_mcp_stdio_jsonrpc_protocol(self):
        server_path = os.path.join(ROOT, "server", "windows_desktop_mcp.py")
        proc = subprocess.Popen(
            [sys.executable, "-u", server_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        assert proc.stdin is not None and proc.stdout is not None
        try:
            reqs = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
                {"jsonrpc": "2.0", "id": 2, "method": "ping", "params": {}},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}},
                {"jsonrpc": "2.0", "id": 4, "method": "nonexistent/method", "params": {}},
            ]
            for r in reqs:
                proc.stdin.write(json.dumps(r) + "\n")
            proc.stdin.write("{bad json\n")
            proc.stdin.flush()
            proc.stdin.close()

            responses = [json.loads(line) for line in proc.stdout if line.strip()]
            self.assertEqual(len(responses), 5)
            self.assertEqual(responses[0]["result"]["serverInfo"]["version"], "5.1.0")
            self.assertEqual(responses[1]["result"], {})
            tool_names = [t["name"] for t in responses[2]["result"]["tools"]]
            self.assertEqual(len(tool_names), 19)
            self.assertIn("desktop_annotate", tool_names)
            self.assertIn("desktop_ocr", tool_names)
            self.assertEqual(responses[3]["error"]["code"], -32601)
            self.assertEqual(responses[4]["error"]["code"], -32700)
        finally:
            try:
                proc.wait(timeout=3.0)
            except Exception:
                proc.terminate()
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()

    def test_overlay_ipc_annotations_and_clean_exit(self):
        overlay_path = os.path.join(ROOT, "server", "overlay.py")
        proc = subprocess.Popen(
            [sys.executable, "-u", overlay_path, "--no-border", "--timeout", "5"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        assert proc.stdin is not None
        try:
            proc.stdin.write("annotate_rect 100 100 220 140 1.0 amber Test Box\n")
            proc.stdin.write("annotate_circle 300 300 24 1.0 cyan Test Circle\n")
            proc.stdin.write("border on\n")
            proc.stdin.write("status Testing\n")
            proc.stdin.write("clear_annotations\n")
            proc.stdin.write("quit\n")
            proc.stdin.flush()
            proc.stdin.close()
            rc = proc.wait(timeout=4.0)
            stderr = proc.stderr.read() if proc.stderr else ""
            self.assertEqual(rc, 0, f"overlay.py exited with {rc}: {stderr}")
            self.assertEqual(stderr.strip(), "")
        finally:
            if proc.poll() is None:
                proc.terminate()
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()

    def test_install_ps1_copies_all_server_files(self):
        install_path = os.path.join(ROOT, "install.ps1")
        with open(install_path, "r", encoding="utf-8") as f:
            script = f.read()
        server_dir = os.path.join(ROOT, "server")
        for fname in os.listdir(server_dir):
            if fname.endswith((".py", ".ps1")):
                self.assertIn(fname, script, f"install.ps1 is missing server/{fname}")


if __name__ == "__main__":
    unittest.main()
