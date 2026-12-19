"""
JARVIS Plugin: Antigravity Control (plugins/antigravity_plugin.py)

Launch Antigravity IDE, open a project workspace on the E: drive, list E: drive projects,
or prepare and save an Antigravity agent prompt (copied to clipboard + saved on E: drive).
"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

from core.permissions import get_storage_root
from core.antigravity import executable as _find_antigravity_exe
from memory.config_manager import get_plugin_config

PLUGIN = {
    "name": "antigravity_control",
    "description": (
        "Control Google Antigravity IDE / agent workspace: open Antigravity, open a "
        "specific project folder in Antigravity, list projects on the E drive, or "
        "prepare a task prompt for Antigravity (saved on E drive and copied to clipboard). "
        "For a new website or app use dev_agent mode=build instead. "
        "run_prompt only prepares text, it does not build anything."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "One of: 'open', 'open_project', 'run_prompt', 'list_projects'."
                ),
            },
            "project_path": {
                "type": "STRING",
                "description": "Folder path or project name on E: drive (for 'open_project').",
            },
            "prompt": {
                "type": "STRING",
                "description": "Task prompt to prepare for Antigravity (for 'run_prompt').",
            },
        },
        "required": ["action"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": "antigravity_control",
    "title": "ANTIGRAVITY",
    "fields": [
        {
            "key": "antigravity_path",
            "label": "Antigravity Executable Path (optional)",
            "type": "text",
            "default": "",
        },
        {
            "key": "default_workspace",
            "label": "Default Workspace Folder",
            "type": "text",
            "default": r"E:\Mark-LVIII-main\Mark-LVIII-main",
        },
    ],
}


def _tasks_dir() -> Path:
    d = get_storage_root() / "antigravity_tasks"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _resolve_project(raw: str) -> Path | None:
    if not raw:
        cfg = get_plugin_config("antigravity_control")
        raw = str(cfg.get("default_workspace") or r"E:\Mark-LVIII-main\Mark-LVIII-main")
    p = Path(raw)
    if p.exists():
        return p
    e_candidate = Path("E:/") / raw
    if e_candidate.exists():
        return e_candidate
    # Fuzzy match directory names on E:\
    e_root = Path("E:/")
    if e_root.exists():
        low = raw.lower()
        for child in e_root.iterdir():
            if child.is_dir() and low in child.name.lower():
                return child
    return None


def _launch(exe: str | None, target: Path | None) -> tuple[bool, str]:
    if exe:
        cmd = [exe] + ([str(target)] if target else [])
        subprocess.Popen(cmd)
        return True, f"Launched Antigravity{f' with {target.name}' if target else ''}."

    # Fallback: try Windows Start Menu / app opener
    try:
        from actions.open_app import open_app
        res = open_app(parameters={"app_name": "Antigravity"})
        return True, str(res)
    except Exception as e:
        return False, f"Antigravity executable not found ({e}). Set its path in Settings -> Plugins -> ANTIGRAVITY."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str(parameters.get("action", "open")).strip().lower()
        project_raw = str(parameters.get("project_path", "")).strip()
        prompt_text = str(parameters.get("prompt", "")).strip()

        if action == "list_projects":
            e_root = Path("E:/")
            if not e_root.exists():
                return "The E drive is not available."
            dirs = sorted(
                d.name for d in e_root.iterdir()
                if d.is_dir() and not d.name.startswith(".") and d.name != "$RECYCLE.BIN"
            )
            listing = "\n".join(f"- E:\\{name}" for name in dirs)
            if player:
                try:
                    player.show_content("PROJECTS ON E: DRIVE", listing or "No folders found.")
                except Exception:
                    pass
            return f"Found {len(dirs)} folders on the E drive. Listed them on the HUD."

        if action == "run_prompt":
            if not prompt_text:
                return "Tell me the prompt you want to send to Antigravity."
            ts = time.strftime("%Y%m%d_%H%M%S")
            out_file = _tasks_dir() / f"task_{ts}.md"
            out_file.write_text(prompt_text + "\n", encoding="utf-8")
            copied = False
            try:
                import pyperclip
                pyperclip.copy(prompt_text)
                copied = True
            except Exception:
                pass
            exe = _find_antigravity_exe()
            target = _resolve_project(project_raw) if project_raw else None
            _, message = _launch(exe, target)
            if player:
                try:
                    player.show_content(
                        "ANTIGRAVITY PROMPT READY",
                        f"{prompt_text}\n\nSaved: {out_file}\nClipboard: {'Copied (Ctrl+V in Antigravity)' if copied else 'Not copied'}",
                    )
                except Exception:
                    pass
            clipboard = "Copied to clipboard." if copied else "Clipboard unavailable."
            return f"Saved the prompt. {clipboard} {message}"

        if action == "open_project":
            target = _resolve_project(project_raw)
            if not target:
                return f"Could not find a project matching '{project_raw}' on the E drive."
            ok, msg = _launch(_find_antigravity_exe(), target)
            if player:
                try:
                    player.write_log(f"JARVIS: {msg}")
                except Exception:
                    pass
            return msg if ok else f"Failed to open Antigravity: {msg}"

        if action == "open":
            target = _resolve_project(project_raw) if project_raw else None
            ok, msg = _launch(_find_antigravity_exe(), target)
            if player:
                try:
                    player.write_log(f"JARVIS: {msg}")
                except Exception:
                    pass
            return msg if ok else f"Failed to open Antigravity: {msg}"

        return f"Unknown Antigravity action '{action}'. Use open, open_project, run_prompt, or list_projects."
    except Exception as e:
        return f"Antigravity plugin failed: {e}"
