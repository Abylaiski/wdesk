import os
import sys
import tempfile
import unittest
from unittest import mock

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:
    tomllib = None

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI_DIR = os.path.join(REPO_ROOT, "cli")
if CLI_DIR not in sys.path:
    sys.path.insert(0, CLI_DIR)

import hud  # noqa: E402
import macros  # noqa: E402
import router  # noqa: E402


class WdeskV61Tests(unittest.TestCase):
    def test_zero_llm_router_ru_and_en_intents(self) -> None:
        r1 = router.parse_local_command("закрой вкладку")
        self.assertTrue(r1["matched"])
        self.assertEqual(r1["tool"], "desktop_key")
        self.assertEqual(r1["arguments"]["key"], "ctrl+w")

        r2 = router.parse_local_command("scroll down 8")
        self.assertTrue(r2["matched"])
        self.assertEqual(r2["tool"], "desktop_scroll")
        self.assertEqual(r2["arguments"]["clicks"], -8)

        r3 = router.parse_local_command("нажми Сохранить")
        self.assertTrue(r3["matched"])
        self.assertEqual(r3["tool"], "desktop_batch")
        self.assertEqual(r3["arguments"]["actions"][0]["text"], "Сохранить")

        r4 = router.parse_local_command("подсвети Настройки")
        self.assertTrue(r4["matched"])
        self.assertEqual(r4["tool"], "desktop_annotate")
        self.assertEqual(r4["arguments"]["text"], "Настройки")

        r5 = router.parse_local_command("открой блокнот")
        self.assertTrue(r5["matched"])
        self.assertEqual(r5["tool"], "desktop_launch_app")
        self.assertEqual(r5["arguments"]["target"], "notepad.exe")

        r6 = router.parse_local_command("@portwatch")
        self.assertTrue(r6["matched"])
        self.assertEqual(r6["kind"], "macro")
        self.assertEqual(r6["macro_name"], "portwatch")

        r_complex = router.parse_local_command("Compare the top 5 GPU benchmarks and write a summary report")
        self.assertFalse(r_complex["matched"])
        self.assertTrue(r_complex["needs_llm"])

    def test_macro_store_crud_and_template_rendering(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": td}):
                saved = macros.save_macro(
                    "search_site",
                    [{"op": "key", "key": "ctrl+l"}, {"op": "type", "text": "{{url}}", "press_enter": True}],
                    description="Navigate to URL",
                )
                self.assertTrue(saved["ok"])
                items = macros.list_macros()
                self.assertEqual(len(items), 1)
                self.assertEqual(items[0]["name"], "search_site")

                loaded = macros.load_macro("search_site")
                rendered = macros.render_macro_actions(loaded["actions"], {"url": "https://github.com/Abylaiski/wdesk"})
                self.assertEqual(rendered[1]["text"], "https://github.com/Abylaiski/wdesk")

                deleted = macros.delete_macro("search_site")
                self.assertTrue(deleted["ok"])
                self.assertEqual(macros.list_macros(), [])

    def test_hud_hotkey_parser(self) -> None:
        mods, vk = hud._parse_hotkey("ctrl+space")
        self.assertTrue(mods & hud.MOD_CONTROL)
        self.assertEqual(vk, hud.VK_SPACE)

        mods2, vk2 = hud._parse_hotkey("alt+shift+k")
        self.assertTrue((mods2 & hud.MOD_ALT) and (mods2 & hud.MOD_SHIFT))
        self.assertEqual(vk2, ord("K"))

    def test_pyproject_toml_valid_and_has_console_scripts(self) -> None:
        pyproject_path = os.path.join(REPO_ROOT, "pyproject.toml")
        if tomllib is not None:
            with open(pyproject_path, "rb") as f:
                data = tomllib.load(f)
            self.assertEqual(data["project"]["name"], "wdesk")
            self.assertIn("wdesk", data["project"]["scripts"])
            self.assertIn("wdesk-mcp", data["project"]["scripts"])
        else:
            with open(pyproject_path, "r", encoding="utf-8") as f:
                raw = f.read()
            self.assertIn('name = "wdesk"', raw)
            self.assertIn('wdesk = "cli.wdesk:main"', raw)
            self.assertIn('wdesk-mcp = "server.windows_desktop_mcp:main"', raw)


if __name__ == "__main__":
    unittest.main()
