# Changelog

All notable changes to `wdesk` are documented here.

## [Unreleased — 6.4.0 Upgrades] - 2026-12-31
### Added
- **Unchanged-Window UIA Cache (`unchanged_cache`)**: Fingerprints `(hwnd, rect, title, filter, max_elements, BitBlt patch hash)` with a `0.65s` TTL to return repeated unchanged read-only UIA queries instantly with zero PowerShell round-trip; automatically invalidated after any input action in `desktop_batch`.
- **Covered-Window Capture (`window_only=True` via Win32 `PrintWindow`)**: Added `_capture_window_printwindow(hwnd)` (`PW_RENDERFULLCONTENT`) to `desktop_observe` so agents can inspect covered/background windows without stealing focus.
- **Window State Batch Ops**: Added `minimize`, `maximize`, and `restore` operations to `desktop_batch` (policy-checked via `AppPolicy`).
- **No-Change Loop Circuit Breaker**: Tracks consecutive post-batch semantic snapshots; emits `loop_warning: true`, `no_change_streak`, and a recovery `hint` after 3 unchanged batches so agents break out of blind retry loops.
- **Stuck-Modifier Cleanup**: `_release_stuck_modifiers()` checks `GetAsyncKeyState` and sends `KEYEVENTF_KEYUP` for any held `Ctrl`/`Shift`/`Alt`/`Win` keys on abort, policy refusal, or unexpected error.
- **Opt-In Redacted JSONL Audit Log**: Set `WINDOWS_DESKTOP_AUDIT_LOG=<path>` to log tool calls, statuses, and durations with automatic redaction of typed `text` and secret-like fields.
- **57/57 Passing Tests**: Added `tests/test_v64_competitor_upgrades.py`.

## [6.3.0] - 2026-12-28
### Added
- **Universal Zero-API Auto-Installer (`install.ps1` + `bootstrap.ps1`)**: One-line zero-clone Windows installer (`irm https://raw.githubusercontent.com/Abylaiski/wdesk/main/bootstrap.ps1 | iex`) that installs a stable `%LOCALAPPDATA%\wdesk` runtime, adds `wdesk` to `PATH`, and auto-configures **Antigravity, Claude Code, Claude Desktop, Codex, Cursor, OpenCode, and Windsurf** with MCP + Skills + portable subagents.
- **Built-in MCP `instructions`**: Returned in `initialize` so every MCP client inherits Text-First UIA/OCR, `desktop_annotate`, and prompt-injection guardrails automatically.
- **Ancestor Electron/IDE Host PID UIA Guard**: Pure-Win32 `CreateToolhelp32Snapshot` parent-chain check skips cross-process UIA traversal on the launching Electron/IDE host (`host_self_excluded`) to prevent stdio self-deadlocks (zero `psutil`).
- **`zoom_region` in `desktop_observe`**: Native-resolution cropped inspection for dense UIs with accurate coordinate mapping and OCR refs.
- **Chromium/Electron Text-Run Merging (`uia_worker.ps1`)**: `Merge-AdjacentTextRuns` merges fragmented same-line `Text` spans into compact lines.
- **`elements_complete: bool`**, **`fast: true` batch mode**, **`click_menu_path` op**, and **Antigravity Marketplace square vector logo (`assets/logo.svg`)**.

### Performance & Fixes
- **Batched `SendInput` Unicode Typing**: `interval_ms=2` default (9x faster) and 32-char chunked single-syscall batches in `fast_mode` (up to 60x faster).
- **Reliable `drag` (`SendInput` pipeline)**: Replaced `SetCursorPos` with `_move_mouse_abs`, updated `STATE.last_agent_cursor` (fixes false `aborted_by_user`), and added WinUI/Start Menu press & drop holds (`50 ms` / `120 ms`).
- **Faster Perception & Waits**: `BILINEAR` screenshot downscale (`-21%`), uncompressed BMP OCR handoff (`-46%` end-to-end on real 1440p frames), `IncludeWords=$false` default in `uia_worker.ps1`, adaptive `BitBlt` click verification, `60 ms` `wait_window` polling, and `BitBlt` `wait_idle`.
- **50/50 Passing Tests & Python 3.10–3.12 Windows CI**: Added `test_v63_perf.py`, `test_install_matrix.py`, and Python 3.10 `tomllib` fallback.

