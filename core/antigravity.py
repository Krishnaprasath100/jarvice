"""Find Antigravity for both the coding agent and the optional IDE controls."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess

from memory.config_manager import get_plugin_config


def executable() -> str | None:
    cfg = get_plugin_config("antigravity_control")
    custom = str(cfg.get("antigravity_path") or "").strip().strip('"')
    if custom and Path(custom).is_file():
        return custom
    local = os.environ.get("LOCALAPPDATA")
    folders = [Path(local) / "Programs", Path(local)] if local else []
    if os.environ.get("ProgramFiles"):
        folders.append(Path(os.environ["ProgramFiles"]))
    for base in folders:
        for name in ("Antigravity IDE", "Antigravity"):
            path = base / name / (name + ".exe")
            if path.is_file():
                return str(path)
    for command in ("antigravity-ide", "antigravity", "agy"):
        path = shutil.which(command)
        if path:
            return path
    return None


def open_workspace(folder: Path) -> str:
    """Open the new workspace and brief. Never type into the active window."""
    from core.permissions import is_tool_allowed
    if not is_tool_allowed("antigravity_control"):
        return "Antigravity is blocked in tool permissions. Continuing without the editor."
    try:
        exe = executable()
        if not exe:
            return "Antigravity was not found. Continuing without the editor."
        env = os.environ.copy()
        env.pop("ELECTRON_RUN_AS_NODE", None)
        with (folder / "editor.log").open("ab") as output:
            proc = subprocess.Popen([exe, "--new-window", str(folder), str(folder / "PROMPT.md")],
                                    env=env, stdout=output, stderr=subprocess.STDOUT)
            try:
                code = proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                code = None
        if code:
            return f"Antigravity exited with code {code}. See editor.log."
        return "Sent the workspace and PROMPT.md to Antigravity."
    except OSError as exc:
        return f"Antigravity launch failed ({exc}). Continuing without the editor."
