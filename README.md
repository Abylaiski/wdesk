<div align="center">

<img src="assets/logo.svg" alt="wdesk logo" width="84" height="84" />

<h1>wdesk</h1>

<p><strong>Native Windows 10/11 Computer-Use Engine for AI Agents</strong><br/>
9 ms cached UIA · Local WinRT OCR · 6-tool lean MCP (-47% schema) · Zero API keys</p>

<p>
  <a href="https://github.com/Abylaiski/wdesk/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/Abylaiski/wdesk/ci.yml?style=flat-square&logo=githubactions&logoColor=white&label=CI" alt="CI" /></a>
  <a href="https://github.com/Abylaiski/wdesk/releases/latest"><img src="https://img.shields.io/github/v/release/Abylaiski/wdesk?style=flat-square&color=2563eb&label=Release" alt="Latest Release" /></a>
  <img src="https://img.shields.io/badge/Windows-10%20%2F%2011-0078D6?style=flat-square&logo=windows&logoColor=white" alt="Windows 10/11" />
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
  <a href="tests"><img src="https://img.shields.io/badge/Tests-57%20passed-22c55e?style=flat-square" alt="57 tests passed" /></a>
  <a href="requirements.txt"><img src="https://img.shields.io/badge/Deps-Pillow%20only-f59e0b?style=flat-square" alt="Pillow only" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-10b981?style=flat-square" alt="MIT License" /></a>
</p>

<p>
  <a href="#quickstart">Quickstart</a> ·
  <a href="#why-wdesk">Why wdesk</a> ·
  <a href="#benchmarks">Benchmarks</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#security--prompt-injection-defense">Security</a> ·
  <a href="#tools">Tools</a> ·
  <a href="#faq">FAQ</a>
</p>

<br/>

<img src="assets/demo.gif" alt="Live Windows 11 recording: wdesk orchestrating Calculator via 9 ms UIA refs, click-through annotations, and bilingual EN/RU Unicode input in Notepad" width="840" />

</div>

---

**wdesk** gives your existing AI agent native Windows eyes and hands — built directly on Win32, `.NET UIAutomationClient`, `Windows.Media.Ocr`, and GDI `BitBlt` with **`Pillow` as the sole dependency** and **zero outbound network code**.

Works out of the box with **Google Antigravity**, **Claude Code**, **Claude Desktop**, **Codex**, **Cursor**, **OpenCode**, and **Windsurf** — using your host client's existing model and subscription.

---

## Quickstart

Install the local runtime (`%LOCALAPPDATA%\wdesk`), add `wdesk` to `PATH`, and auto-configure **MCP + Skills + Subagents** for every detected AI client on your PC in one line:

```powershell
irm https://raw.githubusercontent.com/Abylaiski/wdesk/main/bootstrap.ps1 | iex
```

Or from a local clone:

```powershell
git clone https://github.com/Abylaiski/wdesk.git
cd wdesk
.\install.cmd
```

<details>
<summary><strong>Target a specific AI client or print standalone MCP JSON</strong></summary>

```powershell
.\install.cmd -Client antigravity   # ~/.gemini/config/plugins/windows-desktop
.\install.cmd -Client claude-code   # ~/.claude.json + skills + desktop subagent
.\install.cmd -Client claude        # %APPDATA%\Claude\claude_desktop_config.json
.\install.cmd -Client codex         # ~/.codex/config.toml + ~/.codex/skills
.\install.cmd -Client cursor        # ~/.cursor/mcp.json + skills + desktop agent
.\install.cmd -Client opencode      # ~/.config/opencode/opencode.json + skills
.\install.cmd -Client windsurf      # ~/.codeium/windsurf/mcp_config.json
.\install.cmd -Client print         # Print MCP JSON without modifying any files
```

**Tip:** `install.cmd` bypasses Windows PowerShell `Restricted` ExecutionPolicy, skips Microsoft Store Python stubs, installs `Pillow`, enables the `lean` 6-tool profile, and ships built-in MCP `instructions` so even clients without skill folders behave consistently.

</details>

<details>
<summary><strong>CLI-first usage (zero MCP schema overhead, warm loopback daemon)</strong></summary>

