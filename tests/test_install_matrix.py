import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALL_CMD = os.path.join(REPO_ROOT, "install.cmd")
WDESK_CMD = os.path.join(REPO_ROOT, "wdesk.cmd")
SERVER_PY = os.path.join(REPO_ROOT, "server", "windows_desktop_mcp.py")


class WdeskInstallMatrixSimulationTests(unittest.TestCase):
    def test_mcp_initialize_returns_portable_instructions(self) -> None:
        """MCP initialize response must expose instructions so any MCP client behaves like Antigravity."""
        req = json.dumps({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "clientInfo": {"name": "test"}},
        }) + "\n"
        r = subprocess.run(
            [sys.executable, "-u", SERVER_PY],
            input=req,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        resp = json.loads(r.stdout.strip().splitlines()[0])
        instr = resp["result"].get("instructions", "")
        self.assertIn("desktop_batch", instr)
        self.assertIn("desktop_annotate", instr)
        self.assertIn("desktop_confirm", instr)
        self.assertIn("aborted_by_user", instr)

    def test_microsoft_store_python_stub_on_path_is_skipped_by_install_and_wdesk_cmd(self) -> None:
        """Simulate a Windows machine where 'python' on PATH is the Microsoft Store stub."""
        with tempfile.TemporaryDirectory() as td:
            fake_store_dir = os.path.join(td, "Microsoft", "WindowsApps")
            os.makedirs(fake_store_dir, exist_ok=True)
            stub_path = os.path.join(fake_store_dir, "python.exe")
            with open(stub_path, "wb") as f:
                f.write(b"MZ")

            env = os.environ.copy()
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

    def test_universal_auto_install_all_clients_idempotent_cyrillic_home(self) -> None:
        """Auto-detect & install into Antigravity, Claude Code, Claude Desktop, Codex, Cursor, OpenCode, Windsurf."""
        with tempfile.TemporaryDirectory() as td:
            fake_home = os.path.join(td, "Иван Петров Test")
            fake_appdata = os.path.join(fake_home, "AppData", "Roaming")
            fake_local = os.path.join(fake_home, "AppData", "Local")

            # Seed existing client directories & configs (including BOM JSON & existing TOML sections)
            os.makedirs(os.path.join(fake_home, ".gemini"), exist_ok=True)
            os.makedirs(os.path.join(fake_home, ".claude"), exist_ok=True)
            os.makedirs(os.path.join(fake_appdata, "Claude"), exist_ok=True)
            os.makedirs(os.path.join(fake_home, ".codex"), exist_ok=True)
            os.makedirs(os.path.join(fake_home, ".cursor"), exist_ok=True)
            os.makedirs(os.path.join(fake_home, ".config", "opencode"), exist_ok=True)
            os.makedirs(os.path.join(fake_home, ".codeium", "windsurf"), exist_ok=True)

            claude_cfg = os.path.join(fake_appdata, "Claude", "claude_desktop_config.json")
            with open(claude_cfg, "wb") as f:
                f.write(b"\xef\xbb\xbf" + json.dumps({"mcpServers": {"existing-mcp": {"command": "node"}}}).encode("utf-8"))

            codex_cfg = os.path.join(fake_home, ".codex", "config.toml")
            with open(codex_cfg, "w", encoding="utf-8") as f:
                f.write('[desktop]\ntheme = "dark"\n\n[mcp_servers.other]\ncommand = "node"\n')

            opencode_cfg = os.path.join(fake_home, ".config", "opencode", "opencode.json")
            with open(opencode_cfg, "w", encoding="utf-8") as f:
                json.dump({"model": "anthropic/claude-sonnet-4"}, f)

            env = os.environ.copy()
            env["USERPROFILE"] = fake_home
            env["APPDATA"] = fake_appdata
            env["LOCALAPPDATA"] = fake_local

            # Run twice to verify full idempotency (especially TOML upsert)
            for run_idx in range(2):
                r = subprocess.run(
                    ["cmd.exe", "/c", INSTALL_CMD, "-Client", "auto", "-NoPath"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=env,
                    timeout=45,
                )
                self.assertEqual(r.returncode, 0, f"Run {run_idx + 1} failed: {r.stderr}\n{r.stdout}")

            # 1) Stable local runtime + no duplicate ~/.agents/skills copy when Antigravity is present
            runtime_srv = os.path.join(fake_local, "wdesk", "server", "windows_desktop_mcp.py")
            self.assertTrue(os.path.isfile(runtime_srv))
            self.assertFalse(os.path.exists(os.path.join(fake_home, ".agents", "skills", "windows-desktop")))

            # 2) Antigravity
            ag_cfg = os.path.join(fake_home, ".gemini", "config", "plugins", "windows-desktop", "mcp_config.json")
            with open(ag_cfg, "rb") as f:
                ag_bytes = f.read()
            self.assertFalse(ag_bytes.startswith(b"\xef\xbb\xbf"))
            ag_data = json.loads(ag_bytes.decode("utf-8"))
            self.assertEqual(ag_data["mcpServers"]["windows-desktop-mcp"]["env"]["WINDOWS_DESKTOP_MCP_PROFILE"], "lean")

            # 3) Claude Desktop (BOM stripped, existing server preserved, points to stable runtime)
            with open(claude_cfg, "rb") as f:
                cl_bytes = f.read()
            self.assertFalse(cl_bytes.startswith(b"\xef\xbb\xbf"))
            cl_data = json.loads(cl_bytes.decode("utf-8"))
            self.assertIn("existing-mcp", cl_data["mcpServers"])
            self.assertEqual(cl_data["mcpServers"]["windows-desktop-mcp"]["args"][1], runtime_srv)

            # 4) Claude Code (MCP + Skill + portable subagent without Antigravity-only inheritMcp)
            with open(os.path.join(fake_home, ".claude.json"), "r", encoding="utf-8") as f:
                cc_data = json.load(f)
            self.assertEqual(cc_data["mcpServers"]["windows-desktop-mcp"]["args"][1], runtime_srv)
            self.assertTrue(os.path.isfile(os.path.join(fake_home, ".claude", "skills", "windows-desktop", "SKILL.md")))
            with open(os.path.join(fake_home, ".claude", "agents", "desktop.md"), "r", encoding="utf-8") as f:
                cc_agent = f.read()
            self.assertNotIn("inheritMcp:", cc_agent)

            # 5) Codex (TOML preserved, single [mcp_servers.wdesk] block after 2 runs, skill installed)
            with open(codex_cfg, "r", encoding="utf-8") as f:
                codex_raw = f.read()
            self.assertIn('[mcp_servers.other]', codex_raw)
            self.assertEqual(codex_raw.count("[mcp_servers.wdesk]"), 1)
            self.assertEqual(codex_raw.count("[mcp_servers.wdesk.env]"), 1)
            self.assertIn('WINDOWS_DESKTOP_MCP_PROFILE = "lean"', codex_raw)
            self.assertTrue(os.path.isfile(os.path.join(fake_home, ".codex", "skills", "windows-desktop", "SKILL.md")))

            # 6) Cursor (MCP + Skill + Agent)
            with open(os.path.join(fake_home, ".cursor", "mcp.json"), "r", encoding="utf-8") as f:
                cur_data = json.load(f)
            self.assertEqual(cur_data["mcpServers"]["windows-desktop-mcp"]["args"][1], runtime_srv)
            self.assertTrue(os.path.isfile(os.path.join(fake_home, ".cursor", "skills", "windows-desktop", "SKILL.md")))
            self.assertTrue(os.path.isfile(os.path.join(fake_home, ".cursor", "agents", "desktop.md")))

            # 7) OpenCode (preserves model, adds mcp.wdesk with type=local, skill installed)
            with open(opencode_cfg, "r", encoding="utf-8") as f:
                oc_data = json.load(f)
            self.assertEqual(oc_data["model"], "anthropic/claude-sonnet-4")
            self.assertEqual(oc_data["mcp"]["wdesk"]["type"], "local")
            self.assertEqual(oc_data["mcp"]["wdesk"]["command"][2], runtime_srv)
            self.assertTrue(oc_data["mcp"]["wdesk"]["enabled"])
            self.assertTrue(os.path.isfile(os.path.join(fake_home, ".config", "opencode", "skills", "windows-desktop", "SKILL.md")))

            # 8) Windsurf
            with open(os.path.join(fake_home, ".codeium", "windsurf", "mcp_config.json"), "r", encoding="utf-8") as f:
                ws_data = json.load(f)
            self.assertEqual(ws_data["mcpServers"]["windows-desktop-mcp"]["args"][1], runtime_srv)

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
