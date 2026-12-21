#!/usr/bin/env python3
"""
Instant Zero-LLM Local Command Router for wdesk (RU + EN).
Translates common desktop commands into deterministic wdesk tool calls in <1 ms
without spending any LLM tokens or round-trip latency.
"""

from __future__ import annotations

import re
from typing import Any

# Direct hotkey phrases (normalized lowercase -> hotkey combo)
_HOTKEY_PHRASES: dict[str, str] = {
    # Russian
    "закрой вкладку": "ctrl+w",
    "закрыть вкладку": "ctrl+w",
    "новая вкладка": "ctrl+t",
    "открой вкладку": "ctrl+t",
    "назад": "alt+left",
    "вперед": "alt+right",
    "вперёд": "alt+right",
    "обнови": "ctrl+r",
    "обнови страницу": "ctrl+r",
    "перезагрузи": "ctrl+r",
    "скопируй": "ctrl+c",
    "копировать": "ctrl+c",
    "вставь": "ctrl+v",
    "вставить": "ctrl+v",
    "вырежи": "ctrl+x",
    "отмени": "ctrl+z",
    "отменить": "ctrl+z",
    "повтори": "ctrl+y",
    "сохрани": "ctrl+s",
    "сохранить": "ctrl+s",
    "выдели все": "ctrl+a",
    "выдели всё": "ctrl+a",
    "поиск": "ctrl+f",
    "найди на странице": "ctrl+f",
    "закрой окно": "alt+f4",
    "сверни все": "win+d",
    "сверни всё": "win+d",
    "рабочий стол": "win+d",
    "переключи окно": "alt+tab",
    "энтер": "enter",
    # English
    "close tab": "ctrl+w",
    "new tab": "ctrl+t",
    "back": "alt+left",
    "go back": "alt+left",
    "forward": "alt+right",
    "refresh": "ctrl+r",
    "reload": "ctrl+r",
    "copy": "ctrl+c",
    "paste": "ctrl+v",
    "cut": "ctrl+x",
    "undo": "ctrl+z",
    "redo": "ctrl+y",
    "save": "ctrl+s",
    "select all": "ctrl+a",
    "find": "ctrl+f",
    "close window": "alt+f4",
    "show desktop": "win+d",
    "switch window": "alt+tab",
    "enter": "enter",
}

_RE_SCROLL = re.compile(
    r"^(?:скролл|прокрути|пролистай|scroll)\s+(вниз|вверх|down|up)(?:\s+(\d+))?$",
    re.IGNORECASE,
)
_RE_CLICK_TEXT = re.compile(
    r"^(?:нажми|кликни|тыкни|click|tap)\s+(?:на\s+|по\s+|on\s+)?(.+)$",
    re.IGNORECASE,
)
_RE_ANNOTATE = re.compile(
    r"^(?:подсвети|покажи|где|highlight|show|locate|where\s+is)\s+(.+)$",
    re.IGNORECASE,
)
_RE_FOCUS = re.compile(
    r"^(?:переключись\s+на|перейди\s+в|окно|фокус|switch\s+to|focus)\s+(.+)$",
    re.IGNORECASE,
)
_RE_OPEN = re.compile(
    r"^(?:открой|запусти|open|launch|start)\s+(.+)$",
    re.IGNORECASE,
)
_RE_TYPE = re.compile(
    r"^(?:напечатай|введи|напиши|type|enter\s+text)\s+(.+)$",
    re.IGNORECASE,
)
_RE_KEY = re.compile(
    r"^(?:клавиша|нажми\s+клавишу|press|key|hotkey)\s+([a-z0-9_+ -]+)$",
    re.IGNORECASE,
)
_RE_MACRO = re.compile(
    r"^(?:@|макрос\s+|запусти\s+макрос\s+|macro\s+|run\s+macro\s+)([a-zA-Z0-9_\-]+)(?:\s+(.*))?$",
    re.IGNORECASE,
)