```powershell
wdesk hud                               # Floating Ctrl+Space local command bar
wdesk do "click Save"                   # Zero-LLM RU/EN router (~10-30 ms)
wdesk windows                           # Fast EnumWindows list (0.6 ms)
wdesk observe                           # Set-of-Mark UIA/OCR snapshot
wdesk annotate --text "Seven"           # Click-through highlight without clicking
wdesk batch --diff --dry-run '[...]'    # Validate refs & policy before input
wdesk macro run calc_42                 # Replay resilient UIA/OCR macro
wdesk daemon stop                       # Stop warm loopback daemon
```

</details>

---

## Why wdesk

Most desktop MCP servers take a full-screen screenshot after every click, break hotkeys on non-Latin keyboard layouts, and deadlock Electron IDE hosts during UIA traversal. `wdesk` fixes the full stack natively:

| Pillar | What `wdesk` does |
|---|---|
| **Tiered Perception Cascade** | Defaults to `return_mode="uia"` (`CacheRequest` single-pass + `diff_only` delta snapshots cutting tokens by 50–70%), merges Chromium/Electron `Text` word-runs, reports `elements_complete`, and auto-cascades to local `Windows.Media.Ocr` → screenshot only when needed. |
| **Zero-Mouse Patterns & Batched Input** | Executes native UIA `InvokePattern`, `ValuePattern`, and `TogglePattern` without moving the cursor; supports batched Unicode `SendInput` in `fast: true` mode, WinUI-safe default pacing, `drag`, `click_menu_path`, `dry_run`, and `zoom_region` for dense UIs. |
| **Layout-Independent & DPI-Aware** | Uses US-QWERTY hardware scan codes (`MapVirtualKeyExW` + `KEYEVENTF_SCANCODE`) + `KEYEVENTF_UNICODE` so shortcuts work identically on Cyrillic, CJK, AZERTY, and Dvorak layouts under Per-Monitor DPI Awareness V2. |
| **Host Deadlock & Human Takeover Guards** | Auto-excludes launching Electron/IDE host PIDs (`CreateToolhelp32Snapshot`, zero `psutil`) to prevent stdio deadlocks; aborts immediately on physical mouse movement (`RAWINPUT` `hDevice != NULL`) or `Esc`. |
| **Click-Through Visual Guidance** | `desktop_annotate` draws highlight boxes, circles, and callout captions across all monitors by `ref`, `text`, or `rect` — excluded from screen capture (`WDA_EXCLUDEFROMCAPTURE`). |

---

## How it compares

| Capability | wdesk | OpenAI Skydive | Typical screenshot MCP |
|---|---|---|---|
| **Windows 10 / 11 Native Stack** | ✅ Win32 + UIA + WinRT OCR | ⚠️ ChatGPT Desktop only ($100–500/mo) | ⚠️ Partial / pixel-only |
| **Client & Model Lock-In** | ✅ Any MCP client, CLI, or local LLM | ❌ ChatGPT Pro / Business only | ✅ Any LLM |
| **Perception Path** | ✅ Cached UIA (+ diffs) → WinRT OCR → JPEG | ✅ Proprietary cloud video stream | ❌ Full screenshot every step |
| **Zero-Mouse UIA Patterns** | ✅ `invoke` / `set_value` / `toggle` | ❌ No | ❌ No |
| **Non-Latin Keyboard Layouts** | ✅ US-HKL scan codes + Unicode | ✅ Native | ❌ Often breaks on RU/CJK |
| **On-Screen Guidance Annotations** | ✅ `desktop_annotate` (box / circle / label) | ✅ Built-in | ❌ None |
| **Human Takeover & Confirm Gate** | ✅ `RAWINPUT` + `Esc` + `desktop_confirm` | ✅ `Esc` ×2 / mouse takeover | ❌ Usually none |
| **External Dependencies** | ✅ `Pillow` only (0 network code) | ❌ Proprietary app | ⚠️ PyAutoGUI / Tesseract / Node |

---

## Benchmarks

Measured locally via `python benchmarks/bench.py` on **Windows 11 (`10.0.26300`)**, **Python `3.12.10`**, **`2560×1440`** primary display:

