import json
import os
import socket
import subprocess
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WDESK = os.path.join(REPO_ROOT, "cli", "wdesk.py")


class WdeskCliV52Tests(unittest.TestCase):
    def _run_wdesk(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "cp1252"
        env["PYTHONUTF8"] = "0"
        return subprocess.run(
            [sys.executable, "-u", WDESK, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            env=env,
        )

    def tearDown(self) -> None:
        try:
            self._run_wdesk("daemon", "stop")
        except Exception:
            pass

    def test_daemon_autostart_windows_auth_and_stop(self) -> None:
        # 1. Auto-starts warm daemon and lists windows
        r1 = self._run_wdesk("windows")
        self.assertEqual(r1.returncode, 0, msg=r1.stderr)
        data = json.loads(r1.stdout)
        self.assertIn("count", data)
        self.assertIn("windows", data)

        # 2. Daemon status reports running + version 5.2.0
        r2 = self._run_wdesk("daemon", "status")
        self.assertEqual(r2.returncode, 0, msg=r2.stderr)
        status = json.loads(r2.stdout)
        self.assertTrue(status.get("running"))
        self.assertEqual(status.get("version"), "5.3.0")

        # 3. Rejects invalid auth token on loopback socket
        port = int(status["port"])
        with socket.create_connection(("127.0.0.1", port), timeout=3.0) as sock:
            sock.sendall(b'{"token":"wrong_token","method":"ping"}\n')
            resp = json.loads(sock.recv(4096).decode("utf-8").strip())
        self.assertFalse(resp.get("ok"))
        self.assertEqual(resp.get("error"), "Unauthorized")

        # 4. Clean stop
        r3 = self._run_wdesk("daemon", "stop")
        self.assertEqual(r3.returncode, 0, msg=r3.stderr)
        stopped = json.loads(r3.stdout)
        self.assertTrue(stopped.get("stopped"))


if __name__ == "__main__":
    unittest.main()
