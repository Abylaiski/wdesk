---
name: windows-desktop
description: Visual-first Windows desktop control (v5.1): tiered UIA CacheRequest -> Windows.Media.Ocr -> screenshot perception, Text-First desktop_batch with snapshot_id/popup/expect guards, hardware scan-code SendInput, click-through visual annotations (desktop_annotate), Esc/mouse takeover abort, and live red screen-edge border. Use whenever the user asks to control Windows apps or their PC in real time.
---

# Windows Desktop Control (v5.1)

Use this skill whenever the user wants you to control their Windows PC in real time or visually guide them on screen.

## Fast Perception & Control Loop

1. **Delegate multi-step GUI workflows to `desktop` subagent on `Model: "flash"`**:
   - Invoke `invoke_subagent(TypeName="desktop", Model="flash", Role="Windows Desktop Operator", Prompt=...)` for multi-step GUI tasks to keep turn latency low.
2. **Text-First `desktop_batch` (`return_mode: "uia"`, default)**:
   - Uses 1-call `IUIAutomationCacheRequest` (`TreeScope_Subtree`) to return `[1..N]` interactive elements + `snapshot_id` directly in JSON without image offload.
   - Auto-cascades to local `Windows.Media.Ocr` (`desktop_ocr`) when UIA sees fewer than 5 content nodes, and falls back to a screenshot only if OCR also finds nothing.
   - Use `op: "expect"` to confirm state transitions (`confirmed` vs `unverified`) and keep `halt_on_popup: true` enabled.
3. **Visual Guidance Without Clicking (`desktop_annotate`)**:
   - Highlight or circle any UI element by `ref`, `text` (auto-resolved via UIA -> OCR), or `rect` with an optional floating caption and TTL. Clicks pass through to the app underneath.
4. **Visible GUI Actions + Smart Waits**:
   - Operate visibly with mouse and keyboard (Start/Search/Taskbar/Desktop icons, browser address bar `ctrl+l`) rather than silent background `launch` calls.
   - Use `{"op": "wait_window", "title_contains": "..."}` when opening apps and `{"op": "wait_idle"}` when waiting for UI rendering/navigation.
5. **Windows Internals Reference**:
   - Read [windows_internals.md](./references/windows_internals.md) when you need Windows 11 shortcuts, `ms-settings:*` / `shell:*` URIs, UIPI rules, or driver/service/network diagnostic commands.
6. **Clean Overlay Lifecycle**:
   - Always pass `keep_overlay: false` on the final `desktop_batch` (or call `desktop_overlay(active=False)`) when done or pausing.

## Safety Rules

Always pause, hide the red overlay, and ask the user before destructive actions, sending external messages, payments, passwords/PINs/2FA, Windows Security / UAC prompts, or CAPTCHA / anti-bot challenges.
