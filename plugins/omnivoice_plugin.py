r"""
JARVIS Plugin: OmniVoice Multilingual TTS & Voice Studio (plugins/omnivoice_plugin.py)

Lets JARVIS use k2-fsa/OmniVoice (646 languages, voice design, zero-shot voice cloning)
directly from voice commands in any mode (including Gemini Live).
All generated audio, cloned voice prompts, and model caches are stored on the E: drive.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from core.permissions import get_storage_root

PLUGIN = {
    "name": "omnivoice_tts",
    "description": (
        "Use OmniVoice (k2-fsa/OmniVoice) for 646-language speech synthesis, voice design "
        "(gender, age, pitch, accent, dialect, whisper), and zero-shot voice cloning. "
        "Supports speaking text in any OmniVoice voice/language, searching or listing all "
        "646 supported languages, listing voice presets/attributes, cloning a voice from "
        "a reference audio file, or setting the default OmniVoice voice."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "One of: 'speak', 'list_voices', 'list_languages', 'search_language', "
                    "'clone_voice', 'set_voice'."
                ),
            },
            "text": {
                "type": "STRING",
                "description": "Text to synthesize and speak (for 'speak').",
            },
            "language": {
                "type": "STRING",
                "description": "Language name or code from OmniVoice's 646 languages (e.g. 'Tamil', 'ta', 'Japanese', 'Hindi', 'en').",
            },
            "voice_preset": {
                "type": "STRING",
                "description": "Voice preset name (e.g. 'jarvis_british_male', 'indian_female', 'whisper_female') or saved clone name.",
            },
            "instruct": {
                "type": "STRING",
                "description": "Custom voice design attributes (e.g. 'female, young adult, low pitch, british accent').",
            },
            "ref_audio": {
                "type": "STRING",
                "description": "Path to a 3-10 second reference .wav/.mp3 file (for 'clone_voice' or 'speak').",
            },
            "ref_text": {
                "type": "STRING",
                "description": "Optional transcript of the reference audio.",
            },
            "clone_name": {
                "type": "STRING",
                "description": "Name to save the cloned voice under (for 'clone_voice').",
            },
            "query": {
                "type": "STRING",
                "description": "Search term for 'search_language' (e.g. 'Tamil', 'Arabic', 'Chinese').",
            },
        },
        "required": ["action"],
    },
}


def _out_dir() -> Path:
    d = get_storage_root() / "omnivoice_voices" / "output"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _clones_dir() -> Path:
    d = get_storage_root() / "omnivoice_voices" / "clones"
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


def _speak_worker(text: str, language: str, preset: str, instruct: str, ref_audio: str, ref_text: str, player) -> None:
    try:
        import sounddevice as sd
        import soundfile as sf
        from providers import tts_omnivoice as ov

        if not ov.available():
            _show(player, "OMNIVOICE NOT READY", "OmniVoice or PyTorch is still installing or not found in .venv.")
            return

        model = ov.load_model("auto")
        kwargs: dict = {"num_step": 16, "speed": 1.0}
        lang_id = ov.resolve_language(language) if language else ""
        if lang_id:
            kwargs["lang"] = lang_id

        clone_pt = _clones_dir() / f"{preset}.pt" if preset else None
        if clone_pt and clone_pt.is_file():
            from omnivoice import VoiceClonePrompt
            kwargs["voice_clone_prompt"] = VoiceClonePrompt.load(str(clone_pt))
        elif ref_audio and Path(ref_audio).is_file():
            kwargs["ref_audio"] = ref_audio
            if ref_text:
                kwargs["ref_text"] = ref_text
        else:
            ins = instruct or ov.VOICE_PRESETS.get(preset, "")
            if ins:
                kwargs["instruct"] = ins

        audios = model.generate(text=text, **kwargs)
        if not audios:
            _show(player, "OMNIVOICE", "No audio was generated.")
            return

        wav = audios[0]
        ts = time.strftime("%Y%m%d_%H%M%S")
        out_wav = _out_dir() / f"omnivoice_{ts}.wav"
        sf.write(str(out_wav), wav, ov.OMNIVOICE_SAMPLE_RATE)
        sd.play(wav, samplerate=ov.OMNIVOICE_SAMPLE_RATE)
        sd.wait()
        _show(
            player,
            "OMNIVOICE PLAYED",
            f"Text: {text}\nLanguage: {lang_id or 'auto'}\nVoice: {instruct or preset or 'auto'}\nSaved: {out_wav}",
        )
    except Exception as e:
        _show(player, "OMNIVOICE ERROR", f"Synthesis failed: {e}")


def _clone_worker(clone_name: str, ref_audio: str, ref_text: str, player) -> None:
    try:
        from providers import tts_omnivoice as ov
        model = ov.load_model("auto")
        kwargs = {"ref_audio": ref_audio}
        if ref_text:
            kwargs["ref_text"] = ref_text
        prompt = model.create_voice_clone_prompt(**kwargs)
        dest = _clones_dir() / f"{clone_name}.pt"
        prompt.save(str(dest))
        _show(
            player,
            f"VOICE CLONED: {clone_name}",
            f"Saved reusable OmniVoice clone prompt to:\n{dest}\n\nYou can now select '{clone_name}' in OmniVoice settings or voice commands.",
        )
    except Exception as e:
        _show(player, "VOICE CLONE FAILED", f"Could not clone voice: {e}")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        from providers import tts_omnivoice as ov

        action = str(parameters.get("action", "list_voices")).strip().lower()
        text = str(parameters.get("text", "")).strip()
        language = str(parameters.get("language", "")).strip()
        preset = str(parameters.get("voice_preset", "")).strip()
        instruct = str(parameters.get("instruct", "")).strip()
        ref_audio = str(parameters.get("ref_audio", "")).strip()
        ref_text = str(parameters.get("ref_text", "")).strip()
        clone_name = str(parameters.get("clone_name", "")).strip()
        query = str(parameters.get("query", "")).strip()

        if action == "list_voices":
            presets = "\n".join(f"- {k}: {v or '(model auto)'}" for k, v in ov.VOICE_PRESETS.items())
            attrs = "\n".join(f"- {k}: {', '.join(v)}" for k, v in ov.VOICE_DESIGN_ATTRIBUTES.items())
            clones = ov.list_cloned_voices()
            clone_str = ", ".join(clones) if clones else "(none saved yet)"
            content = (
                f"=== BUILT-IN VOICE PRESETS ({len(ov.VOICE_PRESETS)}) ===\n{presets}\n\n"
                f"=== VOICE DESIGN ATTRIBUTES ===\n{attrs}\n\n"
                f"=== SAVED CLONED VOICES (E: DRIVE) ===\n{clone_str}"
            )
            _show(player, "OMNIVOICE VOICES", content)
            return f"OmniVoice has {len(ov.VOICE_PRESETS)} built-in voice presets, full custom voice design attributes, and {len(clones)} saved cloned voices. Shown on the HUD."

        if action in ("list_languages", "search_language"):
            langs = ov.load_languages()
            if query or language:
                q = (query or language).lower()
                matches = [
                    r for r in langs
                    if q in r["name"].lower() or q == r["id"].lower() or q == r["iso3"].lower()
                ]
                lines = [f"- {r['name']} (id: {r['id']}, iso3: {r['iso3']})" for r in matches[:60]]
                _show(
                    player,
                    f"OMNIVOICE LANGUAGES: '{query or language}' ({len(matches)})",
                    "\n".join(lines) or "No matching languages found.",
                )
                return f"Found {len(matches)} OmniVoice languages matching {query or language}. Displayed on the HUD."
            sample = "\n".join(f"- {r['name']} ({r['id']})" for r in langs[:80])
            _show(
                player,
                f"OMNIVOICE LANGUAGES ({len(langs)} TOTAL)",
                f"OmniVoice supports {len(langs)} languages. Showing first 80 (use search_language to filter):\n\n{sample}",
            )
            return f"OmniVoice supports {len(langs)} languages. Displayed the list on the HUD."

        if action == "set_voice":
            from memory.config_manager import save_provider_config
            updates = {}
            if preset:
                updates["voice_preset"] = preset
            if language:
                updates["language"] = ov.resolve_language(language) or language
            if instruct:
                updates["custom_instruct"] = instruct
            if not updates:
                return "Tell me which voice preset, language, or voice description you want to set."
            save_provider_config("omnivoice", updates)
            return f"Updated OmniVoice default voice settings: {', '.join(f'{k}={v}' for k, v in updates.items())}."

        if action == "clone_voice":
            if not clone_name or not ref_audio:
                return "To clone a voice, give me a clone name and the path to a 3 to 10 second reference audio file."
            if not Path(ref_audio).is_file():
                return f"Reference audio file not found: {ref_audio}"
            threading.Thread(
                target=_clone_worker, args=(clone_name, ref_audio, ref_text, player), daemon=True
            ).start()
            return f"Cloning voice '{clone_name}' on the E drive now. I will notify you on the HUD when it finishes."

        if action == "speak":
            if not text:
                return "Tell me the text you want OmniVoice to speak."
            threading.Thread(
                target=_speak_worker,
                args=(text, language, preset, instruct, ref_audio, ref_text, player),
                daemon=True,
            ).start()
            return "Generating speech with OmniVoice now."

        return f"Unknown OmniVoice action '{action}'. Use speak, list_voices, list_languages, search_language, clone_voice, or set_voice."
    except Exception as e:
        return f"OmniVoice plugin failed: {e}"
