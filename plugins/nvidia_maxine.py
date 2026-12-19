r"""
JARVIS Plugin: NVIDIA Maxine NIM Clients (plugins/nvidia_maxine.py)

Integrates NVIDIA-Maxine/nim-clients stored on E:\Mark-LVIII-main\jarvis_data\nim-clients:
  - 3D Body Pose (77-joint Nova skeleton estimation + video overlay)
  - Audio2Face-2D (portrait-image talking face animation)
  - Listing & status for all Maxine NIM clients (lipsync, eye-contact, studio-voice,
    relighting, bnr, active-speaker-detection)

All outputs and logs are stored on the E: drive under E:\Mark-LVIII-main\jarvis_data\maxine_outputs\.
"""
from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

from core.permissions import get_storage_root
from memory.config_manager import get_plugin_config

PLUGIN = {
    "name": "nvidia_maxine",
    "description": (
        "Run NVIDIA Maxine NIM clients stored on the E drive: 3D Body Pose estimation "
        "on video, Audio2Face-2D talking-face animation from a portrait image + audio, "
        "or list available Maxine NIM clients (body-pose, audio2face-2d, lipsync, "
        "eye-contact, studio-voice, relighting, bnr, active-speaker-detection)."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: 'list_clients', 'body_pose', 'audio2face_2d', 'list_outputs'.",
            },
            "input_video": {
                "type": "STRING",
                "description": "Path to input MP4/MKV video (for 'body_pose'; defaults to sample video).",
            },
            "bbox_file": {
                "type": "STRING",
                "description": "Path to tracked bounding-box .txt file (for 'body_pose'; defaults to sample bbox).",
            },
            "portrait_image": {
                "type": "STRING",
                "description": "Path to portrait reference image PNG/JPG (for 'audio2face_2d').",
            },
            "audio_file": {
                "type": "STRING",
                "description": "Path to input speech WAV file (for 'audio2face_2d'; defaults to sample audio).",
            },
            "target": {
                "type": "STRING",
                "description": "Optional NIM gRPC target host:port (overrides plugin setting).",
            },
        },
        "required": ["action"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": "nvidia_maxine",
    "title": "NVIDIA MAXINE NIM",
    "fields": [
        {
            "key": "nvidia_api_key",
            "label": "NVIDIA API Key (nvapi-...)",
            "type": "password",
            "default": "",
        },
        {
            "key": "body_pose_target",
            "label": "Body Pose NIM Target",
            "type": "text",
            "default": "localhost:8001",
        },
        {
            "key": "audio2face_target",
            "label": "Audio2Face-2D NIM Target",
            "type": "text",
            "default": "grpc.nvcf.nvidia.com:443",
        },
    ],
}


def _nim_root() -> Path:
    return get_storage_root() / "nim-clients"


def _out_dir() -> Path:
    d = get_storage_root() / "maxine_outputs"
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


def _find_script(client_dir: Path, name_hint: str) -> Path | None:
    for p in client_dir.rglob("*.py"):
        if name_hint in p.name.lower() and "interface" not in str(p.parent).lower():
            return p
    return None


