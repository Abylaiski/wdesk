# windows-desktop-mcp

A local Windows desktop control plugin and stdio MCP server for Google Antigravity (and any MCP-compatible client).

Built for live GUI automation on Windows 10/11 without Playwright, Selenium, or heavy third-party automation frameworks. The server talks directly to Win32 (`ctypes`), Windows UI Automation (`.NET UIAutomationClient`), and GDI/Pillow.

## Why this exists

Most desktop automation MCP servers take a full-screen screenshot after every single click, send virtual-key events that break on non-Latin keyboard layouts, and guess coordinates from downscaled images. On a 1440p/4K display, that turns simple multi-step workflows into slow, error-prone loops.

`windows-desktop-mcp` fixes the main bottlenecks:

- **Text-first batching (`desktop_batch`)**: Executes multi-step sequences (`focus`, `click_ref`, `type_ref`, `click_text`, `key`, `scroll`, `wait_window`, `wait_idle`, `expect`) in one RPC call and returns a compact UIA element index (`[1..N]`) instead of offloading an image on every step. Uses a tiered perception cascade: UIA -> local `Windows.Media.Ocr` -> screenshot fallback.
- **Document-first cached UIA (`uia_worker.ps1`) + local OCR (`ocr_worker.ps1`)**: Keeps persistent PowerShell workers running over stdin/stdout pipes. UIA uses `CacheRequest` (`TreeScope.Subtree`, `AutomationElementMode.None`) finishing warm queries in ~40-70 ms, indexing the `Document` subtree first in Chromium/Electron/WebView2. When a window exposes 0 UIA nodes (Canvas, RDP, custom UI), `Windows.Media.Ocr` extracts clickable `[1..N]` text refs locally with zero extra pip packages.
- **Snapshot-bound refs, `expect` verification, and popup guard**: Every observation increments `snapshot_id` so `click_ref`/`type_ref` refuse stale refs. `desktop_batch` supports `op: "expect"` (explicit `confirmed` vs `unverified` vs `sent` statuses) and `halt_on_popup` (stops the batch if an unexpected dialog steals foreground focus mid-run).
- **Physical takeover (`USER_CONTROL`), `Esc` kill-switch, and per-app policy**: Serializes desktop mutations behind a lock, aborts immediately (`aborted_by_user`) if the human grabs the mouse (>65 px drift) or presses `Esc`, and blocks input injection into protected processes (`CredentialUIBroker.exe`, `consent.exe`, password managers, plus `WINDOWS_DESKTOP_BLOCKED_PROCESSES` / `WINDOWS_DESKTOP_READONLY_PROCESSES` env overrides).
- **Layout-independent input (`SendInput`)**: Uses hardware scan codes (`KEYEVENTF_SCANCODE` via `MapVirtualKeyW`) for hotkeys so `Ctrl+C`, `Ctrl+L`, `Ctrl+T`, etc. work the same on Cyrillic and Latin layouts, `KEYEVENTF_UNICODE` for text entry, and `GetAsyncKeyState` to guard against stuck modifiers.
- **DPI-aware mouse & exact landing**: Both the Python server and the PowerShell UIA worker enable Per-Monitor DPI Awareness V2 (`SetProcessDpiAwarenessContext(-4)`). Cursor movement glides via `MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK` and lands with exact `SetCursorPos` before clicking.
- **Live visual indicator (`overlay.py`)**: A click-through `WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_NOACTIVATE` Win32 window draws a red border around the monitor, a top-center status pill, and brief click pulse rings while the agent is active. Excluded from screen capture via `WDA_EXCLUDEFROMCAPTURE`.

## Requirements

- Windows 10 (2004+) or Windows 11
- Python 3.10+
- `Pillow` (`pip install Pillow`) - the only external Python dependency; JSON-RPC 2.0 MCP stdio is implemented directly in stdlib

## Installation (Antigravity)

