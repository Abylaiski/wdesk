#!/usr/bin/env python3
"""
Resilient Scenario Memory (Macros) for wdesk.
Stores reusable UIA/OCR-based action workflows in %LOCALAPPDATA%\\wdesk\\macros\\
with {{variable}} template substitution and structured failure reporting for self-healing.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from typing import Any


def get_macros_dir() -> str:
    local_app = os.environ.get("LOCALAPPDATA", "")
    base = os.path.join(local_app, "wdesk", "macros") if local_app else os.path.join(tempfile.gettempdir(), "wdesk_macros")
    os.makedirs(base, exist_ok=True)
    return base


def _safe_name(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_\-]", "_", (name or "").strip())
    if not cleaned:
        raise ValueError("Macro name cannot be empty")
    return cleaned


def save_macro(name: str, actions: list[dict[str, Any]], description: str = "") -> dict[str, Any]:
    safe = _safe_name(name)
    if not isinstance(actions, list) or not actions:
        raise ValueError("Macro actions must be a non-empty JSON array")
    path = os.path.join(get_macros_dir(), f"{safe}.json")
    data = {
        "name": safe,
        "description": description.strip(),
        "updated_at": int(time.time()),
        "actions": actions,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return {"ok": True, "name": safe, "steps": len(actions), "path": path}


def load_macro(name: str) -> dict[str, Any]:
    safe = _safe_name(name)
    path = os.path.join(get_macros_dir(), f"{safe}.json")
    if not os.path.exists(path):
        raise FileNotFoundError(f"Macro not found: {safe}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def list_macros() -> list[dict[str, Any]]:
    d = get_macros_dir()
    out: list[dict[str, Any]] = []
    for fname in sorted(os.listdir(d)):
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, fname), "r", encoding="utf-8") as f:
                data = json.load(f)
            out.append({
                "name": data.get("name", fname[:-5]),
                "description": data.get("description", ""),
                "steps": len(data.get("actions") or []),
            })
        except Exception:
            continue
    return out


def delete_macro(name: str) -> dict[str, Any]:
    safe = _safe_name(name)
    path = os.path.join(get_macros_dir(), f"{safe}.json")
    if os.path.exists(path):
        os.remove(path)
        return {"ok": True, "deleted": safe}
    return {"ok": False, "error": f"Macro not found: {safe}"}


def render_macro_actions(actions: list[dict[str, Any]], variables: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Substitute {{var}} placeholders recursively across string values in macro actions."""
    vars_map = variables or {}
    if not vars_map:
        return actions

    def _subst(val: Any) -> Any:
        if isinstance(val, str):
            out = val
            for k, v in vars_map.items():
                out = out.replace("{{" + k + "}}", str(v))
            return out
        if isinstance(val, list):
            return [_subst(x) for x in val]
        if isinstance(val, dict):
            return {k: _subst(v) for k, v in val.items()}
        return val

    return [_subst(a) for a in actions]