| Operation | Median | Best | Notes |
|---|---:|---:|---|
| MCP stdio JSON-RPC `ping` | **0.1 ms** | 0.0 ms | Pure stdlib stdio transport |
| Window enumeration (`EnumWindows`) | **0.6 ms** | 0.4 ms | Visible top-level windows + process names |
| Click-patch capture (`BitBlt` 64×64) | **5.5 ms** | 4.0 ms | Adaptive click-change verification |
| Warm UIA `CacheRequest` query | **9.2 ms** | 6.6 ms | Persistent `uia_worker.ps1` + Text-run merge |
| Warm local OCR (`Windows.Media.Ocr`) | **16.6 ms** | 15.1 ms | 1280×400 BMP; full 1440p save+OCR **−46%** vs PNG |
| Full-screen JPEG (`1280px` `BILINEAR`) | **55.7 ms** | 53.6 ms | Downscaled from 2560×1440 (**−21%** vs `LANCZOS`) |

Run `python benchmarks/bench.py` on your machine to reproduce.

---

## Architecture

```mermaid
flowchart LR
    C["AI Host Client\nAntigravity · Claude · Codex · Cursor · OpenCode"]
    S["wdesk MCP / CLI Server\nserver/windows_desktop_mcp.py"]
    U["1. UIA CacheRequest\nserver/uia_worker.ps1\n~9 ms · Text-run merge"]
    O["2. Local WinRT OCR\nWindows.Media.Ocr\nBMP · 0 pip deps"]
    B["3. GDI BitBlt + Pillow\n64x64 diffs · SoM JPEG\nzoom_region"]
    I["Input & Safety\nBatched SendInput · RAWINPUT\nAppPolicy · Host PID Guard"]
    V["Visual Overlay\nserver/overlay.py\nClick-through · WDA_EXCLUDE"]

    C <-->|"JSON-RPC 2.0 (stdio)\nor local loopback daemon"| S
    S --> U
    U -->|"< 5 content nodes"| O
    O -->|"fallback / observe"| B
    S --> I
    S --> V
```

---

## Security & Prompt-Injection Defense

Desktop agents read untrusted text from web pages, emails, and PDFs. `wdesk` enforces three independent defense layers by default:

1. **Sanitize & Fence**: Strips invisible bidi overrides (`U+202A..U+202E`, `U+2066..U+2069`) and Unicode tag characters (`U+E0000..U+E007F`), redacts `IsPasswordProperty` values as `***`, blacks out password rects on screenshots, and wraps extracted screen text in `<untrusted_screen_content>`.
2. **Process Policy (`AppPolicy`)**: Refuses input and `launch` targeting password managers (`keepassxc.exe`, `1password.exe`, `bitwarden.exe`, `lastpass.exe`), `CredentialUIBroker.exe`, `consent.exe`, and user-configured `WINDOWS_DESKTOP_BLOCKED_PROCESSES` / `WINDOWS_DESKTOP_READONLY_PROCESSES`.
3. **Non-MCP Human Gate (`desktop_confirm`) + `RAWINPUT` Kill-Switch**: Opens a native topmost Win32 Yes/No dialog (default **No**) under `DESKTOP_LOCK` so synthetic MCP calls cannot self-approve sensitive actions. Moving the physical mouse or pressing `Esc` aborts execution immediately.

<p align="center">
  <img src="assets/injection-guard-demo.gif" alt="Live Windows 11 recording: wdesk 3-layer prompt-injection defense stripping hidden Unicode bidi/tags, blocking keepassxc.exe via AppPolicy, and gating file deletion with native Win32 desktop_confirm" width="840" />
</p>

---

## Tools

`WINDOWS_DESKTOP_MCP_PROFILE=lean` (default) exposes **6 core tools**, cutting MCP schema payload by **47%** (`6.8 KB` vs `12.8 KB`) while retaining full capability inside `desktop_batch` and the `wdesk` CLI:

