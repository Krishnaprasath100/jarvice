"""The HUD's animated Spider-Man mask, rendered with the shared CPU rasterizer."""
from __future__ import annotations

import math
import random
from functools import lru_cache

import cv2
import numpy as np
from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import (QColor, QImage, QPainter, QPainterPath,
                         QPen, QRadialGradient)

from core.android_avatar import _AA_KERNEL, _gradient, _path, _rasterize
from core.avatar import _c
from core.avatar_reactions import REACTIONS, classify_text

_CAM_D = 4.4
_TAU_OPEN = 0.022
_TAU_SHUT = 0.012
_TAU_REST = 0.055
_TAU_SHAPE = 0.018
_MIC_FLOOR = 0.14
_CLOSE_FRAC = 0.10


def _rate(dt: float, tau: float) -> float:
    return 1.0 - math.exp(-dt / max(1e-4, tau))


_TEX = 1024
_EXTENT = 1.92


def _sculpt(longitude, latitude):
    """Sample the skull and the fabric stretched over brow, nose and chin."""
    ct = np.cos(longitude)
    y = np.sin(latitude)
    sp = np.cos(latitude)
    front = np.maximum(ct, 0)
    jaw = np.clip((-y - .22) / .78, 0, 1)
    x = .755 * sp * np.sin(longitude) * (1 - .18*jaw**1.3)
    z = .855 * sp * ct + .39 * jaw**2
    y = y + .155 * jaw * (1 - front) * sp
    def bulge(cx, cy, w, h):
        return np.exp(-((abs(x)-cx)/w)**2 - ((y-cy)/h)**2)
    z += front**2 * (.035*bulge(.25, .29, .25, .12)
                     + .064*bulge(0, -.025, .108, .30)
                     + .107*bulge(0, -.186, .109, .105)
                     + .056*bulge(.36, -.15, .16, .155)
                     + .055*bulge(0, -.405, .26, .16)
                     + .064*bulge(0, -.78, .24, .17))
    return np.column_stack((x, y, z)).astype(np.float32)


def _build_spidey_head_mesh():
    # A grid with the longitude seam behind the head. Shared UVs keep each
    # web intersection attached to its vertex even during speech.
    rows, cols = 37, 48
    lat, lon = np.mgrid[np.pi/2:-np.pi/2:complex(rows), -np.pi:np.pi:complex(cols+1)]
    lat, lon = lat.ravel(), lon.ravel()
    vertices = _sculpt(lon, lat)
    a = np.arange(len(lon)).reshape(rows, cols+1)[:-1, :-1].ravel()
    b = a + cols + 1
    faces = np.vstack((np.column_stack((a, b, a+1)),
                       np.column_stack((b, b+1, a+1)))).astype(np.int32)
    x, y, z = vertices.T
    jaw = np.clip((-y-.21)/.76, 0, 1)**1.4 * np.clip((z+.08)/.52, 0, 1)
    # Azimuthal coordinates about the bridge, continuous over crown and chin.
    ax, ay = np.cos(lat)*np.sin(lon), np.sin(lat)
    radius = np.hypot(ax, ay)
    scale = np.arctan2(radius, np.cos(lat)*np.cos(lon)) / np.maximum(radius, 1e-6)
    uv = np.column_stack((.79*ax*scale, -ay*scale))
    uv = ((1 + uv/_EXTENT) * (_TEX-1)/2).astype(np.float32)
    return vertices, jaw, faces, uv


