r"""
JARVIS Plugin: Application Downloader & Installer (plugins/app_downloader.py)

Search and install Windows applications via winget, or download installers directly
to E:\Mark-LVIII-main\jarvis_data\downloads\ (never filling up the C: drive).
Respects core/confirm.py and config/jarvis_permissions.json.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import threading
import urllib.parse
from pathlib import Path

from core import confirm
from core.permissions import get_storage_root

PLUGIN = {
    "name": "download_application",
    "description": (
        "Download or install applications on Windows. Supports searching for apps with "
        "winget, installing an app by name or package ID, downloading an installer from "
        "a direct URL to the E drive, and listing downloaded installers. Use this whenever "
        "the user asks to download, install, or get an application or software."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: 'search', 'install', 'download_url', 'list_downloads'.",
            },
            "app_name": {
                "type": "STRING",
                "description": "Application name or winget package ID (e.g. 'VLC', 'Spotify', 'Git.Git').",
            },
            "url": {
                "type": "STRING",
                "description": "Direct http/https download URL (for 'download_url').",
            },
            "filename": {
                "type": "STRING",
                "description": "Optional filename to save as on E: drive (for 'download_url').",
            },
        },
        "required": ["action"],
    },
}


def _downloads_dir() -> Path:
    d = get_storage_root() / "downloads"
    d.mkdir(parents=True, exist_ok=True)
    return d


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


def _search_worker(app_name: str, player) -> None:
    winget = shutil.which("winget")
    if not winget:
        _show(player, "APP SEARCH", "winget is not installed on this system.")
        return
    try:
        proc = subprocess.run(
            [winget, "search", "--accept-source-agreements", app_name],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        out = (proc.stdout or proc.stderr or "").strip()
        lines = [ln for ln in out.splitlines() if ln.strip()][:25]
        _show(player, f"WINGET SEARCH: {app_name}", "\n".join(lines) or "No matches found.")
    except Exception as e:
        _show(player, "APP SEARCH ERROR", f"Search failed: {e}")


def _install_app(app_name: str, player) -> str:
    winget = shutil.which("winget")
    if not winget:
        return "winget is not available on this Windows system."
    dl_dir = _downloads_dir()
    log_file = dl_dir / "install.log"
    try:
        proc = subprocess.run(
            [
                winget, "install", app_name,
                "--accept-package-agreements",
                "--accept-source-agreements",
                "--silent",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
        )
        combined = f"=== winget install {app_name} (exit={proc.returncode}) ===\n{proc.stdout}\n{proc.stderr}\n"
        try:
            with log_file.open("a", encoding="utf-8") as f:
                f.write(combined)
        except Exception:
            pass
        if proc.returncode == 0:
            _show(player, f"INSTALLED: {app_name}", combined[-2500:])
            return f"Successfully installed {app_name}."
        _show(player, f"INSTALL ISSUE: {app_name}", combined[-2500:])
        return f"winget exited with code {proc.returncode} while installing {app_name}. Details are on the HUD."
    except Exception as e:
        _show(player, f"INSTALL FAILED: {app_name}", str(e))
        return f"Failed to install {app_name}: {e}"


def _download_worker(url: str, filename: str, player) -> None:
    try:
        import requests
        dl_dir = _downloads_dir()
        if not filename:
            parsed = urllib.parse.urlparse(url)
            base = Path(parsed.path).name
            filename = re.sub(r"[^a-zA-Z0-9._-]", "_", base) or "downloaded_installer.bin"
        dest = dl_dir / filename
        total = 0
        with requests.get(url, stream=True, timeout=60) as resp:
            resp.raise_for_status()
            with dest.open("wb") as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)
                        total += len(chunk)
        if total == 0:
            _show(player, "DOWNLOAD FAILED", f"Downloaded 0 bytes from {url}.")
            return
        mb = total / (1024 * 1024)
        _show(player, "DOWNLOAD COMPLETE", f"File: {dest}\nSize: {mb:.2f} MB\nSource: {url}")
    except Exception as e:
        _show(player, "DOWNLOAD FAILED", f"Could not download {url}: {e}")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str(parameters.get("action", "search")).strip().lower()
        app_name = str(parameters.get("app_name", "")).strip()
        url = str(parameters.get("url", "")).strip()
        filename = str(parameters.get("filename", "")).strip()

        if action == "list_downloads":
            dl_dir = _downloads_dir()
            files = sorted(p for p in dl_dir.iterdir() if p.is_file())
            if not files:
                return f"No files downloaded yet in {dl_dir}."
            lines = [f"- {p.name} ({p.stat().st_size / (1024 * 1024):.2f} MB)" for p in files]
            _show(player, "E: DRIVE DOWNLOADS", f"Folder: {dl_dir}\n\n" + "\n".join(lines))
            return f"You have {len(files)} downloaded files on the E drive. Listed them on the HUD."

        if action == "search":
            if not app_name:
                return "Tell me the name of the application to search for."
            threading.Thread(target=_search_worker, args=(app_name, player), daemon=True).start()
            return f"Searching winget for {app_name}. Results will appear on the HUD shortly."

        if action == "download_url":
            if not url.lower().startswith(("http://", "https://")):
                return "Please provide a valid http or https URL to download."
            threading.Thread(target=_download_worker, args=(url, filename, player), daemon=True).start()
            return "Started downloading the file to your E drive downloads folder."

        if action == "install":
            if not app_name:
                return "Tell me which application you want to download and install."
            return confirm.request(
                key="install_app",
                title=f"Install {app_name}",
                detail=f"Run winget install for '{app_name}' (logs stored on E: drive).",
                run=lambda: _install_app(app_name, player),
            )

        return f"Unknown action '{action}'. Use search, install, download_url, or list_downloads."
    except Exception as e:
        return f"Application downloader plugin failed: {e}"