```powershell
git clone https://github.com/Abylaiski/windows-desktop-mcp.git
cd windows-desktop-mcp
.\install.ps1
```

`install.ps1` installs `Pillow` if missing, copies the plugin bundle into `%USERPROFILE%\.gemini\config\plugins\windows-desktop\`, and writes `mcp_config.json` with your local path.

After running the script, enable or toggle `windows-desktop` in Antigravity's Customizations view. The plugin ships:
- `server/windows_desktop_mcp.py` - stdio MCP server (18 tools)
- `server/uia_worker.ps1` - persistent UIA `CacheRequest` worker
- `server/ocr_worker.ps1` - persistent `Windows.Media.Ocr` fallback worker
- `server/overlay.py` - click-through Win32 border & click-pulse overlay
- `agents/desktop.md` - dedicated `desktop` subagent (intended to run on `flash` for fast GUI loops)
- `skills/windows-desktop/SKILL.md` + `references/windows_internals.md` - operating guide and Windows 11 shortcuts/URIs
- `rules/AGENTS.md` - always-on safety and visual-first rules

### Standalone MCP usage (Claude Desktop, Cursor, etc.)

Point your MCP client's stdio config to `server/windows_desktop_mcp.py`:

```json
{
  "mcpServers": {
    "windows-desktop-mcp": {
      "command": "python",
      "args": ["-u", "C:\\path\\to\\windows-desktop-mcp\\server\\windows_desktop_mcp.py"],
      "env": {
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1"
      }
    }
  }
}
```

## Tools

| Tool | Purpose |
|---|---|
| `desktop_batch` | Run a sequence of actions (`focus`, `launch`, `click_ref`, `type_ref`, `click_text`, `click`, `move`, `drag`, `scroll`, `type`, `key`, `wait`, `wait_window`, `wait_idle`, `expect`, `clipboard_set`) with `snapshot_id` guard, `halt_on_popup`, and `USER_CONTROL` abort. Defaults to `return_mode="uia"` (auto-cascades UIA -> OCR -> screenshot). |
| `desktop_ocr` | Run local `Windows.Media.Ocr` on the active window or region and return clickable `[1..N]` text refs + `snapshot_id`. |
| `desktop_observe` | Capture a Set-of-Mark screenshot with `[1..N]` UIA tags and return the matching element index. |
| `desktop_extract_text` | Read visible text from the active window via UIA (~40 ms). |
| `desktop_ui_tree` | Query UIA nodes with optional substring filter and depth/node limits. |
| `desktop_overlay` | Show/hide the red screen-edge overlay and update its status label. |
| `desktop_screenshot` | Raw or gridded (`50px`/`100px`) JPEG screenshot. |
| `desktop_click` / `desktop_move` / `desktop_drag` / `desktop_scroll` | Low-level mouse primitives (notched `±120` wheel events for WebView2/Electron compatibility). |
| `desktop_type` / `desktop_key` | Unicode typing and scan-code hotkey combinations. |
| `desktop_list_windows` / `desktop_focus_window` / `desktop_launch_app` | Window enumeration, foreground switching, and Shell launch. |
| `desktop_clipboard` / `desktop_wait` | UTF-16 clipboard get/set and timed wait. |

## Known Windows constraints

- **UIPI (User Interface Privilege Isolation)**: A non-elevated MCP server cannot inject input into elevated (Administrator) windows, UAC prompts, or `CredentialUIBroker.exe` (Windows Security / Windows Hello). Windows drops those `SendInput` events silently.
- **Canvas / DirectX apps**: Games and custom-rendered canvases do not expose UIA elements; `desktop_batch` falls back to screenshot mode in those windows.
- **Overlay auto-hide**: If a client crashes or forgets to pass `keep_overlay: false`, `overlay.py` closes itself automatically after 25 seconds of inactivity or when stdin closes.

## License

MIT - see [LICENSE](LICENSE).
