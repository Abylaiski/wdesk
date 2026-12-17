# Contributing

Pull requests and bug reports are welcome, especially for Windows 10/11 edge cases (multi-monitor mixed DPI, non-US keyboard layouts, WinRT OCR languages, Electron/WebView2 UIA quirks).

## Local Development

1. Clone the repository and install `Pillow`:
   ```powershell
   pip install -r requirements.txt
   ```
2. Run the test suite:
   ```powershell
   python -m unittest discover -s tests -v
   ```
3. Run the local latency benchmarks (optional):
   ```powershell
   python benchmarks/bench.py
   ```

## Guidelines

- Keep `Pillow` as the only external Python dependency so installation stays fast and portable.
- Any new `desktop_batch` operation or Win32 helper should include a unit test in `tests/`.
- Ensure `windows_desktop_mcp.py` and `overlay.py` work under non-UTF-8 Windows consoles (`PYTHONIOENCODING=cp1252`, `PYTHONUTF8=0`).
- Never bypass Windows UIPI, UAC, or credential/CAPTCHA boundaries.
