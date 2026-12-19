r"""
JARVIS Plugin: Prompt Writer (plugins/prompt_writer.py)

Crafts, refines, and saves structured AI prompts using core.gemini.
All generated prompts are saved as Markdown files on E:\Mark-LVIII-main\jarvis_data\prompts\,
copied to the clipboard, and displayed on the JARVIS HUD.
"""
from __future__ import annotations

import re
import threading
import time
from pathlib import Path

from core import gemini
from core.permissions import get_storage_root

PLUGIN = {
    "name": "write_prompt",
    "description": (
        "Write, optimize, or retrieve high-quality AI prompts (for coding, ChatGPT, "
        "Gemini, Antigravity, image generation, video generation, writing, or system "
        "instructions). Saves every prompt to the E drive, copies it to the clipboard, "
        "and displays it on the HUD. Use this whenever the user asks to write a prompt, "
        "create a prompt, or improve a prompt."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: 'generate', 'improve', 'list', 'read'. Default: 'generate'.",
            },
            "goal": {
                "type": "STRING",
                "description": "What the prompt should accomplish, or the rough prompt to improve.",
            },
            "category": {
                "type": "STRING",
                "description": (
                    "Target type: 'coding', 'agent', 'image', 'video', 'writing', "
                    "'research', 'system', or 'general'."
                ),
            },
            "filename": {
                "type": "STRING",
                "description": "Filename to read (for 'read') or optional save name.",
            },
        },
        "required": ["action"],
    },
}


def _prompts_dir() -> Path:
    d = get_storage_root() / "prompts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _slug(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "prompt").lower()).strip("_")
    return (s[:40] or "prompt")


def _fallback_prompt(goal: str, category: str) -> str:
    return (
        f"# Role\nYou are an expert specialist in {category or 'general'} tasks.\n\n"
        f"# Objective\n{goal}\n\n"
        f"# Requirements\n"
        f"- Be accurate, structured, and actionable.\n"
        f"- Ask clarifying questions only if critical information is missing.\n"
        f"- Provide clear step-by-step output ready for immediate use.\n"
    )


def _generate_worker(action: str, goal: str, category: str, filename: str, player) -> None:
    if action == "improve":
        meta_prompt = (
            f"Rewrite and upgrade the following rough prompt for a '{category}' AI task.\n"
            f"Make it crystal clear, structured (Role, Context, Task, Constraints, Output Format), "
            f"and immediately copy-pasteable. Return ONLY the final upgraded prompt.\n\n"
            f"Rough prompt:\n{goal}"
        )
    else:
        meta_prompt = (
            f"Write a high-precision, production-grade AI prompt for the following goal.\n"
            f"Target category: {category}\n"
            f"Goal: {goal}\n"
            f"Include clear Role, Objective, Constraints, and Output Format sections "
            f"(or vivid visual/style/camera details if category is image/video). "
            f"Return ONLY the ready-to-use prompt."
        )

    result = gemini.text(meta_prompt, tier=gemini.SMART)
    if not result:
        result = _fallback_prompt(goal, category)

    ts = time.strftime("%Y%m%d_%H%M%S")
    fname = filename if filename else f"{ts}_{_slug(goal)}.md"
    if not fname.endswith(".md"):
        fname += ".md"
    out_path = _prompts_dir() / fname
    try:
        out_path.write_text(result.strip() + "\n", encoding="utf-8")
    except Exception:
        pass

    copied = False
    try:
        import pyperclip
        pyperclip.copy(result.strip())
        copied = True
    except Exception:
        pass

    if player:
        try:
            footer = f"\n\n---\nSaved: {out_path}\nClipboard: {'Copied' if copied else 'Not copied'}"
            player.show_content(f"PROMPT ({category.upper()})", result.strip() + footer)
        except Exception:
            pass
        try:
            player.write_log(f"JARVIS: Prompt saved to {out_path.name}")
        except Exception:
            pass


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str(parameters.get("action", "generate")).strip().lower()
        goal = str(parameters.get("goal", "")).strip()
        category = str(parameters.get("category", "general")).strip().lower() or "general"
        filename = str(parameters.get("filename", "")).strip()

        if action == "list":
            pdir = _prompts_dir()
            files = sorted(pdir.glob("*.md"), reverse=True)
            if not files:
                return "You have no saved prompts on the E drive yet."
            text = "\n".join(f"- {p.name}" for p in files[:30])
            if player:
                try:
                    player.show_content("SAVED PROMPTS (E: DRIVE)", f"Folder: {pdir}\n\n{text}")
                except Exception:
                    pass
            return f"You have {len(files)} saved prompts on the E drive. Listed them on the HUD."

        if action == "read":
            if not filename:
                return "Tell me the prompt filename to open."
            pdir = _prompts_dir()
            target = pdir / filename
            if not target.exists():
                matches = [p for p in pdir.glob("*.md") if filename.lower() in p.name.lower()]
                target = matches[0] if matches else target
            if not target.exists():
                return f"Could not find a saved prompt matching '{filename}'."
            content = target.read_text(encoding="utf-8")
            try:
                import pyperclip
                pyperclip.copy(content)
            except Exception:
                pass
            if player:
                try:
                    player.show_content(f"PROMPT: {target.name}", content)
                except Exception:
                    pass
            return f"Opened {target.name} on the HUD and copied it to your clipboard."

        if action in ("generate", "improve"):
            if not goal:
                return "Tell me what you want the prompt to do."
            threading.Thread(
                target=_generate_worker,
                args=(action, goal, category, filename, player),
                daemon=True,
            ).start()
            verb = "Upgrading" if action == "improve" else "Writing"
            return f"{verb} your {category} prompt now. I will display it on the HUD, copy it to your clipboard, and save it on the E drive."

        return f"Unknown prompt action '{action}'. Use generate, improve, list, or read."
    except Exception as e:
        return f"Prompt writer plugin failed: {e}"