@lru_cache(maxsize=1)
def _fabric():
    """Bake scalloped ribs, seam shadows and a staggered knit into one atlas."""
    axis = np.linspace(-_EXTENT, _EXTENT, _TEX, dtype=np.float32)
    x, y = axis[None, :], axis[:, None]
    radius = np.hypot(x, y)
    angle = np.arctan2(y, x)
    sector = np.pi / 8
    offset = (angle + sector/2) % sector - sector/2
    cross = 1 - (2*offset/sector)**2
    ring = radius / (1 - .080*cross)
    radial = radius * np.abs(np.sin(offset))
    transverse = np.abs((ring + .126) % .252 - .126)
    distance = np.minimum(radial, transverse)
    rib = np.clip((.009 - distance)*400, 0, 1)
    relief = np.exp(-(distance/.006)**2)
    highlight = cv2.Sobel(relief, cv2.CV_32F, 1, 0) + cv2.Sobel(relief, cv2.CV_32F, 0, 1)
    thread = 2*np.pi/.018
    knit = np.sin((x + y)*thread) * np.sin((x - y)*thread)
    weave = 1 + .15*knit - .44*np.exp(-(distance/.014)**2)
    weave += np.random.default_rng(27).normal(0, .034, weave.shape).astype(np.float32)
    # The ribs catch an upper-left strip of light, with a dark contact edge.
    metal = (.15 + .10*relief + .055*highlight).clip(.045, .64)
    cloth = weave*(1-rib)
    rgb = cv2.merge((cloth + rib*metal*.48, cloth + rib*metal*1.55, cloth + rib*metal*1.75))
    return np.clip(rgb*180, 0, 255).astype(np.uint8)


def _studio(primary):
    """Satin crimson under a large key, narrow cool edge and reflected fill."""
    y, x = np.mgrid[1:-1:257j, -1:1:257j].astype(np.float32)
    z = np.sqrt(np.maximum(0, 1-x*x-y*y))
    key = np.maximum(0, -.51*x + .59*y + .62*z)
    soft = np.exp(-((x+.36)/.34)**2 - ((y-.54)/.27)**2)
    edge = np.exp(-((x-.89)/.11)**2 - ((y-.11)/.68)**4)
    bounce = np.maximum(0, .50*x - .75*y + .27*z)
    fresnel = (1-z)**3
    tint = np.array(primary.getRgbF()[:3], np.float32)
    rgb = (.11 + .87*key + .19*bounce)[..., None] * np.array([215, 16, 27], np.float32)
    rgb += (soft*49 + 11*key + 55*fresnel)[..., None]
    rgb += (edge*146 + fresnel*53)[..., None] * (.34 + .66*tint)
    return np.clip(rgb, 0, 255).astype(np.uint8)