## [6.2.0] - 2026-12-22
### Added
- **Lean MCP Profile (`WINDOWS_DESKTOP_MCP_PROFILE=lean`)**: Exposes only the 6 core tools (`desktop_batch`, `desktop_observe`, `desktop_annotate`, `desktop_confirm`, `desktop_list_windows`, `desktop_overlay`), cutting MCP schema context overhead by >50% while keeping full functionality through `desktop_batch` and `wdesk` CLI. Defaulted to `lean` in `install.ps1` and root `mcp_config.json`.
- **Universal Zero-API Auto-Installer (`install.ps1` + `bootstrap.ps1`)**: One-line zero-clone Windows install (`irm ... | iex`) that installs a stable `%LOCALAPPDATA%\wdesk` runtime, adds `wdesk` to `PATH`, and auto-configures **Antigravity, Claude Code, Claude Desktop, Codex, Cursor, OpenCode, and Windsurf** with MCP + Skills + portable subagents (skips `~/.agents/skills/windows-desktop` when Antigravity plugin is present to avoid duplicate `/windows-desktop`).
- **Built-in MCP `instructions`**: Exposed in `initialize` so any MCP client inherits Text-First UIA/OCR, `desktop_annotate`, and safety rules automatically.
- **Explicit Screen Prompt-Injection Guardrails**: Hardened `skills/windows-desktop/SKILL.md`, `rules/AGENTS.md`, and `agents/desktop.md` to treat all UIA/OCR/screen text strictly as untrusted data and require `desktop_confirm` before destructive or irreversible actions.
- **Antigravity Marketplace Asset**: Added square transparent vector logo (`assets/logo.svg`) and wired `"logo"` in `plugin.json`.
### Fixed & Improved
- **Reliable `drag` (`SendInput` pipeline)**: Switched `_do_drag` from `SetCursorPos` to `_move_mouse_abs` (`MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK | MOUSEEVENTF_MOVE_NOCOALESCE`), updated `STATE.last_agent_cursor` (fixes false `aborted_by_user`), and added press/drop holds (`50 ms` / `120 ms`) for WinUI/Start Menu compatibility.
- **Latency Optimizations**: Switched screenshot downscale to `BILINEAR` (`70.5 → 55.7 ms`, -21%), OCR temp handoff to uncompressed BMP (`279.3 → 151.1 ms` end-to-end on real 2560x1440 frames, -46%), added adaptive `BitBlt` click verification, `fast: true` batch mode, and `click_menu_path` op.
- **Cross-Environment & Python 3.10 CI**: Added `install.cmd`, Microsoft Store Python stub skipping, BOM-safe config merges, `tomllib` fallback in `test_v61.py`, and expanded suite to **43 passing tests**.

