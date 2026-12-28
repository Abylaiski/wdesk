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

    def test_do_type_uses_safe_interval_default(self) -> None:
        sig = inspect.signature(mcp._do_type)
        # 16ms = 1 frame @ 60Hz, prevents Win11 WinUI 3 VK_PACKET coalescing under timeBeginPeriod(1)
        self.assertGreaterEqual(sig.parameters["interval_ms"].default, 12)
        self.assertLessEqual(sig.parameters["interval_ms"].default, 18)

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

    def test_self_host_hwnd_skips_uia_and_marks_host_self_excluded(self) -> None:
        with mock.patch.object(mcp, "_is_self_host_hwnd", return_value=True), \
             mock.patch.object(mcp.UIA, "query") as m_uia, \
             mock.patch.object(mcp, "_get_active_window_info", return_value={"hwnd": 999, "title": "Cursor", "process": "Cursor.exe"}), \
             mock.patch.object(mcp, "_get_monitor_rect_for_hwnd", return_value=(0, 0, 1920, 1080)), \
             mock.patch.object(mcp, "_get_cursor_pos", return_value=(100, 100)):
            snap = mcp._build_uia_snapshot(hwnd=999, max_elements=40)
        m_uia.assert_not_called()
        self.assertEqual(snap["uia_mode"], "host_self_excluded")
        self.assertEqual(snap["elements_count"], 0)

    def test_observe_desktop_zoom_region_uses_zoom_ocr_and_crops(self) -> None:
        fake_ocr = {"snapshot_id": 77, "elements_count": 1, "elements": ['[1] OcrText "Save" (50,20)']}
        fake_meta = {"screen_size": [400, 200], "image_size": [400, 200]}
        with mock.patch.object(mcp, "_build_ocr_snapshot", return_value=fake_ocr) as m_ocr, \
             mock.patch.object(mcp, "_capture_screenshot", return_value=(dict(fake_meta), "ZmFrZQ==")) as m_cap:
            meta, b64 = mcp._observe_desktop(zoom_region=[100, 100, 500, 300], coord_space="screen")
        self.assertEqual(b64, "ZmFrZQ==")
        self.assertEqual(meta["perception"], "zoom_ocr")
        self.assertEqual(meta["zoom_region_screen"], [100, 100, 500, 300])
        m_ocr.assert_called_once()
        m_cap.assert_called_once()

    def test_uia_worker_merge_adjacent_text_runs_ps1(self) -> None:
        import subprocess, json
        uia_ps1 = os.path.join(REPO_ROOT, "server", "uia_worker.ps1")
        with open(uia_ps1, "r", encoding="utf-8") as f:
            src = f.read()
        start = src.index("function Merge-AdjacentTextRuns")
        end = src.index("function Get-UiaNodes")
        fn_src = src[start:end]
        script = fn_src + r"""
$nodes = New-Object System.Collections.Generic.List[object]
$nodes.Add([PSCustomObject]@{ type='Text'; name='Hello'; value=''; is_password=$false; rect=@(10,10,50,28); center=@(30,19) })
$nodes.Add([PSCustomObject]@{ type='Text'; name='World'; value=''; is_password=$false; rect=@(56,10,100,28); center=@(78,19) })
$nodes.Add([PSCustomObject]@{ type='Button'; name='OK'; value=''; is_password=$false; rect=@(105,10,140,28); center=@(122,19) })
$out = Merge-AdjacentTextRuns -Nodes $nodes
$out | ConvertTo-Json -Compress
"""
        r = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", script],
            capture_output=True, text=True, encoding="utf-8", timeout=10
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout.strip())
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["name"], "Hello World")
        self.assertEqual(data[0]["rect"], [10, 10, 100, 28])
        self.assertEqual(data[1]["type"], "Button")


if __name__ == "__main__":
    unittest.main()
