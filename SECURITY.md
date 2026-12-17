# Security Policy

## Scope & Threat Model

`windows-desktop-mcp` is a local stdio MCP server that injects Win32 mouse/keyboard input and reads visible screen content on the host Windows session. It does not open network sockets or send telemetry.

Built-in safety controls:
- **UIPI boundary**: Running non-elevated prevents input injection into elevated (Administrator) windows, UAC prompts (`consent.exe`), and Windows Security / Windows Hello (`CredentialUIBroker.exe`).
- **Per-app policy**: Input into protected processes (password managers, credential brokers, UAC) is refused (`status: "refused"`). Additional processes can be blocked or marked read-only via `WINDOWS_DESKTOP_BLOCKED_PROCESSES` and `WINDOWS_DESKTOP_READONLY_PROCESSES`.
- **Human takeover kill-switch**: Pressing `Esc` or moving the mouse >65 px aborts active batches immediately (`status: "aborted_by_user"`).
- **Popup guard**: `halt_on_popup` (enabled by default) stops a batch if an unexpected window steals foreground focus.

## Reporting a Vulnerability

If you find a security issue (for example, a policy bypass or unsafe shell handling), please open a private security advisory on GitHub at https://github.com/Abylaiski/windows-desktop-mcp/security/advisories/new rather than posting an exploit in a public issue.
