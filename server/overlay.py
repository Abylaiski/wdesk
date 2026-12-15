#!/usr/bin/env python3
"""
Click-through always-on-top live overlay for Windows Desktop Control v3.0.
Features:
  - Crisp glowing red frame around the monitor edges (like /browser)
  - Live top-center status pill showing what the AI is currently doing
  - Animated red click-pulse ring at (x, y) whenever the AI clicks
  - Never steals focus (WS_EX_NOACTIVATE), clicks pass through (WS_EX_TRANSPARENT),
    excluded from screenshots (WDA_EXCLUDEFROMCAPTURE).
IPC commands over stdin (newline-delimited):
  ping               -> reset inactivity timer
  status <text>      -> update top-center status pill text
  pulse <x> <y>      -> draw brief click-pulse ring at physical screen (x, y)
  quit               -> close overlay cleanly
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import sys
import threading
import time


def _enable_dpi_awareness() -> None:
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


_enable_dpi_awareness()

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32

WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

LWA_COLORKEY = 0x00000001
LWA_ALPHA = 0x00000002
WDA_EXCLUDEFROMCAPTURE = 0x00000011

WM_DESTROY = 0x0002
WM_PAINT = 0x000F
WM_CLOSE = 0x0010
WM_TIMER = 0x0113

DT_CENTER = 0x00000001
DT_VCENTER = 0x00000004
DT_SINGLELINE = 0x00000020
TRANSPARENT_BK = 1
PS_SOLID = 0
NULL_BRUSH = 5

WNDPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HICON),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [
        ("hdc", wintypes.HDC),
        ("fErase", wintypes.BOOL),
        ("rcPaint", wintypes.RECT),
        ("fRestore", wintypes.BOOL),
        ("fIncUpdate", wintypes.BOOL),
        ("rgbReserved", wintypes.BYTE * 32),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


user32.DefWindowProcW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.CreateWindowExW.argtypes = (
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
)
user32.CreateWindowExW.restype = wintypes.HWND
user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
user32.PostMessageW.restype = wintypes.BOOL
user32.InvalidateRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT), wintypes.BOOL)
user32.InvalidateRect.restype = wintypes.BOOL
user32.SetLayeredWindowAttributes.argtypes = (wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD)
user32.SetLayeredWindowAttributes.restype = wintypes.BOOL
user32.SetWindowDisplayAffinity.argtypes = (wintypes.HWND, wintypes.DWORD)
user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
user32.BeginPaint.argtypes = (wintypes.HWND, ctypes.POINTER(PAINTSTRUCT))
user32.BeginPaint.restype = wintypes.HDC
user32.EndPaint.argtypes = (wintypes.HWND, ctypes.POINTER(PAINTSTRUCT))
user32.EndPaint.restype = wintypes.BOOL
user32.FillRect.argtypes = (wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.HBRUSH)
user32.FillRect.restype = ctypes.c_int
user32.DrawTextW.argtypes = (wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(wintypes.RECT), wintypes.UINT)
user32.DrawTextW.restype = ctypes.c_int
gdi32.CreateSolidBrush.argtypes = (wintypes.COLORREF,)
gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
gdi32.CreatePen.argtypes = (ctypes.c_int, ctypes.c_int, wintypes.COLORREF)
gdi32.CreatePen.restype = wintypes.HPEN
gdi32.GetStockObject.argtypes = (ctypes.c_int,)
gdi32.GetStockObject.restype = wintypes.HGDIOBJ
gdi32.Ellipse.argtypes = (wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int)
gdi32.Ellipse.restype = wintypes.BOOL
gdi32.DeleteObject.argtypes = (wintypes.HGDIOBJ,)
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.SetBkMode.argtypes = (wintypes.HDC, ctypes.c_int)
gdi32.SetBkMode.restype = ctypes.c_int
gdi32.SetTextColor.argtypes = (wintypes.HDC, wintypes.COLORREF)
gdi32.SetTextColor.restype = wintypes.COLORREF
gdi32.CreateFontW.argtypes = (
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
    wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR,
)
gdi32.CreateFontW.restype = wintypes.HFONT
gdi32.SelectObject.argtypes = (wintypes.HDC, wintypes.HGDIOBJ)
gdi32.SelectObject.restype = wintypes.HGDIOBJ


def _rgb(r: int, g: int, b: int) -> int:
    return r | (g << 8) | (b << 16)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--border", type=int, default=6)
    parser.add_argument("--timeout", type=float, default=25.0)
    parser.add_argument("--label", type=str, default="● AI DESKTOP CONTROL")
    args = parser.parse_args()

    w = int(user32.GetSystemMetrics(0)) or 1920
    h = int(user32.GetSystemMetrics(1)) or 1080
    border = max(2, args.border)

    key_color = _rgb(1, 1, 1)
    red_outer = _rgb(235, 38, 38)
    red_inner = _rgb(255, 100, 100)
    badge_bg = _rgb(205, 24, 24)
    pulse_color = _rgb(255, 65, 65)
    white = _rgb(255, 255, 255)

    lock = threading.Lock()
    state: dict[str, object] = {
        "last_ping": time.monotonic(),
        "label": args.label,
        "pulses": [],  # list of (x, y, created_ts)
    }

    def wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_PAINT:
            ps = PAINTSTRUCT()
            hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
            try:
                with lock:
                    label = str(state["label"])
                    now = time.monotonic()
                    pulses = [(px, py, ts) for (px, py, ts) in state["pulses"] if now - ts < 0.55]  # type: ignore[index]
                    state["pulses"] = pulses

                bg_brush = gdi32.CreateSolidBrush(key_color)
                outer_brush = gdi32.CreateSolidBrush(red_outer)
                inner_brush = gdi32.CreateSolidBrush(red_inner)
                badge_brush = gdi32.CreateSolidBrush(badge_bg)
                font = gdi32.CreateFontW(-15, 0, 0, 0, 700, 0, 0, 0, 0, 0, 0, 5, 0, "Segoe UI")
                try:
                    full = wintypes.RECT(0, 0, w, h)
                    user32.FillRect(hdc, ctypes.byref(full), bg_brush)

                    # Outer red frame
                    for r in (
                        wintypes.RECT(0, 0, w, border),
                        wintypes.RECT(0, h - border, w, h),
                        wintypes.RECT(0, 0, border, h),
                        wintypes.RECT(w - border, 0, w, h),
                    ):
                        user32.FillRect(hdc, ctypes.byref(r), outer_brush)

                    # Bright inner 2px accent
                    inner_t = 2
                    for r in (
                        wintypes.RECT(border, border, w - border, border + inner_t),
                        wintypes.RECT(border, h - border - inner_t, w - border, h - border),
                        wintypes.RECT(border, border, border + inner_t, h - border),
                        wintypes.RECT(w - border - inner_t, border, w - border, h - border),
                    ):
                        user32.FillRect(hdc, ctypes.byref(r), inner_brush)

                    # Dynamic top-center status pill
                    pill_w = max(220, min(520, len(label) * 9 + 40))
                    pill_h = 26
                    px = (w - pill_w) // 2
                    pill = wintypes.RECT(px, border, px + pill_w, border + pill_h)
                    user32.FillRect(hdc, ctypes.byref(pill), badge_brush)

                    old_font = gdi32.SelectObject(hdc, font)
                    gdi32.SetBkMode(hdc, TRANSPARENT_BK)
                    gdi32.SetTextColor(hdc, white)
                    user32.DrawTextW(hdc, label, -1, ctypes.byref(pill), DT_CENTER | DT_VCENTER | DT_SINGLELINE)
                    gdi32.SelectObject(hdc, old_font)

                    # Click pulse rings
                    if pulses:
                        null_brush = gdi32.GetStockObject(NULL_BRUSH)
                        old_b = gdi32.SelectObject(hdc, null_brush)
                        for cx, cy, ts in pulses:
                            age = now - ts
                            radius = int(10 + age * 48)
                            pen = gdi32.CreatePen(PS_SOLID, 3, pulse_color)
                            old_p = gdi32.SelectObject(hdc, pen)
                            gdi32.Ellipse(hdc, cx - radius, cy - radius, cx + radius, cy + radius)
                            gdi32.SelectObject(hdc, old_p)
                            gdi32.DeleteObject(pen)
                        gdi32.SelectObject(hdc, old_b)
                finally:
                    gdi32.DeleteObject(bg_brush)
                    gdi32.DeleteObject(outer_brush)
                    gdi32.DeleteObject(inner_brush)
                    gdi32.DeleteObject(badge_brush)
                    gdi32.DeleteObject(font)
            finally:
                user32.EndPaint(hwnd, ctypes.byref(ps))
            return 0

        if msg == WM_TIMER:
            with lock:
                now = time.monotonic()
                idle = now - float(state["last_ping"])  # type: ignore[arg-type]
                has_pulses = bool(state["pulses"])
            if args.timeout > 0 and idle > args.timeout:
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                return 0
            if has_pulses:
                user32.InvalidateRect(hwnd, None, False)
            return 0

        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    proc_cb = WNDPROC(wnd_proc)
    hinst = kernel32.GetModuleHandleW(None)
    cls_name = f"WindowsDesktopAIOverlayV3_{time.time_ns()}"

    wc = WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
    wc.lpfnWndProc = proc_cb
    wc.hInstance = hinst
    wc.lpszClassName = cls_name
    user32.RegisterClassExW(ctypes.byref(wc))

    ex_style = WS_EX_TOPMOST | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_NOACTIVATE
    hwnd = user32.CreateWindowExW(
        ex_style, cls_name, "AI Desktop Control Overlay", WS_POPUP | WS_VISIBLE,
        0, 0, w, h, None, None, hinst, None,
    )
    if not hwnd:
        sys.exit(1)

    user32.SetLayeredWindowAttributes(hwnd, key_color, 238, LWA_COLORKEY | LWA_ALPHA)
    try:
        user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
    except Exception:
        pass

    user32.SetTimer(hwnd, 1, 60, None)

    def stdin_watcher() -> None:
        try:
            for raw in sys.stdin:
                line = raw.strip()
                if not line:
                    continue
                low = line.lower()
                if low == "quit":
                    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                    return
                if low == "ping":
                    with lock:
                        state["last_ping"] = time.monotonic()
                elif low.startswith("status "):
                    txt = line[7:].strip()[:56]
                    with lock:
                        state["last_ping"] = time.monotonic()
                        state["label"] = f"● AI: {txt}" if txt else "● AI DESKTOP CONTROL"
                    user32.InvalidateRect(hwnd, None, False)
                elif low.startswith("pulse "):
                    parts = line.split()
                    if len(parts) >= 3:
                        try:
                            px, py = int(float(parts[1])), int(float(parts[2]))
                            with lock:
                                state["last_ping"] = time.monotonic()
                                state["pulses"].append((px, py, time.monotonic()))  # type: ignore[union-attr]
                            user32.InvalidateRect(hwnd, None, False)
                        except ValueError:
                            pass
        except Exception:
            pass
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)

    threading.Thread(target=stdin_watcher, daemon=True).start()

    msg = MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


if __name__ == "__main__":
    main()
