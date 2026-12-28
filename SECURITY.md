# Security Policy

## Scope & Threat Model

`wdesk` (`windows-desktop-mcp`) is a local stdio MCP server and CLI that injects Win32 mouse/keyboard input and reads visible screen content on the host Windows session. It contains zero outbound network code and collects no telemetry.

Built-in safety controls:

| Control | Behavior |
|---|---|
| UIPI boundary | Running non-elevated prevents input injection into elevated (Administrator) windows, UAC prompts (`consent.exe`), and Windows Security / Windows Hello (`CredentialUIBroker.exe`). |
| Prompt-injection fencing | Strips invisible Unicode bidi overrides and tag characters, masks `IsPasswordProperty` fields, blacks out password rects on screenshots, and wraps extracted screen text in `<untrusted_screen_content>`. |
| Per-app policy (`AppPolicy`) | Refuses input and `launch` targeting password managers (`keepassxc.exe`, `1password.exe`, `bitwarden.exe`, `lastpass.exe`), credential brokers, and UAC (`status: "refused"`). Extendable via `WINDOWS_DESKTOP_BLOCKED_PROCESSES` and `WINDOWS_DESKTOP_READONLY_PROCESSES`. |
| Non-MCP confirmation gate | `desktop_confirm` opens a topmost Win32 Yes/No dialog (default **No**) held under `DESKTOP_LOCK` so synthetic MCP calls cannot self-approve destructive actions. |
| Human takeover & popup guard | Moving the physical mouse (`RAWINPUT`) >65 px or pressing `Esc` aborts active batches immediately (`status: "aborted_by_user"`). `halt_on_popup` stops execution if an unexpected window steals focus. |

## Reporting a Vulnerability

If you find a security issue (for example, a policy bypass or unsafe shell handling), please open a private security advisory on GitHub at https://github.com/Abylaiski/wdesk/security/advisories/new rather than posting an exploit in a public issue.
