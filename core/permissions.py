"""
core/permissions.py — live-reloaded permission and access control for JARVIS.

Reads config/jarvis_permissions.json (cached by file mtime so edits take effect
immediately without restarting JARVIS).
"""
from __future__ import annotations

import json
from pathlib import Path

from core.paths import config_dir

PERMISSIONS_FILE = config_dir() / "jarvis_permissions.json"

_DEFAULT_PERMISSIONS: dict = {
    "access_level": "elevated",
    "storage_root": r"E:\Mark-LVIII-main\jarvis_data",
    "all_tools_enabled": True,
    "disabled_tools": [],
    "confirmation": {
        "require_confirmation": True,
        "auto_approve_keys": [],
        "timeout_seconds": 90,
    },
    "tool_permissions": {},
}

_cache_mtime: float = -1.0
_cache_data: dict = dict(_DEFAULT_PERMISSIONS)


def load_permissions() -> dict:
    """Return the parsed permissions config, reloading if the file changed."""
    global _cache_mtime, _cache_data
    try:
        st = PERMISSIONS_FILE.stat()
    except OSError:
        return dict(_DEFAULT_PERMISSIONS)

    if st.st_mtime == _cache_mtime:
        return _cache_data

    try:
        raw = json.loads(PERMISSIONS_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            merged = dict(_DEFAULT_PERMISSIONS)
            merged.update(raw)
            _cache_data = merged
            _cache_mtime = st.st_mtime
            return _cache_data
    except Exception as e:
        print(f"[Permissions] Could not parse {PERMISSIONS_FILE}: {e}")
    return _cache_data


def is_tool_allowed(tool_name: str) -> bool:
    """Return True if `tool_name` is permitted to execute."""
    cfg = load_permissions()
    disabled = cfg.get("disabled_tools") or []
    if tool_name in disabled:
        return False

    tool_perms = cfg.get("tool_permissions")
    if isinstance(tool_perms, dict) and tool_name in tool_perms:
        return bool(tool_perms[tool_name])

    return bool(cfg.get("all_tools_enabled", True))


def should_auto_approve(key: str) -> bool:
    """Return True if confirmation key `key` is auto-approved by user permissions."""
    cfg = load_permissions()
    level = str(cfg.get("access_level", "elevated")).strip().lower()
    if level == "full":
        return True

    conf = cfg.get("confirmation")
    if not isinstance(conf, dict):
        return False

    if not bool(conf.get("require_confirmation", True)):
        return True

    approved = conf.get("auto_approve_keys") or []
    return key in approved or "*" in approved


def get_confirmation_timeout() -> float:
    """Confirmation banner timeout in seconds."""
    cfg = load_permissions()
    conf = cfg.get("confirmation")
    if isinstance(conf, dict):
        try:
            val = float(conf.get("timeout_seconds", 90.0))
            if val >= 5.0:
                return val
        except (TypeError, ValueError):
            pass
    return 90.0


def get_storage_root() -> Path:
    """Return the configured E-drive project storage directory."""
    cfg = load_permissions()
    raw = str(cfg.get("storage_root") or r"E:\Mark-LVIII-main\jarvis_data").strip()
    return Path(raw)
