#!/usr/bin/env python3
"""
wdesk HUD - Floating Ctrl+Space command bar for Windows (Spotlight / OpenSky style).
- Press Ctrl+Space (or custom --hotkey) anywhere in Windows to toggle.
- Executes simple RU/EN commands in 10-30 ms locally with ZERO LLM calls via cli/router.py.
- Runs saved resilient macros via @macro_name.
- Optionally forwards complex tasks to any external LLM CLI via --llm-cmd 'claude -p "{prompt}"'.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from typing import Callable

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from macros import load_macro, render_macro_actions  # noqa: E402
from router import parse_local_command  # noqa: E402

user32 = ctypes.windll.user32
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
VK_SPACE = 0x20


def _parse_hotkey(spec: str) -> tuple[int, int]:
    parts = [p.strip().lower() for p in (spec or "ctrl+space").replace("-", "+").split("+") if p.strip()]
    mods = MOD_NOREPEAT
    vk = VK_SPACE
    for p in parts:
        if p in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif p == "alt":
            mods |= MOD_ALT
        elif p == "shift":
            mods |= MOD_SHIFT
        elif p in ("win", "windows"):
            mods |= MOD_WIN
        elif p == "space":
            vk = VK_SPACE
        elif len(p) == 1 and p.isalnum():
            vk = ord(p.upper())
    return mods, vk


def _hotkey_listener(hotkey_spec: str, on_trigger: Callable[[], None], stop_ev: threading.Event) -> None:
    mods, vk = _parse_hotkey(hotkey_spec)
    hk_id = 0x5744  # 'WD'
    if not user32.RegisterHotKey(None, hk_id, mods, vk):
        # Fallback to Alt+Space if Ctrl+Space is already grabbed by IME/PowerToys
        user32.RegisterHotKey(None, hk_id, MOD_ALT | MOD_NOREPEAT, VK_SPACE)
    msg = wintypes.MSG()
    try:
        while not stop_ev.is_set():
            if user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == WM_HOTKEY and msg.wParam == hk_id:
                    on_trigger()
            else:
                time.sleep(0.03)
    finally:
        user32.UnregisterHotKey(None, hk_id)


def run_hud(
    call_tool_fn: Callable[[str, dict], tuple[int, str]],
    hotkey: str = "ctrl+space",
    llm_cmd: str = "",
    start_visible: bool = True,
) -> int:
    root = tk.Tk()
    root.title("wdesk HUD")
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    try:
        root.attributes("-alpha", 0.96)
    except Exception:
        pass

    w, h = 640, 82
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    x = max(0, (sw - w) // 2)
    y = max(40, int(sh * 0.16))
    root.geometry(f"{w}x{h}+{x}+{y}")
    root.configure(bg="#262b36")

    inner = tk.Frame(root, bg="#13161c", padx=14, pady=10)
    inner.pack(fill="both", expand=True, padx=2, pady=2)

    top_row = tk.Frame(inner, bg="#13161c")
    top_row.pack(fill="x")

    badge = tk.Label(
        top_row,
        text=" wdesk ",
        bg="#dc2626",
        fg="#ffffff",
        font=("Segoe UI", 9, "bold"),
        padx=4,
        pady=1,
    )
    badge.pack(side="left", padx=(0, 10))

    entry_var = tk.StringVar()
    entry = tk.Entry(
        top_row,
        textvariable=entry_var,
        bg="#13161c",
        fg="#f3f4f6",
        insertbackground="#ef4444",
        relief="flat",
        font=("Segoe UI", 13),
    )
    entry.pack(side="left", fill="x", expand=True)

    status_var = tk.StringVar(value=f"{hotkey.upper()} toggle  |  Instant local: 'click Save', 'scroll down', '@macro'  |  Esc hide")
    status_lbl = tk.Label(
        inner,
        textvariable=status_var,
        bg="#13161c",
        fg="#9ca3af",
        font=("Segoe UI", 8),
        anchor="w",
    )
    status_lbl.pack(fill="x", pady=(6, 0))

    visible = {"state": start_visible}
    stop_ev = threading.Event()

    def show_bar() -> None:
        visible["state"] = True
        root.deiconify()
        root.lift()
        root.attributes("-topmost", True)
        root.focus_force()
        entry.focus_set()
        entry.select_range(0, tk.END)

    def hide_bar() -> None:
        visible["state"] = False
        root.withdraw()

    def toggle_bar() -> None:
        if visible["state"]:
            hide_bar()
        else:
            show_bar()

    def execute_command(_event: object = None) -> None:
        cmd_text = entry_var.get().strip()
        if not cmd_text:
            hide_bar()
            return
        if cmd_text.lower() in ("quit", "exit", "выход"):
            stop_ev.set()
            root.destroy()
            return

        parsed = parse_local_command(cmd_text)
        entry_var.set("")
        hide_bar()

        def _worker() -> None:
            time.sleep(0.08)  # Let underlying app regain foreground focus
            t0 = time.monotonic()
            try:
                if parsed.get("matched") and parsed.get("kind") == "tool":
                    rc, _out = call_tool_fn(parsed["tool"], parsed["arguments"])
                    ms = int((time.monotonic() - t0) * 1000)
                    msg = f"Local OK ({ms} ms): {parsed['summary']}" if rc == 0 else f"Local error: {parsed['summary']}"
                elif parsed.get("matched") and parsed.get("kind") == "macro":
                    mdata = load_macro(parsed["macro_name"])
                    actions = render_macro_actions(mdata["actions"])
                    rc, _out = call_tool_fn("desktop_batch", {"actions": actions, "return_mode": "none", "keep_overlay": False})
                    ms = int((time.monotonic() - t0) * 1000)
                    msg = f"Macro @{parsed['macro_name']} OK ({ms} ms)" if rc == 0 else f"Macro @{parsed['macro_name']} failed"
                elif llm_cmd:
                    full_cmd = llm_cmd.replace("{prompt}", cmd_text.replace('"', '\\"'))
                    subprocess.Popen(full_cmd, shell=True)
                    msg = f"Forwarded to LLM agent: {cmd_text[:48]}"
                else:
                    msg = f"Complex task (no --llm-cmd configured): {cmd_text[:48]}"
            except Exception as exc:
                msg = f"Error: {exc}"
            root.after(0, lambda: status_var.set(msg))

        threading.Thread(target=_worker, daemon=True).start()

    entry.bind("<Return>", execute_command)
    entry.bind("<Escape>", lambda _e: hide_bar())
    root.bind("<Escape>", lambda _e: hide_bar())

    if start_visible:
        root.after(50, show_bar)
    else:
        hide_bar()

    threading.Thread(
        target=_hotkey_listener,
        args=(hotkey, lambda: root.after(0, toggle_bar), stop_ev),
        daemon=True,
    ).start()

    try:
        root.mainloop()
    finally:
        stop_ev.set()
    return 0