| Core Tool (`lean` profile) | Purpose |
|---|---|
| `desktop_batch` | Multi-step execution (`focus`, `launch`, `minimize`, `maximize`, `restore`, `click_ref`, `type_ref`, `invoke_ref`, `set_value_ref`, `toggle_ref`, `click_text`, `click_menu_path`, `click`, `drag`, `scroll`, `type`, `key`, `wait_window`, `wait_idle`, `expect`, `annotate`, `clipboard_set`) with `snapshot_id`, `diff_only`, `fast`, `dry_run`, no-change loop breaker, stuck-modifier cleanup, and `RAWINPUT` + `Esc` abort. |
| `desktop_observe` | Set-of-Mark screenshot with `[1..N]` UIA/OCR tags, element index, optional `zoom_region` for native-resolution inspection, and `window_only=True` (`PrintWindow`) for covered/background windows. |
| `desktop_annotate` | Draw click-through highlight boxes, circles, and floating captions by `ref`, `text` (UIA → OCR), `rect`, or `(x, y)`. |
| `desktop_confirm` | Native topmost Win32 Yes/No confirmation gate (default **No**) held under `DESKTOP_LOCK`. |
| `desktop_list_windows` | Fast `EnumWindows` enumeration of visible top-level windows and process names. |
| `desktop_overlay` | Show or hide the click-through red screen-edge control border and status pill. |

<details>
<summary><strong>14 additional tools available in <code>WINDOWS_DESKTOP_MCP_PROFILE=full</code></strong></summary>

| Tool | Purpose |
|---|---|
| `desktop_ocr` | Local `Windows.Media.Ocr` on the active window or region with clickable `[1..N]` refs. |
| `desktop_extract_text` | Read visible UIA text wrapped in `<untrusted_screen_content>`. |
| `desktop_ui_tree` | Query UIA nodes with substring filter and depth/node limits. |
| `desktop_screenshot` | Raw or gridded JPEG screenshot. |
| `desktop_click` / `desktop_move` / `desktop_drag` / `desktop_scroll` | Low-level mouse primitives (notched `±120` wheel events for WebView2/Electron). |
| `desktop_type` / `desktop_key` | Batched Unicode typing and US-HKL scan-code hotkeys. |
| `desktop_focus_window` / `desktop_launch_app` | Foreground switching and policy-checked Shell launch. |
| `desktop_clipboard` / `desktop_wait` | UTF-16 clipboard get/set (with lock retry) and timed wait. |

</details>

---

## Testing & Constraints

```powershell
python -m unittest discover -s tests -v
```

> [!NOTE]
> **UIPI (User Interface Privilege Isolation):** A non-elevated MCP server cannot inject input into elevated (Administrator) windows, UAC prompts, or `CredentialUIBroker.exe` (Windows Security / Windows Hello). Windows drops those `SendInput` events at the kernel boundary by design.

> [!TIP]
> **Overlay safety:** If a client disconnects or forgets `keep_overlay: false`, `overlay.py` exits automatically after 25 seconds of inactivity or when stdin closes.

---

## FAQ

<details>
<summary><strong>Does any screen data leave my machine?</strong></summary>

No. `wdesk` contains **zero outbound network code** and runs strictly over local `stdio` (or authenticated `127.0.0.1` daemon for CLI). What is sent to an LLM depends solely on the MCP client and model provider you use (including local models).

</details>

<details>
<summary><strong>Can I use wdesk with Claude Code, Codex, Cursor, OpenCode, or Windsurf?</strong></summary>

Yes. Run `.\install.cmd` (or the 1-line `bootstrap.ps1`) to auto-detect and configure all installed clients, or target one explicitly with `.\install.cmd -Client codex` / `claude-code` / `claude` / `cursor` / `opencode` / `windsurf` / `print`.

</details>

<details>
<summary><strong>Why not PyAutoGUI or Tesseract?</strong></summary>

PyAutoGUI relies on virtual-key lookups that break on Cyrillic/non-US layouts and has no UIA tree or hardware takeover guard. Tesseract adds a heavy external binary. Windows 10/11 already ships `UIAutomationClient` and `Windows.Media.Ocr` locally.

</details>

<details>
<summary><strong>How do I stop the agent mid-action?</strong></summary>

Press `Esc` or move your physical mouse more than 65 px. Execution aborts immediately with `status: "aborted_by_user"` and hides the red border.

</details>

---

## Contributing & License

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and [CHANGELOG.md](CHANGELOG.md).
Licensed under the [MIT License](LICENSE).