class SpiderMan3DAvatar:
    """True 3D animated Spider-Man mask with expressive mechanical lenses & reactions."""

    SPAN = 2.31

    def __init__(self) -> None:
        self._v0, self._jaw, self._f, self._uv = _build_spidey_head_mesh()
        self._fabric = _fabric()
        self._light_key = self._frame_key = None
        self.set_view(1., (0., 0.))
        self._v = np.empty_like(self._v0)

        # Animation state
        self._t = 0.0
        self._sway = 0.0
        self._yaw = 0.0
        self._pitch = 0.0
        self._mouth = 0.0
        self._glow = 0.0
        self._blink = 0.0
        self._blink_at = 3.0
        self._amp_slow = 0.0
        self._emph = 0.0
        self._lids = 1.0
        self._v_open = 1.0
        self._v_peak = 0.18
        self._prev_amp = 0.0
        self._glance = None
        self._gaze = [0.0, 0.0]

        # Reaction state
        self._reaction_name = "neutral"
        self._reaction_until = 0.0
        self._reaction_intensity = 0.0
        self._r_smile = 0.0
        self._r_brow = 0.0
        self._r_asym = 0.0
        self._r_furrow = 0.0
        self._r_roll = 0.0
        self._r_eye = 0.0

    def set_view(self, motion, pointer):
        self._motion = float(motion)
        self._pointer = pointer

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

        speed = (1.0 if not muted else 0.55) * (1.35 if live else 1.0)
        self._sway += dt * speed
        s = self._sway
        target = self._pointer
        if self._glance and self._glance[2] > t:
            target = self._glance[:2]
        for i in range(2):
            self._gaze[i] += (target[i] - self._gaze[i]) * _rate(dt, .13)
        self._yaw = .065*math.sin(.66*s) + .285*self._gaze[0]
        self._pitch = .029*math.sin(.81*s) + .125*self._gaze[1]

        if v_seq is not None and live:
            for lv, op, _wd in v_seq:
                self._mouth_step(v_hop, amp, live, op, lv)
        else:
            self._mouth_step(dt, amp, live, v_open, v_level)

        self._emph += (self._mouth - self._emph) * _rate(dt, 0.055 if self._mouth > self._emph else 0.30)
        self._pitch -= self._emph * 0.045
        self._yaw += 0.024 * math.sin(t * 1.9) * self._emph

        self._yaw *= self._motion
        self._pitch *= self._motion

        env = amp if live else 0.0
        self._amp_slow += (env - self._amp_slow) * _rate(dt, 0.14 if env > self._amp_slow else 0.32)

        st_u = (state or "").upper()
        asleep = st_u in ("SLEEPING", "STANDBY", "OFFLINE")
        self._lids += ((.48 if asleep else 1.0) - self._lids) * _rate(dt, .21)

        if t >= self._reaction_until:
            if st_u in ("THINKING", "PROCESSING"):
                self._reaction_name = "focused"
                self._reaction_intensity = 0.90
            elif st_u == "LISTENING":
                self._reaction_name = "warm"
                self._reaction_intensity = 0.60
            elif live:
                burst = amp - self._prev_amp
                if burst > 0.24 and amp > 0.58:
                    self._reaction_name = "excited"
                    self._reaction_intensity = 0.88
                    self._reaction_until = t + 1.4
                else:
                    self._reaction_name = "happy"
                    self._reaction_intensity = 0.48 + 0.40 * self._amp_slow
            else:
                self._reaction_name = "neutral"
                self._reaction_intensity = 0.0
        self._prev_amp = amp

        pose = REACTIONS.get(self._reaction_name, REACTIONS["neutral"])
        inten = max(0.0, min(1.2, self._reaction_intensity))
        k_r = _rate(dt, 0.16)  # snappy expressive lens shutter response!
        self._r_smile  += (pose.smile * inten - self._r_smile) * k_r
        self._r_brow   += (pose.brow * inten - self._r_brow) * k_r
        self._r_asym   += (pose.brow_asym * inten - self._r_asym) * k_r
        self._r_furrow += (pose.brow_furrow * inten - self._r_furrow) * k_r
        self._r_roll   += (pose.roll * inten - self._r_roll) * k_r
        self._r_eye    += (pose.eye_open * inten - self._r_eye) * k_r

        self._glow += (env - self._glow) * _rate(dt, .04 if env > self._glow else .17)

        # The shutter snaps closed, pauses, then opens more slowly.
        elapsed = t - self._blink_at
        if asleep or not self._motion:
            self._blink = 0.
            self._blink_at = t + 2.6
        elif elapsed >= .218:
            self._blink = 0.
            self._blink_at = t + 2.6 + 3.2 * random.random()
        elif elapsed >= 0:
            phase = min(1., elapsed/.067, (.218-elapsed)/.123)
            self._blink = phase*phase*(3-2*phase)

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

    # ── 3D Rotation & Projection ─────────────────────────────────────────────

    def _rot_matrix(self) -> np.ndarray:
        cy, sy = math.cos(self._yaw), math.sin(self._yaw)
        cp, sp = math.cos(self._pitch), math.sin(self._pitch)
        cr, sr = math.cos(self._r_roll*self._motion), math.sin(self._r_roll*self._motion)
        m_yp = np.array([
            [cy, 0.0, sy],
            [sp * sy, cp, -sp * cy],
            [-cp * sy, sp, cp * cy],
        ], dtype=np.float32)
        m_r = np.array([
            [cr, -sr, 0.0],
            [sr,  cr, 0.0],
            [0.0, 0.0, 1.0],
        ], dtype=np.float32)
        return m_yp @ m_r

    def _project(self, pts: np.ndarray, cx: float, cy: float, r: float):
        w = np.maximum(0.35, _CAM_D - pts[:, 2])
        k = (_CAM_D / w) * r
        return cx + pts[:, 0] * k, cy - pts[:, 1] * k

    def _shell(self, matrix, primary, r):
        # Bound software rendering cost even on a large high-DPI monitor.
        unit = max(112, min(190, round(r)))
        key = (unit, primary.rgb(), round(self._mouth, 2), matrix.tobytes())
        if self._frame_key == key:
            return self._frame
        if self._light_key != primary.rgb():
            self._studio = _studio(primary)
            self._light_key = primary.rgb()

        v = self._v
        np.copyto(v, self._v0)
        v[:, 1] -= self._jaw * self._mouth * .068
        v[:, 2] -= self._jaw * self._mouth * .022
        verts = v @ matrix.T
        a, b, c = verts[self._f].transpose(1, 0, 2)
        fn = np.cross(b-a, c-a)
        # Sum area-weighted adjacent face normals to remove polygon seams.
        normals = np.zeros_like(verts)
        for col in self._f.T:
            np.add.at(normals, col, fn)
        normals /= np.maximum(1e-7, np.linalg.norm(normals, axis=1, keepdims=True))
        visible = np.flatnonzero(fn[:, 2] > 0)
        depth = a[:, 2] + b[:, 2] + c[:, 2]
        faces = self._f[visible[np.argsort(depth[visible])]]
        w, h = int(unit*1.78), int(unit*2.26)
        points = np.column_stack(self._project(verts, w/2, h/2, unit))
        attr = np.column_stack((128+128*normals[:, 0], 128-128*normals[:, 1], self._uv))
        (nx, ny, u, v), mask = _rasterize(points, faces, attr, (w, h))
        light = cv2.remap(self._studio, nx, ny, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        cloth = cv2.remap(self._fabric, u, v, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        rgb = cv2.multiply(light, cloth, scale=1/180.)
        rgb = cv2.bitwise_and(rgb, rgb, mask=mask)
        rgba = cv2.merge((*cv2.split(rgb), mask))
        rgba = cv2.sepFilter2D(rgba, -1, _AA_KERNEL, _AA_KERNEL)
        fmt = QImage.Format.Format_RGBA8888_Premultiplied
        self._frame = QImage(rgba.data, w, h, rgba.strides[0], fmt).copy()
        self._frame_key = key
        return self._frame

    def _lens(self, p, side, matrix, primary):
        # Paired cubic curves on the shell. Shutters slide inside the fixed
        # frame, closing toward the same sweep from both sides.
        t = np.linspace(0., 1., 35)[:, None]
        basis = np.hstack(((1-t)**3, 3*t*(1-t)**2, 3*t*t*(1-t), t**3))
        top = basis @ [[.091, .015], [.29, .133], [.75, .355], [1.092, .423]]
        bottom = basis @ [[.091, .015], [.285, -.359], [.978, -.381], [1.092, .423]]
        center = np.array([.542, .086])
        arch = np.sin(np.pi*t)
        opening = 1 - max(self._blink, 1-self._lids)
        opening *= np.clip(.91 + .56*self._r_eye - .31*self._r_furrow
                           + .16*side*self._r_asym + .13*self._amp_slow, .4, 1)
        upper = top.copy()
        lower = bottom.copy()
        upper[:, 1:] += arch*(.042*self._r_brow + .028*side*self._r_asym)
        lower[:, 1:] += arch*.054*self._r_smile
        midpoint = (upper + lower)/2
        slit = (upper - lower)*.5*opening

        def outline(high, low, scale):
            uv = center + (np.vstack((high, low[-2:0:-1])) - center)*scale
            surface = _sculpt(uv[:, 0]*side, uv[:, 1])
            surface[:, 2] += .023
            coords = np.column_stack(self._project(surface @ matrix.T, 0, 0, 1.))
            return _path(coords, True)

        frame = outline(top, bottom, 1.)
        inset = outline(top, bottom, .86)
        pane = outline(midpoint+slit, midpoint-slit, .81)
        rect = frame.boundingRect()
        x, y, right, bottom_y = rect.getCoords()
        ink, graphite = QColor(5, 6, 11), QColor(42, 46, 55)
        metal = QColor(133, 147, 161)
        p.fillPath(outline(top, bottom, 1.064), _c(ink, 135))
        p.fillPath(outline(top, bottom, 1.032), ink)
        p.fillPath(frame, _gradient(x, y, right, bottom_y, metal, graphite, ink, graphite, ink))
        p.fillPath(outline(top, bottom, .967), _gradient(x, y, x, bottom_y, ink, graphite, ink))
        p.fillPath(inset, _gradient(x, y, right, bottom_y, ink, graphite, ink, graphite))
        if opening < .015:
            return
        glass = QRadialGradient(rect.center().x() - .05 - .17*self._yaw,
                                rect.center().y() - .086, .45)
        glass.setColorAt(0, QColor(255, 255, 255))
        glass.setColorAt(.50, QColor(231, 240, 245))
        glass.setColorAt(.87, QColor(136, 159, 180))
        glass.setColorAt(1, graphite)
        p.fillPath(outline(midpoint+slit, midpoint-slit, .837), ink)
        p.fillPath(pane, glass)
        p.save()
        p.setClipPath(pane, Qt.ClipOperation.IntersectClip)
        # Fine louvres behind the glass and an overhead softbox reflection.
        p.setPen(QPen(_c(ink, 31), .003))
        p.drawLines([QLineF(x, y+i*.016, right, y+i*.016-.054*side) for i in range(48)])
        p.fillPath(pane, _c(primary, 22*self._glow))
        p.setPen(QPen(QColor(255, 255, 255, 92), .027))
        p.drawLine(QPointF(x, y+.35), QPointF(right, y+.06))
        p.restore()

    def paint(self, p: QPainter, cx, cy, r, primary, accent, bg=None):
        if r <= 0:
            return
        matrix = self._rot_matrix()
        image = self._shell(matrix, primary, r)
        p.save()
        try:
            p.translate(cx, cy)
            p.scale(r, r)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            glow = QRadialGradient(0., 0., 1.42)
            glow.setColorAt(0., _c(accent, 98 + self._glow*97))
            glow.setColorAt(.58, _c(accent, 34 + self._glow*45))
            glow.setColorAt(1., _c(accent, 0))
            p.fillRect(QRectF(-1.42, -1.42, 2.84, 2.84), glow)
            self._neck(p, primary)
            p.drawImage(QRectF(-.89, -1.13, 1.78, 2.26), image)
            for side in (-1, 1):
                self._lens(p, side, matrix, primary)
        finally:
            p.restore()

    def _neck(self, p, primary):
        neck = QPainterPath(QPointF(-.375, .6))
        neck.cubicTo(-.39, 1.01, -.39, 1.03, -.81, 1.18)
        neck.quadTo(0, 1.44, .81, 1.18)
        neck.cubicTo(.39, 1.03, .39, 1.01, .375, .6)
        neck.closeSubpath()
        dark, red = QColor(13, 7, 15), QColor(135, 17, 29)
        p.fillPath(neck, _gradient(-.54, 1., .5, 1., dark, red, dark, red, dark))
        p.save()
        p.setClipPath(neck, Qt.ClipOperation.IntersectClip)
        p.setPen(QPen(dark, .014))
        for side in [-1, 1]:
            for i in (.12, .27, .40):
                line = QPainterPath(QPointF(side*i*.83, .76))
                line.quadTo(side*i, 1.16, side*i*1.71, 1.38)
                p.drawPath(line)
        for y in (.83, 1.03):
            line = QPainterPath(QPointF(-.74, y))
            line.quadTo(0, y+.33, .74, y)
            p.drawPath(line)
        p.fillPath(neck, _gradient(0, .90, 0, 1.3, dark, _c(dark, 72), _c(dark, 15)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_c(primary, 85), .009))
        p.drawPath(neck)
        p.restore()
