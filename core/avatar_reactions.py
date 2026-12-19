"""
core/avatar_reactions.py — Audio2Face / FACS-inspired facial reaction engine
for JARVIS's 3D animated human head.

Maps conversational sentiment, punctuation, and voice prosody to smooth 3D
blendshape targets (smile/frown, brow lift, asymmetric brow arch, inner brow
furrow, 3D head roll, and eye openness).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReactionPose:
    name: str
    smile: float = 0.0        # -1.0 (frown) .. +1.0 (broad smile)
    brow: float = 0.0         # -0.5 (low) .. +1.0 (raised)
    brow_asym: float = 0.0    # -1.0 .. +1.0 (one brow arched higher)
    brow_furrow: float = 0.0  # 0.0 .. 1.0 (inner brows pulled in/down)
    roll: float = 0.0         # radians, 3D Z-axis head tilt
    eye_open: float = 0.0     # -0.25 (warm squint) .. +0.30 (wide eyes)


REACTIONS: dict[str, ReactionPose] = {
    "neutral":   ReactionPose("neutral",   smile=0.00,  brow=0.00,  brow_asym=0.00, brow_furrow=0.00, roll=0.00,  eye_open=0.00),
    "warm":      ReactionPose("warm",      smile=0.42,  brow=0.14,  brow_asym=0.00, brow_furrow=0.00, roll=0.04,  eye_open=-0.06),
    "happy":     ReactionPose("happy",     smile=0.78,  brow=0.28,  brow_asym=0.00, brow_furrow=0.00, roll=0.06,  eye_open=-0.10),
    "excited":   ReactionPose("excited",   smile=0.92,  brow=0.65,  brow_asym=0.08, brow_furrow=0.00, roll=-0.05, eye_open=0.22),
    "curious":   ReactionPose("curious",   smile=0.15,  brow=0.22,  brow_asym=0.85, brow_furrow=0.00, roll=0.11,  eye_open=0.12),
    "focused":   ReactionPose("focused",   smile=-0.08, brow=-0.22, brow_asym=0.00, brow_furrow=0.78, roll=-0.03, eye_open=-0.05),
    "concerned": ReactionPose("concerned", smile=-0.52, brow=0.15,  brow_asym=-0.15, brow_furrow=0.82, roll=-0.07, eye_open=0.05),
    "surprised": ReactionPose("surprised", smile=0.10,  brow=0.85,  brow_asym=0.00, brow_furrow=0.00, roll=0.03,  eye_open=0.28),
}

_HAPPY_WORDS = (
    "hello", "hi ", "hey ", "good morning", "good evening", "good afternoon",
    "welcome", "thank", "thanks", "glad", "happy", "done", "ready", "success",
    "completed", "perfect", "nice", "love", "cheers", "haha", "smile",
    "வணக்கம்", "நன்றி", "மகிழ்ச்சி", "நல்லது",
)
_EXCITED_WORDS = (
    "awesome", "amazing", "fantastic", "incredible", "brilliant", "excellent",
    "congratulations", "woohoo", "great news", "super", "wonderful", "yay",
)
_CONCERNED_WORDS = (
    "error", "failed", "sorry", "unfortunately", "cannot", "couldn't", "unable",
    "warning", "crash", "offline", "missing", "denied", "problem", "issue",
    "மன்னிக்கவும்", "பிழை",
)
_FOCUSED_WORDS = (
    "analyzing", "searching", "compiling", "building", "checking", "calculating",
    "researching", "installing", "processing", "nvidia", "cuda", "code", "debugging",
)
_SURPRISED_WORDS = (
    "whoa", "wow", "wait what", "really?", "unexpected", "breaking news", "oh!",
)


def classify_text(text: str) -> tuple[str, float, float] | None:
    """Classify a logged/spoken line into (reaction_name, intensity, hold_seconds)."""
    raw = (text or "").strip()
    if not raw:
        return None
    low = raw.lower()

    if low.startswith("err:"):
        return ("concerned", 0.9, 4.5)

    # Strip speaker prefixes like "JARVIS:", "AI:", "YOU:", "SYS:"
    for prefix in ("jarvis:", "ai:", "you:", "sys:"):
        if low.startswith(prefix):
            low = low[len(prefix):].strip()
            break

    if not low:
        return None

    if any(w in low for w in _CONCERNED_WORDS):
        return ("concerned", 0.85, 4.2)
    if any(w in low for w in _SURPRISED_WORDS):
        return ("surprised", 0.9, 3.2)
    if any(w in low for w in _EXCITED_WORDS) or low.count("!") >= 2:
        return ("excited", 0.95, 4.0)
    if "?" in low:
        return ("curious", 0.9, 4.2)
    if any(w in low for w in _HAPPY_WORDS) or "!" in low:
        return ("happy", 0.82, 4.2)
    if any(w in low for w in _FOCUSED_WORDS):
        return ("focused", 0.85, 3.8)

    return None