def _run_body_pose(input_video: str, bbox_file: str, target: str, player) -> None:
    bp_dir = _nim_root() / "body-pose"
    script = bp_dir / "scripts" / "body_pose.py"
    if not script.is_file():
        _show(player, "NVIDIA MAXINE ERROR", f"Body Pose script not found at {script}")
        return

    video = Path(input_video) if input_video else (bp_dir / "assets" / "sample_video.mp4")
    bbox = Path(bbox_file) if bbox_file else (bp_dir / "assets" / "sample_bbox.txt")
    if not video.is_file():
        _show(player, "NVIDIA MAXINE ERROR", f"Input video not found: {video}")
        return
    if not bbox.is_file():
        _show(player, "NVIDIA MAXINE ERROR", f"Bounding box file not found: {bbox}")
        return

    ts = time.strftime("%Y%m%d_%H%M%S")
    out_jsonl = _out_dir() / f"body_pose_{ts}.jsonl"
    out_mp4 = _out_dir() / f"body_pose_{ts}.mp4"
    log_file = _out_dir() / f"body_pose_{ts}.log"

    cmd = [
        sys.executable,
        str(script),
        "--target", target,
        "--input", str(video),
        "--bbox-file", str(bbox),
        "--output", str(out_jsonl),
        "--render-output", str(out_mp4),
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(bp_dir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        combined = f"CMD: {' '.join(cmd)}\nEXIT: {proc.returncode}\n\n{proc.stdout}\n{proc.stderr}"
        log_file.write_text(combined, encoding="utf-8")
        if proc.returncode == 0 and out_jsonl.is_file():
            _show(player, "MAXINE 3D BODY POSE DONE", f"Poses: {out_jsonl}\nVideo: {out_mp4}\nLog: {log_file}")
            if player and out_mp4.is_file():
                try:
                    player.show_video(str(out_mp4), "NVIDIA Maxine 3D Body Pose")
                except Exception:
                    pass
        else:
            _show(
                player,
                "MAXINE BODY POSE ISSUE",
                f"Exited with code {proc.returncode}. Make sure the Body Pose NIM server is reachable at {target}.\n\n{combined[-2000:]}",
            )
    except Exception as e:
        _show(player, "MAXINE BODY POSE ERROR", str(e))


def _run_audio2face(portrait: str, audio: str, target: str, api_key: str, player) -> None:
    a2f_dir = _nim_root() / "audio2face-2d"
    script = _find_script(a2f_dir, "audio2face")
    if not script:
        _show(player, "NVIDIA MAXINE ERROR", f"Audio2Face-2D script not found under {a2f_dir}")
        return

    img = Path(portrait) if portrait else (a2f_dir / "assets" / "sample_image.png")
    if not img.is_file():
        imgs = list((a2f_dir / "assets").glob("*.png")) + list((a2f_dir / "assets").glob("*.jpg"))
        if imgs:
            img = imgs[0]
    wav = Path(audio) if audio else (a2f_dir / "assets" / "sample_audio.wav")
    if not img.is_file() or not wav.is_file():
        _show(player, "NVIDIA MAXINE ERROR", f"Portrait ({img}) or audio ({wav}) file not found.")
        return

    ts = time.strftime("%Y%m%d_%H%M%S")
    out_mp4 = _out_dir() / f"audio2face_{ts}.mp4"
    log_file = _out_dir() / f"audio2face_{ts}.log"

    cmd = [
        sys.executable,
        str(script),
        "--target", target,
        "--portrait-input", str(img),
        "--audio-input", str(wav),
        "--output", str(out_mp4),
    ]
    if api_key:
        cmd += ["--ssl-mode", "MTLS" if "localhost" in target else "TLS", "--metadata", f"authorization,Bearer {api_key}"]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(a2f_dir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        combined = f"CMD: {' '.join(cmd)}\nEXIT: {proc.returncode}\n\n{proc.stdout}\n{proc.stderr}"
        log_file.write_text(combined, encoding="utf-8")
        if proc.returncode == 0 and out_mp4.is_file():
            _show(player, "MAXINE AUDIO2FACE-2D DONE", f"Animated video: {out_mp4}\nLog: {log_file}")
            if player:
                try:
                    player.show_video(str(out_mp4), "NVIDIA Audio2Face-2D")
                except Exception:
                    pass
        else:
            _show(
                player,
                "MAXINE AUDIO2FACE-2D ISSUE",
                f"Exited with code {proc.returncode}. Check NIM target ({target}) and NVIDIA API key in Settings -> Plugins.\n\n{combined[-2000:]}",
            )
    except Exception as e:
        _show(player, "MAXINE AUDIO2FACE-2D ERROR", str(e))


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str(parameters.get("action", "list_clients")).strip().lower()
        cfg = get_plugin_config("nvidia_maxine")

        if action == "list_clients":
            root = _nim_root()
            if not root.is_dir():
                return f"NVIDIA Maxine nim-clients folder not found at {root}."
            clients = sorted(
                d.name for d in root.iterdir()
                if d.is_dir() and not d.name.startswith(".") and d.name not in ("tools", "utils")
            )
            _show(player, "NVIDIA MAXINE NIM CLIENTS (E: DRIVE)", f"Location: {root}\n\n" + "\n".join(f"- {c}" for c in clients))
            return f"Found {len(clients)} NVIDIA Maxine NIM clients on the E drive, including body-pose and audio2face-2d. Listed on the HUD."

        if action == "list_outputs":
            files = sorted(_out_dir().iterdir(), reverse=True)
            if not files:
                return f"No NVIDIA Maxine outputs yet in {_out_dir()}."
            _show(player, "MAXINE OUTPUTS (E: DRIVE)", "\n".join(f"- {f.name}" for f in files[:30]))
            return f"You have {len(files)} NVIDIA Maxine output files on the E drive."

        if action == "body_pose":
            target = str(parameters.get("target") or cfg.get("body_pose_target") or "localhost:8001").strip()
            video = str(parameters.get("input_video") or "").strip()
            bbox = str(parameters.get("bbox_file") or "").strip()
            threading.Thread(target=_run_body_pose, args=(video, bbox, target, player), daemon=True).start()
            return f"Started NVIDIA Maxine 3D Body Pose client against {target}. Output will be saved on the E drive."

        if action == "audio2face_2d":
            target = str(parameters.get("target") or cfg.get("audio2face_target") or "grpc.nvcf.nvidia.com:443").strip()
            portrait = str(parameters.get("portrait_image") or "").strip()
            audio = str(parameters.get("audio_file") or "").strip()
            api_key = str(cfg.get("nvidia_api_key") or "").strip()
            threading.Thread(target=_run_audio2face, args=(portrait, audio, target, api_key, player), daemon=True).start()
            return f"Started NVIDIA Maxine Audio2Face-2D client against {target}. Output will be saved on the E drive."

        return f"Unknown Maxine action '{action}'. Use list_clients, body_pose, audio2face_2d, or list_outputs."
    except Exception as e:
        return f"NVIDIA Maxine plugin failed: {e}"
