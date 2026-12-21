import json
import os
import subprocess
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_SCRIPT = os.path.join(REPO_ROOT, "server", "windows_desktop_mcp.py")


class WdeskV62Tests(unittest.TestCase):
    def test_lean_mcp_profile_exposes_6_tools_and_shrinks_schema(self) -> None:
        req = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n"

        def _query(profile: str) -> tuple[list[str], int]:
            env = os.environ.copy()
            env["WINDOWS_DESKTOP_MCP_PROFILE"] = profile
            proc = subprocess.Popen(
                [sys.executable, "-u", SERVER_SCRIPT],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                env=env,
            )
            assert proc.stdin and proc.stdout
            try:
                proc.stdin.write(req)
                proc.stdin.flush()
                proc.stdin.close()
                raw = proc.stdout.readline().strip()
            finally:
                proc.stdout.close()
                if proc.stderr:
                    proc.stderr.close()
                proc.wait(timeout=5)
            data = json.loads(raw)
            names = [t["name"] for t in data["result"]["tools"]]
            return names, len(raw)

        lean_names, lean_bytes = _query("lean")
        full_names, full_bytes = _query("full")

        self.assertEqual(len(lean_names), 6)
        self.assertEqual(len(full_names), 20)
        for core in ("desktop_batch", "desktop_observe", "desktop_annotate", "desktop_confirm", "desktop_list_windows", "desktop_overlay"):
            self.assertIn(core, lean_names)
        # Lean profile must significantly cut MCP tool schema size
        self.assertLess(lean_bytes, int(full_bytes * 0.65))

    def test_prompt_injection_guard_present_in_skill_rules_and_agent(self) -> None:
        files = [
            os.path.join(REPO_ROOT, "skills", "windows-desktop", "SKILL.md"),
            os.path.join(REPO_ROOT, "rules", "AGENTS.md"),
            os.path.join(REPO_ROOT, "agents", "desktop.md"),
        ]
        for path in files:
            with open(path, "r", encoding="utf-8") as f:
                txt = f.read().lower()
            self.assertIn("untrusted", txt, f"Missing untrusted-screen rule in {path}")
            self.assertIn("desktop_confirm", txt, f"Missing desktop_confirm rule in {path}")


if __name__ == "__main__":
    unittest.main()