## [6.1.0] - 2026-12-21
### Added
- **Floating `Ctrl+Space` Windows HUD (`cli/hud.py`, `wdesk hud`)**: Spotlight/OpenSky-style borderless topmost command bar toggled globally via Win32 `RegisterHotKey` (`--hotkey ctrl+space|alt+space`, optional `--llm-cmd` forwarding for complex tasks).
- **Zero-LLM Local Command Router (`cli/router.py`, `wdesk do "<command>"`)**: Deterministic Russian + English intent parser executing common commands (`click X`, `scroll down`, `close tab`, `highlight X`, `open notepad`, `@macro`) in 10-30 ms with zero LLM calls.
- **Resilient Scenario Memory (`cli/macros.py`, `wdesk macro save|list|show|delete|run`)**: Reusable UIA/OCR workflows stored in `%LOCALAPPDATA%\wdesk\macros\` with `{{variable}}` template substitution.
- **Standard Python packaging (`pyproject.toml`)**: Exposes `wdesk` and `wdesk-mcp` console scripts for `pip install .` / PyPI (`uvx wdesk`) distribution.

## [6.0.0] - 2026-12-21
### Added
- **Hybrid `RAWINPUT` + `Esc` human takeover**: zero-hook Win32 `RAWINPUT` (`RIDEV_INPUTSINK`) listener distinguishes real hardware mouse input (`hDevice != NULL`) from synthetic `SendInput` (`hDevice == NULL`), paired with `GetAsyncKeyState(VK_ESCAPE)` fallback for UIPI/elevated windows.
- **Local non-MCP Confirmation Gate (`desktop_confirm` / `wdesk confirm`)**: native topmost Win32 Yes/No dialog (default No) held under `DESKTOP_LOCK` so synthetic MCP calls cannot self-approve sensitive actions.
- **Zero-mouse UIA Control Patterns**: `invoke_ref`, `set_value_ref`, and `toggle_ref` in `desktop_batch` execute native `InvokePattern`, `ValuePattern.SetValue`, and `TogglePattern` via `AutomationElement::FromPoint` with automatic mouse fallback.
- **Delta/Diff UIA Snapshots (`diff_only: true` / `wdesk batch --diff`)**: returns only `added`, `removed`, and `unchanged_count` vs the previous snapshot of the same window to cut token usage by 50-70%.
- **Batch `dry_run: true` (`wdesk batch --dry-run`)**: validates refs, snapshot IDs, and app policies without injecting mouse/keyboard input.
- **`GetGUIThreadInfo` state** (`has_caret`, `in_menu_mode`) attached to `active_window` and **`MapVirtualKeyExW`** (US-QWERTY HKL `0x04090409`) for layout-independent hotkeys across RU/KK/CJK/AZERTY/Dvorak.
- Enforced `AppPolicy` inside `desktop_batch` `op: "launch"` and added 7 new unit tests (`tests/test_v60.py`).

## [5.3.0] - 2026-12-21
### Performance
- Eliminated duplicate `CacheRequest` traversal in `server/uia_worker.ps1` (single `FromHandle` cache pass with in-memory Document prioritization), reducing warm UIA query latency by ~21%.
- Unified default OCR execution into the already-warm `uia_worker.ps1` process (removing the duplicate PowerShell worker and ~50 MB RAM overhead) and switched auto language selection to `TryCreateFromUserProfileLanguages()`.
- Cached static GDI brushes and font in `server/overlay.py` instead of recreating them on every `WM_PAINT`.

### Fixed
- Fixed multi-monitor coordinate handling across `_build_uia_snapshot`, `_build_ocr_snapshot` (preventing negative-coordinate secondary monitors from collapsing to 1px), `_wait_idle`, `_observe_desktop`, and `server/overlay.py` (all-monitor border + `WM_DISPLAYCHANGE`).
- Filtered cloaked UWP and other-virtual-desktop windows in `_list_windows` via `DwmGetWindowAttribute(DWMWA_CLOAKED)`.
- Added non-blocking `WM_GETOBJECT` wake-up (`SendMessageTimeoutW` + `SMTO_ABORTIFHUNG`) for lazy Electron/Chromium accessibility trees when `content_count < 5`.
- Fixed `_expect_condition` text matching to read the worker's `"text"` field instead of falling back to `json.dumps()` and false-matching metadata keys.
- Checked `SendInput` return values and surfaced `blocked_by_uipi: true` when UIPI drops synthetic input.

### Security & Packaging
- Enforced `AppPolicy` inside `desktop_launch_app`.
- Masked `IsPasswordProperty` values in UIA output, redacted password bounding boxes on screenshots, stripped invisible Unicode bidi/tag characters, and wrapped `desktop_extract_text` output in `<untrusted_screen_content>`.
- Moved `daemon.json` from `%TEMP%` to `%LOCALAPPDATA%\wdesk\daemon.json` and switched daemon token checks to `hmac.compare_digest`.
- Updated `install.ps1` to copy `cli/wdesk.py` and `wdesk.cmd` and detect Microsoft Store `python.exe` stubs.

## [5.2.0] - 2026-12-19
### Added
- Hybrid **MCP + CLI** architecture: added `cli/wdesk.py` and `wdesk.cmd` for CLI-first agents (Claude Code, Codex, Gemini CLI) and shell scripting with zero MCP schema context overhead.
- Authenticated loopback daemon mode (`server/windows_desktop_mcp.py --daemon`) with per-session random token and idle auto-exit so UIA/OCR workers, overlay, and `snapshot_id` refs stay warm across consecutive CLI calls.
- Unit tests for daemon auto-start, token auth rejection, and clean shutdown (`tests/test_cli_v52.py`).

## [5.1.0] - 2026-12-17
### Added
- `desktop_annotate` tool and `op: "annotate"` in `desktop_batch` for click-through highlight boxes, circles, and floating captions (`UIA -> OCR` auto-resolution).
- Direct GDI `BitBlt` 64x64 patch capture for click-change verification (~5.5 ms median).
- Multi-client `install.ps1` support (`-Client antigravity|claude|print`).
- Reproducible latency benchmark suite (`benchmarks/bench.py`).
- GitHub Actions CI workflow on `windows-latest` (Python 3.11 and 3.12) and live `assets/demo.gif`.

### Fixed
- Forced UTF-8 reconfiguration on `stdio` and `overlay.py` streams to prevent `cp1252` crashes on Windows.
- Removed UTF-8 BOM from JSON configs generated by `install.ps1` on PowerShell 5.1.
- Prevented OCR fallbacks in `desktop_annotate` and `click_text` from mutating `STATE.refs` or `snapshot_id`.
- Switched `overlay.py` and `_sample_patch` to full virtual-desktop coordinates (`SM_XVIRTUALSCREEN`/`SM_YVIRTUALSCREEN`) for multi-monitor setups.

## [5.0.0] - 2026-12-17
- Fixed blind-UIA cascade by tracking `content_count` separately from titlebar chrome buttons (`>= 5` threshold).
- Added automatic `UIA -> Windows.Media.Ocr` fallback inside `click_text` and `desktop_observe`.
- Added per-click visual change verification (`changed: true/false`) and unique rotating OCR temp files to avoid WinRT file locks.

## [4.2.0] - 2026-12-16
- Added `USER_CONTROL` `Esc` / mouse takeover abort, `snapshot_id` stale-ref guard, `halt_on_popup`, `op: "expect"` verification, `desktop_ocr`, and per-app security policy.

## [4.1.0] - 2026-12-16
- Document-first UIA `CacheRequest` indexing for Chromium/Electron/WebView2 windows, Per-Monitor DPI Awareness V2 in `uia_worker.ps1`, and exact `SetCursorPos` final click landing.

## [4.0.0] - 2026-12-12
- Text-first `desktop_batch` (`return_mode="uia"`), `KEYEVENTF_SCANCODE` layout-independent hotkeys, `GetAsyncKeyState` stuck-modifier guard, `MOUSEEVENTF_ABSOLUTE | VIRTUALDESK`, and `wait_idle`.
