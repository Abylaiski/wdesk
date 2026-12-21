#!/usr/bin/env python3
"""
Click-through always-on-top live overlay for Windows Desktop Control v5.1.
Features:
  - Crisp glowing red frame around the monitor edges (toggleable via 'border on|off')
  - Live top-center status pill showing what the AI is currently doing
  - Animated red click-pulse ring at (x, y) whenever the AI clicks
  - On-screen visual annotations (highlight boxes, circles, and floating callout labels)
  - Never steals focus (WS_EX_NOACTIVATE), clicks pass through (WS_EX_TRANSPARENT),
    excluded from screenshots (WDA_EXCLUDEFROMCAPTURE).
IPC commands over stdin (newline-delimited):
  ping                                                      -> reset inactivity timer
  status <text>                                             -> update top-center status pill text
  border <on|off>                                           -> show or hide red border & status pill
  pulse <x> <y>                                             -> draw brief click-pulse ring at physical (x, y)
  annotate_rect <x1> <y1> <x2> <y2> <ttl> <color> [label]   -> highlight a box with optional caption
  annotate_circle <cx> <cy> <r> <ttl> <color> [label]       -> circle a point with optional caption
  clear_annotations                                         -> remove all active annotations
  quit                                                      -> close overlay cleanly
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import os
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
WM_DISPLAYCHANGE = 0x007E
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
user32.MoveWindow.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL)
user32.MoveWindow.restype = wintypes.BOOL
MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
)
user32.EnumDisplayMonitors.argtypes = (wintypes.HDC, ctypes.POINTER(wintypes.RECT), MONITORENUMPROC, wintypes.LPARAM)
user32.EnumDisplayMonitors.restype = wintypes.BOOL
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
gdi32.Rectangle.argtypes = (wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int)
gdi32.Rectangle.restype = wintypes.BOOL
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


ANNOTATION_COLORS: dict[str, tuple[int, int]] = {
    "amber": (_rgb(245, 158, 11), _rgb(180, 83, 9)),
    "red": (_rgb(239, 68, 68), _rgb(185, 28, 28)),
    "green": (_rgb(34, 197, 94), _rgb(21, 128, 61)),
    "blue": (_rgb(59, 130, 246), _rgb(29, 78, 216)),
    "cyan": (_rgb(6, 182, 212), _rgb(14, 116, 144)),
}


def _get_display_geometry() -> tuple[int, int, int, int, int, int, list[tuple[int, int, int, int]]]:
    pw = int(user32.GetSystemMetrics(0)) or 1920
    ph = int(user32.GetSystemMetrics(1)) or 1080
    vx = int(user32.GetSystemMetrics(76))  # SM_XVIRTUALSCREEN
    vy = int(user32.GetSystemMetrics(77))  # SM_YVIRTUALSCREEN
    vw = int(user32.GetSystemMetrics(78)) or pw  # SM_CXVIRTUALSCREEN
    vh = int(user32.GetSystemMetrics(79)) or ph  # SM_CYVIRTUALSCREEN
    monitors: list[tuple[int, int, int, int]] = []

    @MONITORENUMPROC
    def _cb(_hmon: int, _hdc: int, lprect: Any, _lparam: int) -> bool:
        r = lprect.contents
        if (r.right - r.left) > 0 and (r.bottom - r.top) > 0:
            monitors.append((int(r.left), int(r.top), int(r.right), int(r.bottom)))
        return True

    try:
        user32.EnumDisplayMonitors(None, None, _cb, 0)
    except Exception:
        pass
    if not monitors:
        monitors = [(0, 0, pw, ph)]
    return pw, ph, vx, vy, vw, vh, monitors


def main() -> None:
    if hasattr(sys.stdin, "reconfigure"):
        try:
            sys.stdin.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = argparse.ArgumentParser()
    parser.add_argument("--border", type=int, default=6)
    parser.add_argument("--timeout", type=float, default=25.0)
    parser.add_argument("--label", type=str, default="● AI DESKTOP CONTROL")
    parser.add_argument("--no-border", action="store_true")
    args = parser.parse_args()

    pw, ph, vx, vy, vw, vh, monitors = _get_display_geometry()
    border = max(2, args.border)

    key_color = _rgb(1, 1, 1)
    red_outer = _rgb(235, 38, 38)
    red_inner = _rgb(255, 100, 100)
    badge_bg = _rgb(205, 24, 24)
    pulse_color = _rgb(255, 65, 65)
    white = _rgb(255, 255, 255)

    # Cache static GDI resources once instead of recreating on every WM_PAINT
    bg_brush = gdi32.CreateSolidBrush(key_color)
    outer_brush = gdi32.CreateSolidBrush(red_outer)
    inner_brush = gdi32.CreateSolidBrush(red_inner)
    badge_brush = gdi32.CreateSolidBrush(badge_bg)
    font = gdi32.CreateFontW(-15, 0, 0, 0, 700, 0, 0, 0, 0, 0, 0, 5, 0, "Segoe UI")

    lock = threading.Lock()
    state: dict[str, object] = {
        "last_ping": time.monotonic(),
        "label": args.label,
        "show_border": not args.no_border,
        "pulses": [],       # list of (x, y, created_ts)
        "annotations": [],  # list of dicts: {kind, coords, color, label, expires_at}
    }

    def wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        nonlocal pw, ph, vx, vy, vw, vh, monitors
        if msg == WM_DISPLAYCHANGE:
            pw, ph, vx, vy, vw, vh, monitors = _get_display_geometry()
            user32.MoveWindow(hwnd, vx, vy, vw, vh, True)
            user32.InvalidateRect(hwnd, None, False)
            return 0

        if msg == WM_PAINT:
            ps = PAINTSTRUCT()
            hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
            try:
                with lock:
                    label = str(state["label"])
                    show_border = bool(state["show_border"])
                    now = time.monotonic()
                    pulses = [(px, py, ts) for (px, py, ts) in state["pulses"] if now - ts < 0.55]  # type: ignore[index]
                    state["pulses"] = pulses
                    annotations = [a for a in state["annotations"] if float(a["expires_at"]) > now]  # type: ignore[index]
                    state["annotations"] = annotations

                full = wintypes.RECT(0, 0, vw, vh)
                user32.FillRect(hdc, ctypes.byref(full), bg_brush)

                if show_border:
                    inner_t = 2
                    for ml, mt, mr, mb in monitors:
                        ox, oy = ml - vx, mt - vy
                        mw, mh = mr - ml, mb - mt
                        for r in (
                            wintypes.RECT(ox, oy, ox + mw, oy + border),
                            wintypes.RECT(ox, oy + mh - border, ox + mw, oy + mh),
                            wintypes.RECT(ox, oy, ox + border, oy + mh),
                            wintypes.RECT(ox + mw - border, oy, ox + mw, oy + mh),
                        ):
                            user32.FillRect(hdc, ctypes.byref(r), outer_brush)

                        for r in (
                            wintypes.RECT(ox + border, oy + border, ox + mw - border, oy + border + inner_t),
                            wintypes.RECT(ox + border, oy + mh - border - inner_t, ox + mw - border, oy + mh - border),
                            wintypes.RECT(ox + border, oy + border, ox + border + inner_t, oy + mh - border),
                            wintypes.RECT(ox + mw - border - inner_t, oy + border, ox + mw - border, oy + mh - border),
                        ):
                            user32.FillRect(hdc, ctypes.byref(r), inner_brush)

                    # Dynamic top-center status pill on primary monitor
                    pox, poy = -vx, -vy
                    pill_w = max(220, min(520, len(label) * 9 + 40))
                    pill_h = 26
                    px = pox + (pw - pill_w) // 2
                    pill = wintypes.RECT(px, poy + border, px + pill_w, poy + border + pill_h)
                    user32.FillRect(hdc, ctypes.byref(pill), badge_brush)

                    old_font = gdi32.SelectObject(hdc, font)
                    gdi32.SetBkMode(hdc, TRANSPARENT_BK)
                    gdi32.SetTextColor(hdc, white)
                    user32.DrawTextW(hdc, label, -1, ctypes.byref(pill), DT_CENTER | DT_VCENTER | DT_SINGLELINE)
                    gdi32.SelectObject(hdc, old_font)

                # On-screen visual annotations (highlight boxes / circles + callout labels across all monitors)
                if annotations:
                    null_brush = gdi32.GetStockObject(NULL_BRUSH)
                    old_font = gdi32.SelectObject(hdc, font)
                    gdi32.SetBkMode(hdc, TRANSPARENT_BK)
                    gdi32.SetTextColor(hdc, white)
                    for ann in annotations:
                        stroke_col, fill_col = ANNOTATION_COLORS.get(str(ann["color"]), ANNOTATION_COLORS["amber"])
                        pen = gdi32.CreatePen(PS_SOLID, 4, stroke_col)
                        old_b = gdi32.SelectObject(hdc, null_brush)
                        old_p = gdi32.SelectObject(hdc, pen)
                        kind = ann["kind"]
                        coords = ann["coords"]
                        if kind == "rect":
                            x1, y1, x2, y2 = coords[0] - vx, coords[1] - vy, coords[2] - vx, coords[3] - vy
                            gdi32.Rectangle(hdc, x1, y1, x2, y2)
                            anchor_x, anchor_y, bottom_y = x1, y1, y2
                        else:
                            cx, cy, rad = coords[0] - vx, coords[1] - vy, coords[2]
                            gdi32.Ellipse(hdc, cx - rad, cy - rad, cx + rad, cy + rad)
                            anchor_x, anchor_y, bottom_y = cx - rad, cy - rad, cy + rad
                        gdi32.SelectObject(hdc, old_p)
                        gdi32.SelectObject(hdc, old_b)
                        gdi32.DeleteObject(pen)

                        cap = str(ann.get("label") or "").strip()
                        if cap:
                            cap_w = max(90, min(460, len(cap) * 9 + 24))
                            cap_h = 26
                            lx = max(border + 4, min(vw - cap_w - border - 4, anchor_x))
                            ly = anchor_y - cap_h - 6
                            if ly < border + 4:
                                ly = bottom_y + 6
                            ly = max(border + 4, min(vh - cap_h - border - 4, ly))
                            cap_rect = wintypes.RECT(lx, ly, lx + cap_w, ly + cap_h)
                            cap_brush = gdi32.CreateSolidBrush(fill_col)
                            try:
                                user32.FillRect(hdc, ctypes.byref(cap_rect), cap_brush)
                                user32.DrawTextW(hdc, cap, -1, ctypes.byref(cap_rect), DT_CENTER | DT_VCENTER | DT_SINGLELINE)
                            finally:
                                gdi32.DeleteObject(cap_brush)
                    gdi32.SelectObject(hdc, old_font)

                # Click pulse rings (virtual-desktop aware)
                if pulses:
                    null_brush = gdi32.GetStockObject(NULL_BRUSH)
                    old_b = gdi32.SelectObject(hdc, null_brush)
                    for cx, cy, ts in pulses:
                        age = now - ts
                        radius = int(10 + age * 48)
                        lcx, lcy = cx - vx, cy - vy
                        pen = gdi32.CreatePen(PS_SOLID, 3, pulse_color)
                        old_p = gdi32.SelectObject(hdc, pen)
                        gdi32.Ellipse(hdc, lcx - radius, lcy - radius, lcx + radius, lcy + radius)
                        gdi32.SelectObject(hdc, old_p)
                        gdi32.DeleteObject(pen)
                    gdi32.SelectObject(hdc, old_b)
            finally:
                user32.EndPaint(hwnd, ctypes.byref(ps))
            return 0

        if msg == WM_TIMER:
            with lock:
                now = time.monotonic()
                idle = now - float(state["last_ping"])  # type: ignore[arg-type]
                has_pulses = bool(state["pulses"])
                anns = state["annotations"]  # type: ignore[assignment]
                expired_anns = any(float(a["expires_at"]) <= now for a in anns)  # type: ignore[union-attr]
                has_anns = bool(anns)
            if args.timeout > 0 and idle > args.timeout and not has_anns:
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                return 0
            if has_pulses or expired_anns:
                user32.InvalidateRect(hwnd, None, False)
            return 0

        if msg == WM_DESTROY:
            for obj in (bg_brush, outer_brush, inner_brush, badge_brush, font):
                try:
                    gdi32.DeleteObject(obj)
                except Exception:
                    pass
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
        vx, vy, vw, vh, None, None, hinst, None,
    )
    if not hwnd:
        sys.exit(1)

    user32.SetLayeredWindowAttributes(hwnd, key_color, 238, LWA_COLORKEY | LWA_ALPHA)
    if os.environ.get("WINDOWS_DESKTOP_OVERLAY_CAPTURE", "") != "1":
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
                elif low.startswith("border "):
                    mode = low.split(None, 1)[1].strip()
                    with lock:
                        state["last_ping"] = time.monotonic()
                        state["show_border"] = mode in ("on", "1", "true", "show")
                    user32.InvalidateRect(hwnd, None, False)
                elif low == "clear_annotations":
                    with lock:
                        state["last_ping"] = time.monotonic()
                        state["annotations"] = []
                    user32.InvalidateRect(hwnd, None, False)
                elif low.startswith("annotate_rect "):
                    parts = line.split(None, 7)
                    if len(parts) >= 7:
                        try:
                            x1, y1 = int(float(parts[1])), int(float(parts[2]))
                            x2, y2 = int(float(parts[3])), int(float(parts[4]))
                            ttl = max(0.5, min(30.0, float(parts[5])))
                            col = parts[6].lower()
                            cap = parts[7].strip()[:64] if len(parts) > 7 else ""
                            with lock:
                                state["last_ping"] = time.monotonic()
                                state["annotations"].append({  # type: ignore[union-attr]
                                    "kind": "rect",
                                    "coords": (x1, y1, x2, y2),
                                    "color": col,
                                    "label": cap,
                                    "expires_at": time.monotonic() + ttl,
                                })
                            user32.InvalidateRect(hwnd, None, False)
                        except ValueError:
                            pass
                elif low.startswith("annotate_circle "):
                    parts = line.split(None, 6)
                    if len(parts) >= 6:
                        try:
                            cx, cy = int(float(parts[1])), int(float(parts[2]))
                            rad = max(8, min(300, int(float(parts[3]))))
                            ttl = max(0.5, min(30.0, float(parts[4])))
                            col = parts[5].lower()
                            cap = parts[6].strip()[:64] if len(parts) > 6 else ""
                            with lock:
                                state["last_ping"] = time.monotonic()
                                state["annotations"].append({  # type: ignore[union-attr]
                                    "kind": "circle",
                                    "coords": (cx, cy, rad),
                                    "color": col,
                                    "label": cap,
                                    "expires_at": time.monotonic() + ttl,
                                })
                            user32.InvalidateRect(hwnd, None, False)
                        except ValueError:
                            pass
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
