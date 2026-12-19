r"""
OmniVoice — massively multilingual zero-shot neural TTS (646 languages, voice design,
and voice cloning) integrated as a first-class JARVIS TTS provider.

Repository: https://github.com/k2-fsa/OmniVoice
All model weights, HuggingFace cache, and cloned voices are stored on the E: drive
under E:\Mark-LVIII-main\jarvis_data\.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
from importlib.util import find_spec
from pathlib import Path
from typing import AsyncIterator, Optional

import numpy as np

from . import audio
from .base import Field

# ── Storage on E: drive ──────────────────────────────────────────────────────
def _storage_root() -> Path:
    try:
        from core.permissions import get_storage_root
        return get_storage_root()
    except Exception:
        return Path(r"E:\Mark-LVIII-main\jarvis_data")


def _hf_cache_dir() -> Path:
    d = _storage_root() / "hf_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _voices_dir() -> Path:
    d = _storage_root() / "omnivoice_voices"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _ensure_e_drive_env() -> None:
    root = _storage_root()
    os.environ.setdefault("HF_HOME", str(root / "hf_cache"))
    os.environ.setdefault("TORCH_HOME", str(root / "torch_cache"))


# ── Voice Design Presets & Attributes (from OmniVoice docs/voice-design.md) ──
VOICE_DESIGN_ATTRIBUTES: dict[str, tuple[str, ...]] = {
    "gender": ("male", "female"),
    "age": ("child", "teenager", "young adult", "middle-aged", "elderly"),
    "pitch": ("very low pitch", "low pitch", "moderate pitch", "high pitch", "very high pitch"),
    "style": ("whisper",),
    "english_accent": (
        "american accent", "british accent", "australian accent", "canadian accent",
        "indian accent", "chinese accent", "korean accent", "japanese accent",
        "portuguese accent", "russian accent",
    ),
    "chinese_dialect": (
        "河南话", "陕西话", "四川话", "贵州话", "云南话", "桂林话",
        "济南话", "石家庄话", "甘肃话", "宁夏话", "青岛话", "东北话",
    ),
}

VOICE_PRESETS: dict[str, str] = {
    "auto": "",
    "jarvis_british_male": "male, middle-aged, low pitch, british accent",
    "jarvis_deep_male": "male, middle-aged, very low pitch, american accent",
    "british_female": "female, young adult, moderate pitch, british accent",
    "american_male": "male, young adult, moderate pitch, american accent",
    "american_female": "female, young adult, moderate pitch, american accent",
    "indian_male": "male, young adult, moderate pitch, indian accent",
    "indian_female": "female, young adult, moderate pitch, indian accent",
    "australian_male": "male, young adult, moderate pitch, australian accent",
    "australian_female": "female, young adult, moderate pitch, australian accent",
    "canadian_male": "male, young adult, moderate pitch, canadian accent",
    "japanese_accent_female": "female, young adult, high pitch, japanese accent",
    "korean_accent_female": "female, young adult, moderate pitch, korean accent",
    "russian_accent_male": "male, middle-aged, low pitch, russian accent",
    "portuguese_accent_male": "male, young adult, moderate pitch, portuguese accent",
    "chinese_accent_female": "female, young adult, moderate pitch, chinese accent",
    "whisper_female": "female, young adult, whisper",
    "whisper_male": "male, young adult, whisper",
    "elderly_narrator_male": "male, elderly, low pitch, british accent",
    "elderly_narrator_female": "female, elderly, moderate pitch, british accent",
    "teen_male": "male, teenager, moderate pitch",
    "teen_female": "female, teenager, high pitch",
    "child_voice": "child, high pitch",
    "sichuan_dialect_female": "女，青年，中音调，四川话",
    "dongbei_dialect_male": "男，青年，中音调，东北话",
    "shaanxi_dialect_male": "男，中年，低音调，陕西话",
}

# ── Full 646-Language Catalog (parsed from OmniVoice/docs/languages.md) ──────
_languages_cache: Optional[list[dict[str, str]]] = None
_languages_lock = threading.Lock()
_LANG_ROW_RE = re.compile(
    r"^\|\s*\d+\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|$"
)


def load_languages() -> list[dict[str, str]]:
    """Return all 646 OmniVoice languages as [{'name', 'id', 'iso3', 'hours'}]."""
    global _languages_cache
    with _languages_lock:
        if _languages_cache is not None:
            return _languages_cache

    rows: list[dict[str, str]] = []
    docs_md = _storage_root() / "OmniVoice" / "docs" / "languages.md"
    cache_json = _voices_dir() / "languages.json"

    if docs_md.is_file():
        try:
            for line in docs_md.read_text(encoding="utf-8", errors="replace").splitlines():
                m = _LANG_ROW_RE.match(line.strip())
                if m:
                    rows.append({
                        "name": m.group(1).strip(),
                        "id": m.group(2).strip(),
                        "iso3": m.group(3).strip(),
                        "hours": m.group(4).strip(),
                    })
            if rows:
                try:
                    cache_json.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
                except Exception:
                    pass
        except Exception:
            rows = []

    if not rows and cache_json.is_file():
        try:
            data = json.loads(cache_json.read_text(encoding="utf-8"))
            if isinstance(data, list):
                rows = data
        except Exception:
            rows = []

    if not rows:
        # Minimal fallback if repo docs were removed
        for code, label in (
            ("en", "English"), ("ta", "Tamil"), ("hi", "Hindi"), ("zh", "Chinese"),
            ("es", "Spanish"), ("fr", "French"), ("de", "German"), ("ja", "Japanese"),
            ("ko", "Korean"), ("ar", "Arabic"), ("ru", "Russian"), ("pt", "Portuguese"),
            ("tr", "Turkish"), ("it", "Italian"), ("te", "Telugu"), ("ml", "Malayalam"),
            ("kn", "Kannada"), ("bn", "Bengali"), ("mr", "Marathi"), ("ur", "Urdu"),
        ):
            rows.append({"name": label, "id": code, "iso3": code, "hours": ""})

    with _languages_lock:
        _languages_cache = rows
    return rows


def resolve_language(query: str) -> str:
    """Resolve a language name, ISO-3, 'id - Name' dropdown entry, or OmniVoice ID."""
    raw = (query or "").strip()
    if " - " in raw:
        raw = raw.split(" - ", 1)[0].strip()
    q = raw.lower()
    if not q or q == "auto":
        return ""
    langs = load_languages()
    for row in langs:
        if row["id"].lower() == q or row["iso3"].lower() == q or row["name"].lower() == q:
            return row["id"]
    for row in langs:
        if q in row["name"].lower():
            return row["id"]
    return q


def list_cloned_voices() -> list[str]:
    clones_dir = _voices_dir() / "clones"
    if not clones_dir.is_dir():
        return []
    return sorted(p.stem for p in clones_dir.glob("*.pt"))


# ── Singleton Model Loader ───────────────────────────────────────────────────
_model = None
_model_device: str = ""
_model_lock = threading.Lock()
OMNIVOICE_SAMPLE_RATE = 24000


def _pick_device(pref: str = "auto") -> tuple[str, object]:
    import torch
    p = (pref or "auto").strip().lower()
    if p == "auto":
        if torch.cuda.is_available():
            return "cuda:0", torch.float16
        if hasattr(torch, "xpu") and torch.xpu.is_available():
            return "xpu", torch.float16
        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            return "mps", torch.float16
        return "cpu", torch.float32
    if p.startswith(("cuda", "xpu", "mps")):
        return p, torch.float16
    return "cpu", torch.float32


def load_model(device_pref: str = "auto", model_id: str = "k2-fsa/OmniVoice"):
    global _model, _model_device
    _ensure_e_drive_env()
    dev, dtype = _pick_device(device_pref)
    with _model_lock:
        if _model is not None and _model_device == dev:
            return _model
        from omnivoice import OmniVoice
        _model = OmniVoice.from_pretrained(
            model_id,
            device_map=dev,
            dtype=dtype,
            cache_dir=str(_hf_cache_dir()),
        )
        _model_device = dev
        return _model


def _array_to_pcm16(arr: np.ndarray) -> bytes:
    a = np.asarray(arr, dtype=np.float32).reshape(-1)
    a = np.clip(a, -1.0, 1.0)
    return (a * 32767.0).astype("<i2").tobytes()


# ── JARVIS TTS Provider Class ────────────────────────────────────────────────
class OmniVoiceTTS:
    def __init__(self, cfg: dict):
        self.voice_preset = str(cfg.get("voice_preset") or "jarvis_british_male").strip()
        self.language = str(cfg.get("language") or "auto").strip()
        self.custom_instruct = str(cfg.get("custom_instruct") or "").strip()
        self.ref_audio = str(cfg.get("ref_audio") or "").strip()
        self.ref_text = str(cfg.get("ref_text") or "").strip()
        self.device = str(cfg.get("device") or "auto").strip()
        self.speed = _num(cfg.get("speed"), 1.0)
        self.num_step = max(4, min(64, int(_num(cfg.get("num_step"), 16))))
        self._log = cfg.get("log") or (lambda _m: None)
        self.last_voice = self.voice_preset

    def _build_kwargs(self, voice: str = "", language: str = "") -> dict:
        kwargs: dict = {
            "num_step": self.num_step,
            "speed": self.speed,
        }
        chosen_lang = resolve_language(language or self.language)
        if chosen_lang:
            kwargs["lang"] = chosen_lang

        # 1. Saved voice clone (.pt)
        preset = (voice or self.voice_preset or "auto").strip()
        clone_pt = _voices_dir() / "clones" / f"{preset}.pt"
        if clone_pt.is_file():
            from omnivoice import VoiceClonePrompt
            kwargs["voice_clone_prompt"] = VoiceClonePrompt.load(str(clone_pt))
            return kwargs

        # 2. Direct reference audio path
        if self.ref_audio and Path(self.ref_audio).is_file():
            kwargs["ref_audio"] = self.ref_audio
            if self.ref_text:
                kwargs["ref_text"] = self.ref_text
            return kwargs

        # 3. Custom instruct or preset instruct
        instruct = self.custom_instruct or VOICE_PRESETS.get(preset, "")
        if not instruct and preset not in ("auto", "") and "," in preset:
            instruct = preset
        if instruct:
            kwargs["instruct"] = instruct
        return kwargs

    def _synth_sync(self, text: str, voice: str = "", language: str = "") -> bytes:
        model = load_model(self.device)
        kwargs = self._build_kwargs(voice=voice, language=language)
        audios = model.generate(text=text, **kwargs)
        if not audios:
            return b""
        return _array_to_pcm16(audios[0])

    async def warmup(self, log=None) -> None:
        if log:
            self._log = log
        try:
            t0 = time.monotonic()
            await asyncio.to_thread(load_model, self.device)
            self._log(f"SYS: OmniVoice ready in {time.monotonic() - t0:.1f}s ({len(load_languages())} languages)")
        except Exception as e:
            self._log(f"SYS: OmniVoice not ready - {type(e).__name__}: {str(e)[:120]}")

    async def speak(self, text: str, voice: str = "",
                    language: str = "") -> AsyncIterator[bytes]:
        from .tts_system import _split
        self.last_voice = voice or self.voice_preset
        for sentence in _split(text, max_chars=260):
            pcm = await asyncio.to_thread(self._synth_sync, sentence, voice, language)
            if not pcm:
                continue
            for piece in audio.chunk(audio.resample(pcm, OMNIVOICE_SAMPLE_RATE, audio.SPEAKER_RATE)):
                yield piece

    def probe(self) -> tuple[bool, str]:
        if not available():
            return False, "OmniVoice or PyTorch is not installed."
        try:
            t0 = time.monotonic()
            pcm = self._synth_sync("OmniVoice is ready.")
            took = time.monotonic() - t0
            secs = len(pcm) / float(OMNIVOICE_SAMPLE_RATE * 2)
            return True, f"Ready in {took:.1f}s, {secs:.1f}s test audio, 24 kHz ({len(load_languages())} languages)"
        except Exception as e:
            return False, f"{type(e).__name__}: {str(e)[:140]}"


def _num(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _make(cfg: dict) -> OmniVoiceTTS:
    return OmniVoiceTTS(cfg)


PROVIDER = {
    "id": "omnivoice",
    "kind": "tts",
    "label": "OmniVoice (646 languages)",
    "hint": "Multilingual neural TTS (646 languages) with voice design & zero-shot voice cloning on E: drive",
    "requires": ("omnivoice", "torch"),
    "install": "omnivoice",
    "catalog": (
        {
            "id": "omnivoice",
            "label": "OmniVoice (646 languages, local)",
            "note": "free - 646 languages - voice design & voice cloning - stored on E: drive",
            "local": True,
            "values": {},
        },
    ),
    "needs": (
        Field("voice_preset", "Voice Preset", kind="choice", choices=(),
              default="jarvis_british_male",
              hint="Built-in voice design presets or saved cloned voices"),
        Field("language", "Language", kind="choice", choices=(),
              default="auto", required=False,
              hint="Auto-detect or choose any of OmniVoice's 646 languages"),
        Field("custom_instruct", "Custom Voice Design (optional)", kind="text",
              default="", required=False,
              hint="e.g. 'female, young adult, low pitch, british accent' or 'whisper'"),
        Field("ref_audio", "Clone Reference Audio Path (optional)", kind="text",
              default="", required=False, advanced=True,
              hint="3-10s .wav file for zero-shot voice cloning"),
        Field("ref_text", "Clone Reference Transcript (optional)", kind="text",
              default="", required=False, advanced=True,
              hint="Exact words spoken in ref_audio (optional)"),
        Field("num_step", "Diffusion Steps", kind="number", default=16,
              required=False, advanced=True, hint="16 is fast, 32 is higher quality"),
        Field("speed", "Speed", kind="number", default=1.0,
              required=False, advanced=True, hint="1.0 is normal"),
        Field("device", "Device", kind="choice", choices=("auto", "cpu", "cuda:0"),
              default="auto", required=False, advanced=True),
    ),
    "caps": {"audio_out": True},
    "factory": _make,
}


def available() -> bool:
    return find_spec("omnivoice") is not None and find_spec("torch") is not None


def choices_for(field_key: str) -> tuple:
    if field_key == "voice_preset":
        return tuple(VOICE_PRESETS.keys()) + tuple(list_cloned_voices())
    if field_key == "language":
        langs = load_languages()
        return ("auto",) + tuple(f"{r['id']} - {r['name']}" for r in langs)
    return ()
