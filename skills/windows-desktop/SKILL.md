---
name: windows-desktop
description: Turbo visual-first /browser-grade Windows desktop control (v4.0): bulk CacheRequest UIA (~15ms), Text-First desktop_batch (no double LLM screenshot turns), hardware scan-code SendInput, smart wait_idle/wait_window, visible cursor glide, click pulses, and live red screen-edge border. Use whenever the user asks to control Windows apps or their PC in real time.
---

# Windows Desktop Control (v4.0 - Turbo & Visual-First)

Use this skill whenever the user wants you to control their Windows PC in real time on their behalf.

## Maximum Speed Architecture (Like `/browser`)

1. **Delegate multi-step GUI workflows to `desktop` subagent on `Model: "flash"`**:
   - Just like `/browser` uses `Model: "flash"` for fast interactive loops, invoke `invoke_subagent(TypeName="desktop", Model="flash", Role="Windows Desktop Operator", Prompt=...)` for multi-step GUI tasks - cuts LLM turn latency by **3-5x**!
2. **Text-First `desktop_batch` (`return_mode: "uia"`, default)**:
   - Uses 1-call `IUIAutomationCacheRequest` (`TreeScope_Subtree`) to return `[1..N]` interactive elements directly in JSON - **eliminating the slow 2nd `read_file` turn** caused by image offloading!
   - Auto-falls back to a screenshot if a window has 0 UIA elements. Use `return_mode: "observe"` or `"screenshot"` only when visual inspection is required.
3. **Visible GUI Actions + Smart Waits**:
   - Operate visibly with mouse and keyboard (Start/Search/Taskbar/Desktop icons, browser address bar `ctrl+l`) rather than silent background `launch` calls.
   - Use `{"op": "wait_window", "title_contains": "..."}` when opening apps and `{"op": "wait_idle"}` when waiting for UI rendering/navigation instead of blind `wait 2000ms` delays.
4. **Windows Internals Reference**:
   - Read [windows_internals.md](./references/windows_internals.md) when you need Windows 11 shortcuts, `ms-settings:*` / `shell:*` URIs, UIPI rules, or driver/service/network diagnostic commands.
5. **Clean Overlay Lifecycle**:
   - Always pass `keep_overlay: false` on the final `desktop_batch` (or call `desktop_overlay(active=False)`) when done or pausing.

## Safety Rules

Always pause, hide the red overlay, and ask the user before destructive actions, sending external messages, payments, passwords/PINs/2FA, Windows Security / UAC prompts, or CAPTCHA / anti-bot challenges.
