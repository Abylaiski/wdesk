import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALL_CMD = os.path.join(REPO_ROOT, "install.cmd")
WDESK_CMD = os.path.join(REPO_ROOT, "wdesk.cmd")


class WdeskInstallMatrixSimulationTests(unittest.TestCase):
    def test_microsoft_store_python_stub_on_path_is_skipped_by_install_and_wdesk_cmd(self) -> None:
        """Simulate a Windows machine where 'python' on PATH is the Microsoft Store stub."""
        with tempfile.TemporaryDirectory() as td:
            fake_store_dir = os.path.join(td, "Microsoft", "WindowsApps")
            os.makedirs(fake_store_dir, exist_ok=True)
            # Create a dummy python.exe stub inside Microsoft\WindowsApps
            stub_path = os.path.join(fake_store_dir, "python.exe")
            with open(stub_path, "wb") as f:
                f.write(b"MZ")

            env = os.environ.copy()
            # Put fake WindowsApps stub first and strip real Python dirs from PATH
            py_dir = os.path.dirname(sys.executable).lower()
            filtered_path = [
                p for p in env.get("PATH", "").split(os.pathsep)
                if p and p.lower() != py_dir
            ]
            env["PATH"] = os.pathsep.join([fake_store_dir] + filtered_path)

            # 1) install.cmd -Client print must skip WindowsApps stub and resolve real python.exe
            r1 = subprocess.run(
                ["cmd.exe", "/c", INSTALL_CMD, "-Client", "print"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=20,
            )
            self.assertEqual(r1.returncode, 0, f"install.cmd failed under Store stub simulation: {r1.stderr}\n{r1.stdout}")
            data = json.loads(r1.stdout)
            cmd = data["mcpServers"]["windows-desktop-mcp"]["command"]
            self.assertNotIn("windowsapps", cmd.lower())
            self.assertTrue(os.path.isfile(cmd), f"Resolved command is not a real file: {cmd}")
            self.assertEqual(data["mcpServers"]["windows-desktop-mcp"]["env"]["WINDOWS_DESKTOP_MCP_PROFILE"], "lean")

            # 2) wdesk.cmd --help must also skip WindowsApps stub and succeed
            r2 = subprocess.run(
                ["cmd.exe", "/c", WDESK_CMD, "--help"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=20,
            )
            self.assertEqual(r2.returncode, 0, f"wdesk.cmd failed under Store stub simulation: {r2.stderr}\n{r2.stdout}")
            self.assertIn("wdesk", r2.stdout.lower())

    def test_install_cmd_codex_and_cursor_outputs(self) -> None:
        r_codex = subprocess.run(
            ["cmd.exe", "/c", INSTALL_CMD, "-Client", "codex"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(r_codex.returncode, 0, r_codex.stderr)
        self.assertIn("codex mcp add wdesk", r_codex.stdout)
        self.assertIn("[mcp_servers.wdesk]", r_codex.stdout)
        self.assertIn("WINDOWS_DESKTOP_MCP_PROFILE", r_codex.stdout)

        r_cursor = subprocess.run(
            ["cmd.exe", "/c", INSTALL_CMD, "-Client", "cursor"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(r_cursor.returncode, 0, r_cursor.stderr)
        parsed = json.loads(r_cursor.stdout)
        self.assertIn("windows-desktop-mcp", parsed["mcpServers"])

    def test_install_cmd_with_spaces_and_cyrillic_userprofile_and_bom_claude_config(self) -> None:
        """Simulate Cyrillic + spaces in USERPROFILE/APPDATA and existing BOM-prefixed Claude config."""
        with tempfile.TemporaryDirectory() as td:
            fake_home = os.path.join(td, "Иван Петров Test")
            fake_appdata = os.path.join(fake_home, "AppData", "Roaming")
            claude_dir = os.path.join(fake_appdata, "Claude")
            os.makedirs(claude_dir, exist_ok=True)
            claude_cfg = os.path.join(claude_dir, "claude_desktop_config.json")
            # Write existing config WITH UTF-8 BOM
            with open(claude_cfg, "wb") as f:
                f.write(b"\xef\xbb\xbf" + json.dumps({"mcpServers": {"existing-mcp": {"command": "node"}}}).encode("utf-8"))

            env = os.environ.copy()
            env["USERPROFILE"] = fake_home
            env["APPDATA"] = fake_appdata

            # Antigravity install into Cyrillic + spaces home
            r_ag = subprocess.run(
                ["cmd.exe", "/c", INSTALL_CMD, "-Client", "antigravity"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=30,
            )
            self.assertEqual(r_ag.returncode, 0, f"Antigravity install failed: {r_ag.stderr}\n{r_ag.stdout}")
            mcp_cfg_path = os.path.join(fake_home, ".gemini", "config", "plugins", "windows-desktop", "mcp_config.json")
            self.assertTrue(os.path.isfile(mcp_cfg_path))
            raw_bytes = open(mcp_cfg_path, "rb").read()
            self.assertFalse(raw_bytes.startswith(b"\xef\xbb\xbf"), "mcp_config.json must not have UTF-8 BOM")
            mcp_cfg = json.loads(raw_bytes.decode("utf-8"))
            srv = mcp_cfg["mcpServers"]["windows-desktop-mcp"]
            self.assertTrue(os.path.isfile(srv["command"]))
            self.assertEqual(srv["env"]["WINDOWS_DESKTOP_MCP_PROFILE"], "lean")

            # Claude Desktop merge preserving existing server & removing BOM
            r_cl = subprocess.run(
                ["cmd.exe", "/c", INSTALL_CMD, "-Client", "claude"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=30,
            )
            self.assertEqual(r_cl.returncode, 0, f"Claude install failed: {r_cl.stderr}\n{r_cl.stdout}")
            cl_bytes = open(claude_cfg, "rb").read()
            self.assertFalse(cl_bytes.startswith(b"\xef\xbb\xbf"), "claude_desktop_config.json must not have UTF-8 BOM")
            cl_data = json.loads(cl_bytes.decode("utf-8"))
            self.assertIn("existing-mcp", cl_data["mcpServers"])
            self.assertIn("windows-desktop-mcp", cl_data["mcpServers"])
            self.assertTrue(os.path.isfile(cl_data["mcpServers"]["windows-desktop-mcp"]["command"]))

    def test_stale_daemon_file_is_handled_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            wdesk_dir = os.path.join(td, "wdesk")
            os.makedirs(wdesk_dir, exist_ok=True)
            with open(os.path.join(wdesk_dir, "daemon.json"), "w", encoding="utf-8") as f:
                json.dump({"host": "127.0.0.1", "port": 1, "token": "dead", "pid": 999999}, f)
            env = os.environ.copy()
            env["LOCALAPPDATA"] = td
            r = subprocess.run(
                ["cmd.exe", "/c", WDESK_CMD, "daemon", "status"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                timeout=15,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            out = json.loads(r.stdout.strip())
            self.assertFalse(out["running"])
            self.assertTrue(out.get("stale_file"))


if __name__ == "__main__":
    unittest.main()
