#!/usr/bin/env python3
"""
wdesk - Fast CLI interface for windows-desktop-mcp (v5.2.0).

Auto-starts a warm loopback daemon (`windows_desktop_mcp.py --daemon`) so
UIA CacheRequest (~27 ms), local Windows OCR (~10 ms), overlay, and snapshot_id
refs stay hot across consecutive CLI commands.

Works with Claude Code, Codex, Gemini CLI, Cursor, scripts, or direct terminal use.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
SERVER_SCRIPT = os.path.join(REPO_ROOT, "server", "windows_desktop_mcp.py")

from macros import delete_macro, list_macros, load_macro, render_macro_actions, save_macro  # noqa: E402
from router import parse_local_command  # noqa: E402


def _default_daemon_file() -> str:
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        return os.path.join(local_app, "wdesk", "daemon.json")
    return os.path.join(tempfile.gettempdir(), "windows_desktop_mcp", "daemon.json")


DAEMON_FILE = _default_daemon_file()


def _configure_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _read_daemon_info() -> dict[str, Any] | None:
    if not os.path.exists(DAEMON_FILE):
        return None
    try:
        with open(DAEMON_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _send_daemon(info: dict[str, Any], method: str, params: dict[str, Any] | None = None, timeout: float = 30.0) -> dict[str, Any]:
    payload = {
        "token": info["token"],
        "method": method,
        "params": params or {},
    }
    with socket.create_connection((info["host"], int(info["port"])), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
        buf = b""
        while b"\n" not in buf:
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf += chunk
    line = buf.split(b"\n", 1)[0].decode("utf-8", errors="replace").strip()
    if not line:
        raise RuntimeError("Empty response from wdesk daemon")
    return json.loads(line)


def _ensure_daemon(idle_timeout: float = 600.0) -> dict[str, Any]:
    info = _read_daemon_info()
    if info:
        try:
            ping = _send_daemon(info, "ping", timeout=1.5)
            if ping.get("ok"):
                return info
        except Exception:
            pass

    if not os.path.exists(SERVER_SCRIPT):
        raise FileNotFoundError(f"Server script not found: {SERVER_SCRIPT}")

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    subprocess.Popen(
        [sys.executable, "-u", SERVER_SCRIPT, "--daemon", "--idle-timeout", str(idle_timeout)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        creationflags=creation_flags,
    )

    deadline = time.monotonic() + 6.0
    while time.monotonic() < deadline:
        info = _read_daemon_info()
        if info:
            try:
                ping = _send_daemon(info, "ping", timeout=1.0)
                if ping.get("ok"):
                    return info
            except Exception:
                pass
        time.sleep(0.1)
    raise RuntimeError("Timed out waiting for wdesk daemon to start")


def _call_tool(name: str, arguments: dict[str, Any], save_image: str = "") -> int:
    info = _ensure_daemon()
    resp = _send_daemon(info, "tools/call", {"name": name, "arguments": arguments})
    content = resp.get("content") or []
    text_out = ""
    for item in content:
        if item.get("type") == "text":
            text_out = item.get("text", "")
        elif item.get("type") == "image" and save_image:
            raw = base64.b64decode(item.get("data", ""))
            with open(save_image, "wb") as f:
                f.write(raw)
    if text_out:
        print(text_out)
    elif not resp.get("ok"):
        print(json.dumps(resp, ensure_ascii=False))
    return 0 if (resp.get("ok") and not resp.get("isError")) else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="wdesk", description="Fast Windows desktop control CLI (backed by warm windows-desktop-mcp daemon).")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("windows", help="List visible top-level windows")

    p_focus = sub.add_parser("focus", help="Focus a window by title/process substring or hwnd")
    p_focus.add_argument("target", help="Window title/process substring or integer hwnd")

    p_obs = sub.add_parser("observe", help="Set-of-Mark observation (UIA/OCR refs + annotated screenshot)")
    p_obs.add_argument("--filter", default="")
    p_obs.add_argument("--max", type=int, default=90)
    p_obs.add_argument("--out", default="", help="Optional path to save the annotated JPEG")

    p_uia = sub.add_parser("uia", help="Query cached UIA tree")
    p_uia.add_argument("--filter", default="")
    p_uia.add_argument("--max", type=int, default=80)
    p_uia.add_argument("--interactive", action="store_true")

    p_ocr = sub.add_parser("ocr", help="Run local Windows.Media.Ocr on active window")
    p_ocr.add_argument("--filter", default="")
    p_ocr.add_argument("--max", type=int, default=90)

    sub.add_parser("text", help="Extract visible text from active window via UIA")

    p_click = sub.add_parser("click", help="Click at (x, y)")
    p_click.add_argument("x", type=float)
    p_click.add_argument("y", type=float)
    p_click.add_argument("--button", choices=["left", "right", "middle"], default="left")
    p_click.add_argument("--clicks", type=int, default=1)
    p_click.add_argument("--space", choices=["image", "normalized", "screen"], default="image")

    p_cref = sub.add_parser("click-ref", help="Click element by ref ID from observe/uia/ocr")
    p_cref.add_argument("ref", type=int)
    p_cref.add_argument("--snapshot-id", type=int, default=None)
    p_cref.add_argument("--button", choices=["left", "right", "middle"], default="left")
    p_cref.add_argument("--clicks", type=int, default=1)
    p_cref.add_argument("--keep-overlay", action="store_true")

    p_ctext = sub.add_parser("click-text", help="Find element by text (UIA -> OCR) and click it")
    p_ctext.add_argument("text")
    p_ctext.add_argument("--button", choices=["left", "right", "middle"], default="left")
    p_ctext.add_argument("--clicks", type=int, default=1)
    p_ctext.add_argument("--keep-overlay", action="store_true")

    p_type = sub.add_parser("type", help="Type Unicode text")
    p_type.add_argument("text")
    p_type.add_argument("--enter", action="store_true")
    p_type.add_argument("--clear", action="store_true")

    p_key = sub.add_parser("key", help="Press key or hotkey combo (e.g. ctrl+c, alt+tab, win+r)")
    p_key.add_argument("combo")
    p_key.add_argument("--repeat", type=int, default=1)

    p_scroll = sub.add_parser("scroll", help="Scroll mouse wheel (+ up, - down)")
    p_scroll.add_argument("clicks", type=int)

    p_ann = sub.add_parser("annotate", help="Draw click-through highlight box/circle/caption on screen")
    p_ann.add_argument("--action", choices=["highlight", "circle", "clear"], default="highlight")
    p_ann.add_argument("--text", default="")
    p_ann.add_argument("--ref", type=int, default=None)
    p_ann.add_argument("--caption", default="")
    p_ann.add_argument("--color", choices=["red", "cyan", "green", "yellow"], default="cyan")
    p_ann.add_argument("--ttl", type=float, default=6.0)

    p_batch = sub.add_parser("batch", help="Execute JSON array of desktop_batch actions")
    p_batch.add_argument("actions_json", help="JSON array of action objects")
    p_batch.add_argument("--return-mode", choices=["uia", "ocr", "observe", "screenshot", "none"], default="uia")
    p_batch.add_argument("--dry-run", action="store_true", help="Validate refs/policy without sending mouse/keyboard input")
    p_batch.add_argument("--diff", action="store_true", help="Return only added/removed UIA elements vs previous snapshot")
    p_batch.add_argument("--keep-overlay", action="store_true")
    p_batch.add_argument("--out", default="", help="Optional path to save returned screenshot")

    p_conf = sub.add_parser("confirm", help="Show local non-MCP Win32 confirmation dialog (Yes/No)")
    p_conf.add_argument("message", help="Prompt message for the human")
    p_conf.add_argument("--title", default="wdesk — Confirm Action")

    p_do = sub.add_parser("do", help="Execute natural RU/EN command locally in ~10-30 ms (zero LLM)")
    p_do.add_argument("command", nargs="+", help="Natural command, e.g. 'click Save', 'scroll down', '@macro'")

    p_macro = sub.add_parser("macro", help="Manage and run resilient UIA/OCR workflow macros")
    macro_sub = p_macro.add_subparsers(dest="macro_action", required=True)
    m_save = macro_sub.add_parser("save", help="Save a named macro from JSON actions")
    m_save.add_argument("name")
    m_save.add_argument("actions_json", help="JSON array of desktop_batch actions")
    m_save.add_argument("--desc", default="", help="Optional description")
    macro_sub.add_parser("list", help="List saved macros")
    m_show = macro_sub.add_parser("show", help="Show macro JSON")
    m_show.add_argument("name")
    m_del = macro_sub.add_parser("delete", help="Delete a macro")
    m_del.add_argument("name")
    m_run = macro_sub.add_parser("run", help="Run a saved macro via warm daemon")
    m_run.add_argument("name")
    m_run.add_argument("--var", action="append", default=[], help="Template variable key=value")
    m_run.add_argument("--dry-run", action="store_true")

    p_hud = sub.add_parser("hud", help="Launch floating Ctrl+Space command bar overlay")
    p_hud.add_argument("--hotkey", default="ctrl+space", help="Global toggle hotkey (default: ctrl+space)")
    p_hud.add_argument("--llm-cmd", default="", help="Optional shell command for complex tasks, e.g. 'claude -p \"{prompt}\"'")
    p_hud.add_argument("--hidden", action="store_true", help="Start hidden in background until hotkey is pressed")

    p_shot = sub.add_parser("screenshot", help="Capture JPEG screenshot")
    p_shot.add_argument("--grid", action="store_true")
    p_shot.add_argument("--out", default="", help="Optional path to save JPEG")

    p_ov = sub.add_parser("overlay", help="Show or hide red control border")
    p_ov.add_argument("state", choices=["on", "off"])
    p_ov.add_argument("--status", default="")

    p_clip = sub.add_parser("clipboard", help="Get or set Windows clipboard text")
    p_clip.add_argument("action", choices=["get", "set"])
    p_clip.add_argument("text", nargs="?", default="")

    p_daemon = sub.add_parser("daemon", help="Inspect or stop the warm background daemon")
    p_daemon.add_argument("action", choices=["status", "stop"])

    return p


def main(argv: list[str] | None = None) -> int:
    _configure_utf8()
    if sys.platform != "win32":
        sys.stderr.write(
            "wdesk CLI requires Windows 10/11 (Win32 + UI Automation + WinRT OCR).\n"
            f"Detected platform: {sys.platform}\n"
        )
        return 2
    args = build_parser().parse_args(argv)

    if args.cmd == "daemon":
        info = _read_daemon_info()
        if args.action == "status":
            if not info:
                print(json.dumps({"running": False}))
                return 0
            try:
                ping = _send_daemon(info, "ping", timeout=1.5)
                print(json.dumps({"running": bool(ping.get("ok")), **ping}))
            except Exception:
                print(json.dumps({"running": False, "stale_file": True}))
            return 0
        if args.action == "stop":
            if not info:
                print(json.dumps({"stopped": False, "reason": "not_running"}))
                return 0
            try:
                res = _send_daemon(info, "daemon/stop", timeout=2.0)
                print(json.dumps({"stopped": True, **res}))
            except Exception as exc:
                print(json.dumps({"stopped": False, "error": str(exc)}))
            return 0

    if args.cmd == "windows":
        return _call_tool("desktop_list_windows", {})
    if args.cmd == "focus":
        params = {"hwnd": int(args.target)} if args.target.isdigit() else {"title_contains": args.target}
        return _call_tool("desktop_focus_window", params)
    if args.cmd == "observe":
        return _call_tool("desktop_observe", {"filter": args.filter, "max_elements": args.max}, save_image=args.out)
    if args.cmd == "uia":
        return _call_tool("desktop_ui_tree", {"filter": args.filter, "max_nodes": args.max, "interactive_only": args.interactive})
    if args.cmd == "ocr":
        return _call_tool("desktop_ocr", {"filter": args.filter, "max_items": args.max})
    if args.cmd == "text":
        return _call_tool("desktop_extract_text", {})
    if args.cmd == "click":
        return _call_tool("desktop_click", {"x": args.x, "y": args.y, "button": args.button, "clicks": args.clicks, "coord_space": args.space})
    if args.cmd == "click-ref":
        act: dict[str, Any] = {"op": "click_ref", "ref": args.ref, "button": args.button, "clicks": args.clicks}
        if args.snapshot_id is not None:
            act["snapshot_id"] = args.snapshot_id
        return _call_tool("desktop_batch", {"actions": [act], "return_mode": "uia", "keep_overlay": args.keep_overlay})
    if args.cmd == "click-text":
        act = {"op": "click_text", "text": args.text, "button": args.button, "clicks": args.clicks}
        return _call_tool("desktop_batch", {"actions": [act], "return_mode": "uia", "keep_overlay": args.keep_overlay})
    if args.cmd == "type":
        return _call_tool("desktop_type", {"text": args.text, "press_enter": args.enter, "clear_first": args.clear})
    if args.cmd == "key":
        return _call_tool("desktop_key", {"key": args.combo, "repeat": args.repeat})
    if args.cmd == "scroll":
        return _call_tool("desktop_scroll", {"clicks": args.clicks, "screenshot_after": False})
    if args.cmd == "annotate":
        params: dict[str, Any] = {"action": args.action, "color": args.color, "ttl_sec": args.ttl}
        if args.text:
            params["text"] = args.text
        if args.ref is not None:
            params["ref"] = args.ref
        if args.caption:
            params["label"] = args.caption
        return _call_tool("desktop_annotate", params)
    if args.cmd == "batch":
        actions = json.loads(args.actions_json)
        return _call_tool(
            "desktop_batch",
            {
                "actions": actions,
                "return_mode": args.return_mode,
                "dry_run": args.dry_run,
                "diff_only": args.diff,
                "keep_overlay": args.keep_overlay,
            },
            save_image=args.out,
        )
    if args.cmd == "confirm":
        return _call_tool("desktop_confirm", {"title": args.title, "message": args.message})
    if args.cmd == "do":
        cmd_text = " ".join(args.command).strip()
        parsed = parse_local_command(cmd_text)
        if not parsed.get("matched"):
            print(json.dumps(parsed, ensure_ascii=False))
            return 2
        if parsed.get("kind") == "macro":
            mdata = load_macro(parsed["macro_name"])
            actions = render_macro_actions(mdata["actions"])
            return _call_tool("desktop_batch", {"actions": actions, "return_mode": "uia", "keep_overlay": False})
        return _call_tool(parsed["tool"], parsed["arguments"])
    if args.cmd == "macro":
        if args.macro_action == "list":
            print(json.dumps({"macros": list_macros()}, ensure_ascii=False))
            return 0
        if args.macro_action == "show":
            print(json.dumps(load_macro(args.name), ensure_ascii=False, indent=2))
            return 0
        if args.macro_action == "delete":
            res = delete_macro(args.name)
            print(json.dumps(res, ensure_ascii=False))
            return 0 if res.get("ok") else 1
        if args.macro_action == "save":
            actions = json.loads(args.actions_json)
            res = save_macro(args.name, actions, description=args.desc)
            print(json.dumps(res, ensure_ascii=False))
            return 0
        if args.macro_action == "run":
            mdata = load_macro(args.name)
            vars_map: dict[str, str] = {}
            for kv in args.var or []:
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    vars_map[k.strip()] = v
            actions = render_macro_actions(mdata["actions"], vars_map)
            return _call_tool("desktop_batch", {"actions": actions, "return_mode": "uia", "dry_run": args.dry_run, "keep_overlay": False})
    if args.cmd == "hud":
        from hud import run_hud

        def _hud_call(tool_name: str, tool_args: dict[str, Any]) -> tuple[int, str]:
            info = _ensure_daemon()
            resp = _send_daemon(info, "tools/call", {"name": tool_name, "arguments": tool_args})
            content = resp.get("content") or []
            txt = next((c.get("text", "") for c in content if c.get("type") == "text"), "")
            return (0 if resp.get("ok") and not resp.get("isError") else 1), txt

        return run_hud(_hud_call, hotkey=args.hotkey, llm_cmd=args.llm_cmd, start_visible=not args.hidden)
    if args.cmd == "screenshot":
        return _call_tool("desktop_screenshot", {"grid": args.grid}, save_image=args.out)
    if args.cmd == "overlay":
        return _call_tool("desktop_overlay", {"active": args.state == "on", "status": args.status})
    if args.cmd == "clipboard":
        return _call_tool("desktop_clipboard", {"action": args.action, "text": args.text})
    return 1


if __name__ == "__main__":
    sys.exit(main())
