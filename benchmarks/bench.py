#!/usr/bin/env python3
"""
Reproducible local latency benchmark for windows-desktop-mcp.
Measures real Win32 / UIA / OCR / JSON-RPC timings on the host machine.
Usage: python benchmarks/bench.py
"""

from __future__ import annotations

import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))
import windows_desktop_mcp as mcp


def _bench(fn, runs: int = 10, warmup: int = 2) -> tuple[float, float]:
    for _ in range(warmup):
        fn()
    samples: list[float] = []
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    return statistics.median(samples), min(samples)


def _bench_mcp_stdio(runs: int = 20) -> tuple[float, float]:
    server_path = os.path.join(ROOT, "server", "windows_desktop_mcp.py")
    proc = subprocess.Popen(
        [sys.executable, "-u", server_path],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
    )
    assert proc.stdin is not None and proc.stdout is not None
    try:
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n")
        proc.stdin.flush()
        proc.stdout.readline()

        samples: list[float] = []
        for i in range(runs):
            t0 = time.perf_counter()
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i + 2, "method": "ping", "params": {}}) + "\n")
            proc.stdin.flush()
            proc.stdout.readline()
            samples.append((time.perf_counter() - t0) * 1000.0)
        return statistics.median(samples), min(samples)
    finally:
        try:
            proc.stdin.close()
            proc.wait(timeout=2.0)
        except Exception:
            proc.terminate()


def main() -> None:
    sw = int(mcp.user32.GetSystemMetrics(0))
    sh = int(mcp.user32.GetSystemMetrics(1))
    print(f"Host: {platform.system()} {platform.release()} ({platform.version()}) | Python {platform.python_version()} | Screen {sw}x{sh}\n")

    results: list[tuple[str, float, float, str]] = []

    med, mn = _bench(lambda: mcp._bitblt_grab(100, 100, 64, 64), runs=20)
    results.append(("Click-patch capture (`BitBlt` 64x64)", med, mn, "Used for click-change verification"))

    med, mn = _bench(lambda: mcp._capture_screenshot(max_width=1280, quality=80), runs=8)
    results.append(("Full-screen JPEG (`1280px` resize + encode)", med, mn, f"From {sw}x{sh} primary display"))

    med, mn = _bench(lambda: mcp._list_windows(include_untitled=False), runs=15)
    results.append(("Window enumeration (`EnumWindows`)", med, mn, "Visible top-level windows + process names"))

    med, mn = _bench(lambda: mcp.UIA.query({"op": "tree", "hwnd": 0, "max_nodes": 80, "max_depth": 10, "interactive_only": True}), runs=8, warmup=2)
    results.append(("Warm UIA `CacheRequest` query", med, mn, "Persistent PowerShell worker (`uia_worker.ps1`)"))

    with tempfile.TemporaryDirectory() as tmp:
        img_path = os.path.join(tmp, "bench_ocr.bmp")
        img = Image.new("RGB", (640, 200), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        draw.text((20, 30), "SETTINGS  NETWORK  PROXY  SAVE CHANGES", fill=(0, 0, 0))
        img = img.resize((1280, 400), Image.Resampling.NEAREST)
        img.save(img_path, format="BMP")
        med, mn = _bench(lambda: mcp.OCR.recognize(img_path), runs=6, warmup=2)
        results.append(("Warm local OCR (`Windows.Media.Ocr` BMP)", med, mn, "1280x400 uncompressed BMP, zero pip deps"))

    med, mn = _bench_mcp_stdio(runs=25)
    results.append(("MCP stdio JSON-RPC `ping` round-trip", med, mn, "Pure stdlib stdio transport"))

    print("| Operation | Median (ms) | Best (ms) | Notes |")
    print("|---|---:|---:|---|")
    for name, med_ms, min_ms, note in results:
        print(f"| {name} | {med_ms:.1f} | {min_ms:.1f} | {note} |")

    mcp.UIA.stop()
    mcp.OCR.stop()


if __name__ == "__main__":
    main()
