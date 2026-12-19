r"""
Shared helper for NVIDIA/skills integration in JARVIS (plugins/_nvidia_skills_index.py).

Indexes all SKILL.md files from E:\Mark-LVIII-main\jarvis_data\nvidia-skills
(536 skills across 5 NVIDIA plugin packs: nvidia-skills, nvidia-bionemo,
nvidia-tao-toolkit, nvidia-doca, nvidia-nvflare) into a fast JSON cache on E: drive.

Leading underscore means core/plugin_loader.py skips this file as a shared helper.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Optional

from core import gemini
from core.permissions import get_storage_root

_index_cache: Optional[list[dict]] = None
_index_lock = threading.Lock()


def repo_root() -> Path:
    return get_storage_root() / "nvidia-skills"


def index_file() -> Path:
    d = get_storage_root()
    d.mkdir(parents=True, exist_ok=True)
    return d / "nvidia_skills_index.json"


def outputs_dir() -> Path:
    d = get_storage_root() / "nvidia_outputs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _parse_frontmatter(text: str) -> tuple[str, str]:
    """Extract (name, description) from YAML frontmatter of a SKILL.md."""
    name = ""
    desc = ""
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            fm = parts[1]
            m_name = re.search(r"^name:\s*(.+)$", fm, re.MULTILINE)
            if m_name:
                name = m_name.group(1).strip().strip("\"'")
            # Support single-line or block description
            m_desc = re.search(r"^description:\s*(.+)$", fm, re.MULTILINE)
            if m_desc:
                val = m_desc.group(1).strip().strip("\"'")
                if val in (">", "|", ">-", "|-"):
                    lines = []
                    after = fm[m_desc.end():].splitlines()
                    for ln in after:
                        if ln.startswith((" ", "\t")):
                            lines.append(ln.strip())
                        elif ln.strip():
                            break
                    desc = " ".join(lines).strip()
                else:
                    desc = val
    return name, desc


def build_index(force: bool = False) -> list[dict]:
    r"""Scan E:\Mark-LVIII-main\jarvis_data\nvidia-skills and cache all skills."""
    global _index_cache
    with _index_lock:
        if _index_cache is not None and not force:
            return _index_cache

    idx_path = index_file()
    if not force and idx_path.is_file():
        try:
            data = json.loads(idx_path.read_text(encoding="utf-8"))
            if isinstance(data, list) and data:
                with _index_lock:
                    _index_cache = data
                return data
        except Exception:
            pass

    root = repo_root()
    skills_by_name: dict[str, dict] = {}

    # 1. Scan plugin packs first so each skill gets its specific pack label
    plugins_dir = root / "plugins"
    if plugins_dir.is_dir():
        for pack_dir in sorted(p for p in plugins_dir.iterdir() if p.is_dir()):
            pack_name = pack_dir.name
            for skill_md in pack_dir.rglob("SKILL.md"):
                try:
                    raw = skill_md.read_text(encoding="utf-8", errors="replace")
                except Exception:
                    continue
                s_name, s_desc = _parse_frontmatter(raw)
                s_name = s_name or skill_md.parent.name
                skills_by_name[s_name] = {
                    "name": s_name,
                    "description": s_desc[:360],
                    "pack": pack_name,
                    "path": str(skill_md),
                }

    # 2. Scan top-level skills/ to pick up every remaining skill
    top_skills = root / "skills"
    if top_skills.is_dir():
        for skill_md in top_skills.rglob("SKILL.md"):
            try:
                raw = skill_md.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            s_name, s_desc = _parse_frontmatter(raw)
            s_name = s_name or skill_md.parent.name
            if s_name not in skills_by_name:
                skills_by_name[s_name] = {
                    "name": s_name,
                    "description": s_desc[:360],
                    "pack": "nvidia-skills",
                    "path": str(skill_md),
                }

    entries = sorted(skills_by_name.values(), key=lambda x: x["name"].lower())
    try:
        idx_path.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass

    with _index_lock:
        _index_cache = entries
    return entries


def search_skills(query: str = "", pack: str = "", limit: int = 25) -> list[dict]:
    items = build_index()
    if pack:
        p = pack.strip().lower()
        items = [s for s in items if s["pack"].lower() == p]
    q = (query or "").strip().lower()
    if not q:
        return items[:limit]
    terms = [t for t in re.split(r"\s+", q) if t]
    scored = []
    for s in items:
        hay_name = s["name"].lower()
        hay_desc = s["description"].lower()
        score = 0
        if q == hay_name:
            score += 100
        elif q in hay_name:
            score += 40
        for t in terms:
            if t in hay_name:
                score += 15
            if t in hay_desc:
                score += 5
        if score > 0:
            scored.append((score, s))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["name"]))
    return [s for _, s in scored[:limit]]


def find_skill(name_or_query: str, pack: str = "") -> Optional[dict]:
    matches = search_skills(name_or_query, pack=pack, limit=1)
    return matches[0] if matches else None


def read_skill_content(skill: dict, max_chars: int = 12000) -> str:
    p = Path(skill["path"])
    if not p.is_file():
        return ""
    return p.read_text(encoding="utf-8", errors="replace")[:max_chars]


def _show(player, title: str, text: str) -> None:
    if not player:
        return
    try:
        player.show_content(title, text)
    except Exception:
        pass
    try:
        player.write_log(f"JARVIS: {title}")
    except Exception:
        pass


def _apply_worker(skill: dict, task: str, player) -> None:
    content = read_skill_content(skill, max_chars=14000)
    prompt = (
        f"You are executing the official NVIDIA skill '{skill['name']}' (pack: {skill['pack']}).\n"
        f"Follow the skill instructions strictly to complete the user's request.\n\n"
        f"=== SKILL INSTRUCTIONS ({skill['name']}) ===\n{content}\n\n"
        f"=== USER REQUEST ===\n{task}\n\n"
        f"Provide a clear, complete, actionable answer (including exact commands/code where relevant)."
    )
    answer = gemini.text(prompt, tier=gemini.SMART)
    if not answer:
        answer = f"Could not reach model; here is the raw skill guide for {skill['name']}:\n\n{content[:4000]}"

    ts = time.strftime("%Y%m%d_%H%M%S")
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", skill["name"])[:40]
    out_file = outputs_dir() / f"{ts}_{slug}.md"
    try:
        out_file.write_text(f"# NVIDIA Skill: {skill['name']}\n\n{answer}\n", encoding="utf-8")
    except Exception:
        pass
    try:
        import pyperclip
        pyperclip.copy(answer)
    except Exception:
        pass
    _show(player, f"NVIDIA SKILL: {skill['name']}", f"{answer}\n\n---\nSaved: {out_file}")


def run_pack_plugin(parameters: dict, pack: str = "", label: str = "NVIDIA Skills", player=None) -> str:
    """Shared run() implementation for nvidia_skills and each NVIDIA pack plugin."""
    try:
        action = str(parameters.get("action", "search")).strip().lower()
        query = str(parameters.get("query") or parameters.get("skill_name") or "").strip()
        task = str(parameters.get("task") or "").strip()
        selected_pack = pack or str(parameters.get("pack") or "").strip()

        if action == "list_packs":
            items = build_index()
            counts: dict[str, int] = {}
            for s in items:
                counts[s["pack"]] = counts.get(s["pack"], 0) + 1
            lines = [f"- {k}: {v} skills" for k, v in sorted(counts.items())]
            _show(player, f"NVIDIA PLUGIN PACKS ({len(items)} SKILLS TOTAL)", "\n".join(lines))
            return f"There are {len(counts)} NVIDIA plugin packs with {len(items)} total skills loaded from the E drive. Shown on the HUD."

        if action in ("list", "search"):
            matches = search_skills(query=query, pack=selected_pack, limit=30)
            if not matches:
                return f"No {label} matched '{query}'."
            lines = [f"- {s['name']} [{s['pack']}]: {s['description'][:120]}" for s in matches]
            title = f"{label.upper()} ({len(matches)} shown)"
            _show(player, title, "\n".join(lines))
            return f"Found {len(matches)} matching skills in {label}. Displayed them on the HUD."

        if action in ("read", "read_skill"):
            if not query:
                return f"Tell me which skill name to read from {label}."
            skill = find_skill(query, pack=selected_pack)
            if not skill:
                return f"Could not find a skill matching '{query}' in {label}."
            body = read_skill_content(skill, max_chars=8000)
            _show(player, f"NVIDIA SKILL: {skill['name']}", body)
            return f"Opened the {skill['name']} skill guide on the HUD."

        if action in ("apply", "apply_skill", "run"):
            target_query = query or task
            if not target_query:
                return f"Tell me the skill name or task you want {label} to help with."
            skill = find_skill(target_query, pack=selected_pack)
            if not skill:
                return f"Could not find a matching skill for '{target_query}' in {label}."
            user_task = task or f"Explain how to use {skill['name']} and provide a complete quickstart."
            threading.Thread(target=_apply_worker, args=(skill, user_task, player), daemon=True).start()
            return f"Applying NVIDIA skill {skill['name']} now. I will display the result on the HUD and save it on the E drive."

        if action == "rebuild_index":
            items = build_index(force=True)
            return f"Rebuilt the NVIDIA skills index on the E drive: {len(items)} skills indexed."

        return f"Unknown action '{action}'. Use list_packs, search, read_skill, apply_skill, or rebuild_index."
    except Exception as e:
        return f"{label} plugin failed: {e}"
