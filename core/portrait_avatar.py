r"""
core/portrait_avatar.py — Real-time animated, talking, reactive portrait avatar
for the JARVIS HUD.

Uses the user's reference portrait image (default: E:\Mark-LVIII-main\jarvis_data\avatar\jarvis_face.jpg,
configurable via config/jarvis_permissions.json -> "avatar_image") and animates it live:
  - 50 Hz audio-driven lip-sync (smooth jaw/lower-lip displacement + inner mouth shading)
  - Natural eye blinking & drowsy lids while sleeping
  - Live facial reactions from core/avatar_reactions.py (smile/frown, asymmetric brow arch,
    brow furrow, expressive head tilt, breathing, and syllable-emphasis nods)
  - Voice-reactive holographic HUD rings & reaction status badge

Implements the exact same interface as core.avatar.HoloAvatar so gui/hud.py can use it
as a drop-in replacement when hud_style == "face".
"""
from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen, QRadialGradient

from core.avatar_reactions import REACTIONS, classify_text

_TAU_OPEN = 0.022
_TAU_SHUT = 0.012
_TAU_REST = 0.055
_TAU_SHAPE = 0.018
_MIC_FLOOR = 0.14
_CLOSE_FRAC = 0.10


def _rate(dt: float, tau: float) -> float:
    return 1.0 - math.exp(-dt / max(1e-4, tau))


def _c(col: QColor, alpha: float) -> QColor:
    c = QColor(col)
    c.setAlpha(max(0, min(255, int(alpha))))
    return c


def default_avatar_image_path() -> Path:
    try:
        from core.permissions import load_permissions, get_storage_root
        cfg = load_permissions()
        raw = str(cfg.get("avatar_image") or "").strip()
        if raw:
            return Path(raw)
        return get_storage_root() / "avatar" / "jarvis_face.jpg"
    except Exception:
        return Path(r"E:\Mark-LVIII-main\jarvis_data\avatar\jarvis_face.jpg")