def parse_local_command(text: str) -> dict[str, Any]:
    """
    Parse a natural-language command (RU/EN) into a local tool call if deterministic.
    Returns:
      {"matched": True, "kind": "tool"|"macro", "tool": ..., "arguments": ..., "summary": ...}
      or {"matched": False, "needs_llm": True, "text": raw}
    """
    raw = (text or "").strip()
    if not raw:
        return {"matched": False, "needs_llm": False, "text": ""}

    low = re.sub(r"\s+", " ", raw.lower()).strip(" .!?")

    # 1. Macro invocation (@name or "run macro name")
    m = _RE_MACRO.match(raw)
    if m:
        name = m.group(1).strip()
        extra = (m.group(2) or "").strip()
        return {
            "matched": True,
            "kind": "macro",
            "macro_name": name,
            "extra_args": extra,
            "summary": f"Macro '{name}'",
        }

    # 2. Exact hotkey phrases
    if low in _HOTKEY_PHRASES:
        combo = _HOTKEY_PHRASES[low]
        return {
            "matched": True,
            "kind": "tool",
            "tool": "desktop_key",
            "arguments": {"key": combo, "screenshot_after": False},
            "summary": f"Key {combo}",
        }

    # 3. Explicit key combo ("press ctrl+shift+t")
    m = _RE_KEY.match(raw)
    if m:
        combo = re.sub(r"\s+", "+", m.group(1).strip().lower())
        return {
            "matched": True,
            "kind": "tool",
            "tool": "desktop_key",
            "arguments": {"key": combo, "screenshot_after": False},
            "summary": f"Key {combo}",
        }

    # 4. Scroll ("scroll down 5", "прокрути вверх")
    m = _RE_SCROLL.match(low)
    if m:
        direction = m.group(1).lower()
        amount = int(m.group(2)) if m.group(2) else 5
        amount = max(1, min(30, amount))
        clicks = -amount if direction in ("вниз", "down") else amount
        return {
            "matched": True,
            "kind": "tool",
            "tool": "desktop_scroll",
            "arguments": {"clicks": clicks, "screenshot_after": False},
            "summary": f"Scroll {'down' if clicks < 0 else 'up'} {amount}",
        }

    # 5. Visual guidance annotation ("подсвети Настройки", "highlight Save")
    m = _RE_ANNOTATE.match(raw)
    if m:
        target = m.group(1).strip().strip('"\'')
        return {
            "matched": True,
            "kind": "tool",
            "tool": "desktop_annotate",
            "arguments": {"action": "highlight", "text": target, "label": target, "color": "cyan", "ttl_sec": 6.0},
            "summary": f'Highlight "{target}"',
        }

    # 6. Focus window ("переключись на Telegram", "focus Chrome")
    m = _RE_FOCUS.match(raw)
    if m:
        target = m.group(1).strip().strip('"\'')
        return {
            "matched": True,
            "kind": "tool",
            "tool": "desktop_focus_window",
            "arguments": {"title_contains": target, "screenshot_after": False},
            "summary": f'Focus "{target}"',
        }

    # 7. Type text ("напечатай привет", "type hello world")
    m = _RE_TYPE.match(raw)
    if m:
        payload = m.group(1).strip()
        if (payload.startswith('"') and payload.endswith('"')) or (payload.startswith("'") and payload.endswith("'")):
            payload = payload[1:-1]
        return {
            "matched": True,
            "kind": "tool",
            "tool": "desktop_type",
            "arguments": {"text": payload, "screenshot_after": False},
            "summary": f'Type "{payload[:24]}"',
        }

    # 8. Open / launch app ("открой блокнот", "open calc")
    m = _RE_OPEN.match(raw)
    if m:
        target = m.group(1).strip().strip('"\'')
        # Common RU/EN app aliases
        alias_map = {
            "блокнот": "notepad.exe",
            "notepad": "notepad.exe",
            "калькулятор": "calc.exe",
            "calculator": "calc.exe",
            "calc": "calc.exe",
            "проводник": "explorer.exe",
            "explorer": "explorer.exe",
            "настройки": "ms-settings:",
            "параметры": "ms-settings:",
            "settings": "ms-settings:",
            "терминал": "wt.exe",
            "terminal": "wt.exe",
            "cmd": "cmd.exe",
        }
        resolved = alias_map.get(target.lower(), target)
        return {
            "matched": True,
            "kind": "tool",
            "tool": "desktop_launch_app",
            "arguments": {"target": resolved, "screenshot_after": False},
            "summary": f'Open "{resolved}"',
        }

    # 9. Click by visible UIA/OCR text ("нажми Сохранить", "click Settings")
    m = _RE_CLICK_TEXT.match(raw)
    if m:
        target = m.group(1).strip().strip('"\'')
        return {
            "matched": True,
            "kind": "tool",
            "tool": "desktop_batch",
            "arguments": {
                "actions": [{"op": "click_text", "text": target}],
                "return_mode": "none",
                "keep_overlay": False,
            },
            "summary": f'Click "{target}"',
        }

    return {"matched": False, "needs_llm": True, "text": raw}