class PortraitAvatar:
    """Drop-in replacement for HoloAvatar that animates a custom portrait image."""

    SPAN = 2.05

    def __init__(self, image_path: Optional[Path] = None, size: int = 300) -> None:
        self._size = int(size)
        self._image_path = Path(image_path) if image_path else default_avatar_image_path()
        self._base_rgb = self._load_and_crop(self._image_path, self._size)

        # Base coordinate grid for fast cv2.remap local facial warping
        s = self._size
        yy, xx = np.mgrid[0:s, 0:s].astype(np.float32)
        self._xx = xx
        self._yy = yy

        # Precompute smooth Gaussian facial masks from detected landmarks
        self._build_masks()

        # Animation state (mirrors HoloAvatar)
        self._t = 0.0
        self._sway = 0.0
        self._yaw = 0.0
        self._pitch = 0.0
        self._mouth = 0.0
        self._glow = 0.0
        self._scan = -1.0
        self._blink = 0.0
        self._blink_at = 2.8
        self._amp_slow = 0.0
        self._emph = 0.0
        self._lids = 1.0
        self._v_open = 1.0
        self._wide = 0.0
        self._v_peak = 0.18
        self._prev_amp = 0.0
        self._glance = None

        # Reaction blendshape state
        self._reaction_name = "neutral"
        self._reaction_until = 0.0
        self._reaction_intensity = 0.0
        self._r_smile = 0.0
        self._r_brow = 0.0
        self._r_asym = 0.0
        self._r_furrow = 0.0
        self._r_roll = 0.0
        self._r_eye = 0.0

        self._last_warped: Optional[np.ndarray] = None
        self._last_key: tuple = ()

    # ── Image loading & automatic landmark calibration ───────────────────────

    def _load_and_crop(self, path: Path, size: int) -> np.ndarray:
        bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if bgr is None:
            raise FileNotFoundError(f"Could not read avatar image: {path}")
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]

        # Detect face box so we frame the head + upper chest cleanly and place
        # eye/brow/mouth warp anchors accurately for any portrait.
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        fx, fy, fw, fh = int(w * 0.28), int(h * 0.15), int(w * 0.40), int(h * 0.40)
        try:
            fc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
            faces = fc.detectMultiScale(gray, 1.1, 4)
            if len(faces) > 0:
                fx, fy, fw, fh = max(faces, key=lambda r: r[2] * r[3])
        except Exception:
            pass

        # Frame a square crop centered on the face with breathing room for hair + shoulders
        cx = fx + fw * 0.50
        cy = fy + fh * 0.62
        half = max(fw, fh) * 1.18
        half = min(half, min(w, h) * 0.50)

        x0 = int(max(0, min(w - 2 * half, cx - half)))
        y0 = int(max(0, min(h - 2 * half, cy - half)))
        side = int(max(64, min(w - x0, h - y0, round(2 * half))))
        crop = rgb[y0:y0 + side, x0:x0 + side]
        resized = cv2.resize(crop, (size, size), interpolation=cv2.INTER_AREA)

        # Store normalized face anchors inside the cropped [0..size] frame
        scale = size / float(side)
        self._face_cx = (fx + fw * 0.50 - x0) * scale
        self._face_cy = (fy + fh * 0.50 - y0) * scale
        self._face_w = fw * scale
        self._face_h = fh * scale

        # Eye, brow, and mouth anchor centers (in cropped pixel coords)
        self._eye_l = (self._face_cx - self._face_w * 0.20, fy * scale - y0 * scale + self._face_h * 0.38)
        self._eye_r = (self._face_cx + self._face_w * 0.20, fy * scale - y0 * scale + self._face_h * 0.38)
        self._brow_l = (self._eye_l[0], self._eye_l[1] - self._face_h * 0.11)
        self._brow_r = (self._eye_r[0], self._eye_r[1] - self._face_h * 0.11)
        self._mouth_c = (self._face_cx, fy * scale - y0 * scale + self._face_h * 0.815)
        self._mouth_w = self._face_w * 0.20
        return np.ascontiguousarray(resized, dtype=np.uint8)

    def _build_masks(self) -> None:
        xx, yy = self._xx, self._yy
        fw, fh = self._face_w, self._face_h
        mx, my = self._mouth_c
        mw = self._mouth_w

        # Lower jaw / lower-lip mask (drops downward during speech, strictly below upper lip)
        lower_gate = np.clip((yy - (my - fh * 0.005)) / (fh * 0.045), 0.0, 1.0)
        d_jaw = np.hypot((xx - mx) / (mw * 1.25), (yy - (my + fh * 0.065)) / (fh * 0.15))
        self._jaw_mask = (np.exp(-(d_jaw ** 2)) * lower_gate).astype(np.float32)

        # Inner mouth cavity mask (tight horizontal slit between lips, darkens subtly as jaw opens)
        d_cavity = np.hypot((xx - mx) / (mw * 0.62), (yy - (my + fh * 0.018)) / (fh * 0.028))
        self._cavity_mask = (np.exp(-(d_cavity ** 2)) * lower_gate).astype(np.float32)

        # Mouth corners mask (pulls up for smile, down for frown)
        d_cl = np.hypot((xx - (mx - mw * 0.92)) / (mw * 0.65), (yy - my) / (fh * 0.11))
        d_cr = np.hypot((xx - (mx + mw * 0.92)) / (mw * 0.65), (yy - my) / (fh * 0.11))
        self._corner_mask = (np.exp(-(d_cl ** 2)) + np.exp(-(d_cr ** 2))).astype(np.float32)
        self._corner_sign = np.sign(xx - mx).astype(np.float32)

        # Left & right eyebrow masks
        blx, bly = self._brow_l
        brx, bry = self._brow_r
        self._brow_l_mask = np.exp(-(((xx - blx) / (fw * 0.15)) ** 2 + ((yy - bly) / (fh * 0.08)) ** 2)).astype(np.float32)
        self._brow_r_mask = np.exp(-(((xx - brx) / (fw * 0.15)) ** 2 + ((yy - bry) / (fh * 0.08)) ** 2)).astype(np.float32)

        # Eye blink masks (upper eyelid pulls down smoothly over each eye)
        elx, ely = self._eye_l
        erx, ery = self._eye_r
        self._eye_l_mask = np.exp(-(((xx - elx) / (fw * 0.125)) ** 2 + ((yy - ely) / (fh * 0.058)) ** 2)).astype(np.float32)
        self._eye_r_mask = np.exp(-(((xx - erx) / (fw * 0.125)) ** 2 + ((yy - ery) / (fh * 0.058)) ** 2)).astype(np.float32)
        self._eye_mask = np.clip(self._eye_l_mask + self._eye_r_mask, 0.0, 1.0)
        # Sample natural upper-eyelid skin tone right above the eyes for realistic blinks
        sy_l = max(0, min(self._size - 1, int(ely - fh * 0.06)))
        sx_l = max(0, min(self._size - 1, int(elx)))
        sy_r = max(0, min(self._size - 1, int(ery - fh * 0.06)))
        sx_r = max(0, min(self._size - 1, int(erx)))
        skin = 0.5 * (self._base_rgb[sy_l, sx_l].astype(np.float32) + self._base_rgb[sy_r, sx_r].astype(np.float32))
        self._lid_color = (skin * 0.78).astype(np.float32)

    # ── Animation step ───────────────────────────────────────────────────────

    def _mouth_step(self, dt: float, amp: float, live: bool,
                    v_open: float | None, v_level: float | None) -> None:
        if v_open is None:
            shape = 1.0
        else:
            self._v_open += (v_open - self._v_open) * _rate(dt, _TAU_SHAPE)
            shape = self._v_open

        if v_level is None:
            gated = max(0.0, (amp - _MIC_FLOOR) / (1.0 - _MIC_FLOOR))
            drive = (gated ** 0.6) * (shape ** 0.75)
        else:
            self._v_peak = max(v_level, self._v_peak - dt * 0.55)
            ref = max(0.18, self._v_peak)
            q = (v_level - _CLOSE_FRAC * ref) / (ref * (1.0 - _CLOSE_FRAC))
            drive = max(0.0, min(1.0, q)) ** 0.85 * (shape ** 0.75)

        target = min(1.0, drive) if live else 0.0
        tau = _TAU_OPEN if target > self._mouth else (_TAU_SHUT if live else _TAU_REST)
        self._mouth += (target - self._mouth) * _rate(dt, tau)
        if self._mouth < 0.002:
            self._mouth = 0.0

    def step(self, dt: float, amp: float, speaking: bool = False,
             muted: bool = False, state: str = "",
             v_open: float | None = None, v_wide: float = 0.0,
             v_level: float | None = None,
             v_seq: list | None = None, v_hop: float = 0.02) -> None:
        dt = max(0.001, min(0.10, float(dt)))
        self._t += dt
        t = self._t
        amp = max(0.0, min(1.0, float(amp)))
        live = speaking and not muted

        speed = (1.0 if not muted else 0.55) * (1.25 if live else 1.0)
        self._sway += dt * speed
        s = self._sway
        self._yaw = 0.035 * math.sin(s * 0.42) + 0.015 * math.sin(s * 0.91 + 1.1)
        self._pitch = 0.025 * math.sin(s * 0.33 + 0.7)

        if v_seq is not None:
            for lv, op, _wd in v_seq:
                self._mouth_step(v_hop, amp, live, op, lv)
        else:
            self._mouth_step(dt, amp, live, v_open, v_level)

        self._emph += (self._mouth - self._emph) * _rate(dt, 0.055 if self._mouth > self._emph else 0.30)
        env = amp if live else 0.0
        self._amp_slow += (env - self._amp_slow) * _rate(dt, 0.16 if env > self._amp_slow else 0.36)

        wide_t = v_wide if (live and v_open is not None) else 0.0
        self._wide += (max(-1.0, min(1.0, wide_t)) - self._wide) * _rate(dt, 0.035)

        st_u = (state or "").upper()
        asleep = st_u in ("SLEEPING", "STANDBY", "OFFLINE")
        lid_tgt = 0.15 if asleep else 1.0
        self._lids += (lid_tgt - self._lids) * 0.08

        # Live reactions from state + voice prosody when no explicit text reaction is held
        if t >= self._reaction_until:
            if st_u in ("THINKING", "PROCESSING"):
                self._reaction_name = "focused"
                self._reaction_intensity = 0.85
            elif st_u == "LISTENING":
                self._reaction_name = "warm"
                self._reaction_intensity = 0.55
            elif live:
                burst = amp - self._prev_amp
                if burst > 0.25 and amp > 0.60:
                    self._reaction_name = "excited"
                    self._reaction_intensity = 0.78
                    self._reaction_until = t + 1.3
                else:
                    self._reaction_name = "warm"
                    self._reaction_intensity = 0.45 + 0.35 * self._amp_slow
            else:
                self._reaction_name = "neutral"
                self._reaction_intensity = 0.0
        self._prev_amp = amp

        pose = REACTIONS.get(self._reaction_name, REACTIONS["neutral"])
        inten = max(0.0, min(1.2, self._reaction_intensity))
        k_r = _rate(dt, 0.20)
        self._r_smile  += (pose.smile * inten - self._r_smile) * k_r
        self._r_brow   += (pose.brow * inten - self._r_brow) * k_r
        self._r_asym   += (pose.brow_asym * inten - self._r_asym) * k_r
        self._r_furrow += (pose.brow_furrow * inten - self._r_furrow) * k_r
        self._r_roll   += (pose.roll * inten - self._r_roll) * k_r
        self._r_eye    += (pose.eye_open * inten - self._r_eye) * k_r

        self._glow += ((0.0 if muted else amp) - self._glow) * (0.35 if (0.0 if muted else amp) > self._glow else 0.10)
        self._scan += dt * (0.45 + 1.2 * self._glow)
        if self._scan > 1.2:
            self._scan = -1.2

        # Natural blinking
        if self._blink > 0.0:
            self._blink = max(0.0, self._blink - dt * 8.0)
        elif t >= self._blink_at:
            if asleep:
                self._blink_at = t + 5.0
            else:
                self._blink = 1.0
                self._blink_at = t + 2.8 + 3.0 * random.random()

    def glance(self, dx: float, dy: float, hold: float = 1.1) -> None:
        self._glance = (max(-1.0, min(1.0, float(dx))),
                        max(-1.0, min(1.0, float(dy))),
                        self._t + max(0.1, float(hold)))

    def set_reaction(self, name: str, intensity: float = 1.0, hold: float = 4.2) -> None:
        key = (name or "neutral").strip().lower()
        if key not in REACTIONS:
            key = "neutral"
        self._reaction_name = key
        self._reaction_intensity = max(0.0, min(1.2, float(intensity)))
        self._reaction_until = self._t + max(0.5, float(hold))

    def react_to_text(self, text: str) -> None:
        hit = classify_text(text)
        if hit is not None:
            name, intensity, hold = hit
            self.set_reaction(name, intensity=intensity, hold=hold)

    # ── Local facial warping ─────────────────────────────────────────────────

    def _render_frame(self) -> np.ndarray:
        blink_amt = max(self._blink, 1.0 - self._lids)
        key = (
            round(self._mouth, 2),
            round(self._wide, 2),
            round(self._r_smile, 2),
            round(self._r_brow, 2),
            round(self._r_asym, 2),
            round(self._r_furrow, 2),
            round(blink_amt, 2),
        )
        if self._last_warped is not None and key == self._last_key:
            return self._last_warped

        dx = np.zeros_like(self._xx)
        dy = np.zeros_like(self._yy)
        fh = self._face_h
        fw = self._face_w

        # 1. Jaw drop for lip-sync (inverse map: pull pixels from above downward -> subtract dy)
        if self._mouth > 0.01:
            drop_px = self._mouth * fh * 0.052
            dy -= self._jaw_mask * drop_px
            if abs(self._wide) > 0.02:
                dx -= self._corner_sign * self._corner_mask * (self._wide * self._mouth * fw * 0.016)

        # 2. Smile / frown mouth corners (subtle and natural)
        if abs(self._r_smile) > 0.01:
            s = self._r_smile
            dy += self._corner_mask * (s * fh * 0.022)
            dx -= self._corner_sign * self._corner_mask * (max(0.0, s) * fw * 0.015)

        # 3. Eyebrow lift, asymmetric curiosity arch & furrow
        brow_l = self._r_brow * 0.55 - self._r_asym * 0.25 - self._r_furrow * 0.42 + self._amp_slow * 0.35
        brow_r = self._r_brow * 0.55 + self._r_asym * 0.65 - self._r_furrow * 0.42 + self._amp_slow * 0.35
        if abs(brow_l) > 0.01:
            dy += self._brow_l_mask * (brow_l * fh * 0.042)
        if abs(brow_r) > 0.01:
            dy += self._brow_r_mask * (brow_r * fh * 0.042)

        map_x = np.clip(self._xx + dx, 0, self._size - 1)
        map_y = np.clip(self._yy + dy, 0, self._size - 1)
        warped = cv2.remap(
            self._base_rgb, map_x, map_y,
            interpolation=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REPLICATE,
        ).astype(np.float32)

        # Subtle inner mouth darkening when jaw opens so speech reads naturally
        if self._mouth > 0.03:
            dark = np.clip(self._cavity_mask * self._mouth * 0.48, 0.0, 0.52)[:, :, None]
            warped *= (1.0 - dark)

        # Smooth natural eyelid closure on blink / sleep
        if blink_amt > 0.04:
            b = np.clip(self._eye_mask * blink_amt * 0.92, 0.0, 0.92)[:, :, None]
            warped = warped * (1.0 - b) + self._lid_color[None, None, :] * b

        out = np.ascontiguousarray(np.clip(warped, 0, 255).astype(np.uint8))
        self._last_warped = out
        self._last_key = key
        return out

    # ── QPainter rendering ───────────────────────────────────────────────────

    def paint(self, p: QPainter, cx: float, cy: float, r: float,
              primary: QColor, accent: QColor, bg: QColor | None = None) -> None:
        if bg is None:
            bg = QColor(0, 8, 16)
        amp = self._glow

        # Reaction-tinted accent color for the outer energy ring
        ring_col = QColor(primary)
        if self._reaction_name in ("happy", "excited"):
            ring_col = QColor(accent)
        elif self._reaction_name == "concerned":
            ring_col = QColor("#ff5555")
        elif self._reaction_name == "curious":
            ring_col = QColor("#38bdf8")

        # 1. Outer ambient voice-reactive aura
        ar = r * 1.48
        aura = QRadialGradient(cx, cy, ar)
        aura.setColorAt(0.00, _c(ring_col, 48 + 75 * amp))
        aura.setColorAt(0.55, _c(ring_col, 22 + 42 * amp))
        aura.setColorAt(1.00, _c(ring_col, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(aura))
        p.drawEllipse(QRectF(cx - ar, cy - ar, ar * 2, ar * 2))

        # 2. Animated portrait clipped to a clean circle with breathing + head tilt
        frame = self._render_frame()
        h, w, _ = frame.shape
        qimg = QImage(frame.data, w, h, w * 3, QImage.Format.Format_RGB888)

        pr = r * 0.96
        breathe = 1.0 + 0.012 * math.sin(self._sway * 0.9) + self._emph * 0.018
        tilt_deg = math.degrees(self._r_roll) + math.sin(self._sway * 0.45) * 1.4
        ox = self._yaw * r * 0.25
        oy = (self._pitch - self._emph * 0.025) * r * 0.25

        p.save()
        clip = QPainterPath()
        clip.addEllipse(QPointF(cx, cy), pr, pr)
        p.setClipPath(clip)

        p.translate(cx + ox, cy + oy)
        p.rotate(tilt_deg)
        p.scale(breathe, breathe)
        target = QRectF(-pr * 1.04, -pr * 1.04, pr * 2.08, pr * 2.08)
        p.drawImage(target, qimg)

        # Soft edge vignette so portrait blends into the dark HUD
        p.resetTransform()
        vig = QRadialGradient(cx, cy, pr)
        vig.setColorAt(0.00, QColor(0, 0, 0, 0))
        vig.setColorAt(0.72, QColor(0, 0, 0, 18))
        vig.setColorAt(0.93, _c(bg, 150))
        vig.setColorAt(1.00, _c(bg, 235))
        p.setBrush(QBrush(vig))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), pr, pr)

        # Subtle holographic scan sheen
        sy = cy + self._scan * pr
        scan_pen = QPen(_c(ring_col, 24 + 34 * amp), 2.0)
        p.setPen(scan_pen)
        p.drawLine(QPointF(cx - pr, sy), QPointF(cx + pr, sy))
        p.restore()

        # 3. Sleek glowing voice-reactive HUD rings around the portrait
        p.save()
        p.setBrush(Qt.BrushStyle.NoBrush)
        # Inner crisp ring
        p.setPen(QPen(_c(ring_col, 150 + 95 * amp), 1.8))
        p.drawEllipse(QPointF(cx, cy), pr + 3.0, pr + 3.0)
        # Outer rotating segmented arcs
        outer_r = pr + 11.0 + amp * 5.0
        arc_rect = QRectF(cx - outer_r, cy - outer_r, outer_r * 2, outer_r * 2)
        base_deg = int((self._t * 28.0) % 360)
        p.setPen(QPen(_c(ring_col, 120 + 120 * amp), 2.2))
        for start in (0, 120, 240):
            p.drawArc(arc_rect, (base_deg + start) * 16, 68 * 16)
        p.restore()

        # 4. Crisp mood/reaction tag when an active reaction is playing
        if self._reaction_name not in ("neutral", "") and self._reaction_intensity > 0.25:
            p.save()
            try:
                from gui.style import mono_font
                f = mono_font(max(7, int(r * 0.068)), QFont.Weight.Bold)
            except Exception:
                f = p.font()
                f.setPointSize(max(7, int(r * 0.068)))
                f.setBold(True)
            p.setFont(f)
            p.setPen(_c(ring_col, 210))
            label = f"[ {self._reaction_name.upper()} ]"
            p.drawText(
                QRectF(cx - pr, cy - pr - 32, pr * 2, 22),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                label,
            )
            p.restore()
