"""A full-body fleece companion. CPU mesh rendering, no external assets."""
from __future__ import annotations

import math
from functools import lru_cache

import cv2
import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QRadialGradient

from core.android_avatar import _disk, _rasterize
from core.avatar import HoloAvatar


# Cross-sections from crown to base. Each ring specifies height, radius,
# centre offset, front depth and depth offset. The feet stay planted.
_BODY = [
    (0, 1, 0, 1, 0), (3, 42, 0, 40, 0), (11, 72, 0, 70, 0),
    (26, 99, 0, 93, 0), (49, 119, 0, 111, 0), (76, 132, 0, 122, 0),
    (109, 140, 0, 132, 0), (151, 144, 0, 136, 0), (198, 147, 0, 136, 0),
    (233, 152, 0, 138, 0), (273, 157, 0, 143, 0), (330, 162, 0, 149, 2),
    (383, 161, 0, 152, 4), (420, 155, 0, 146, 4), (447, 146, 0, 136, 4),
    (470, 130, 0, 122, 3), (487, 111, 0, 100, 1), (497, 86, 0, 79, 0),
    (502, 60, 0, 56, 0), (505, 1, 0, 1, 0)]
_ARM = [
    (205, 1, 97, 1, -17), (231, 26, 124, 26, -15),
    (258, 33, 144, 38, -10), (290, 39, 162, 46, -6),
    (324, 40, 178, 46, -3), (362, 39, 190, 44, 0),
    (397, 37, 198, 42, 4), (427, 34, 202, 39, 9),
    (448, 29, 203, 34, 14), (462, 20, 204, 23, 17), (468, 1, 204, 1, 17)]
_LEG = [
    (392, 2, 76, 2, -4), (431, 61, 74, 69, -2), (455, 66, 74, 77, 0),
    (485, 62, 73, 74, 2), (516, 54, 73, 69, 6),
    (544, 51, 73, 68, 9), (554, 47, 73, 63, 9),
    (559, 36, 73, 53, 9), (561, 1, 73, 1, 9)]

# Longitude is measured in radians. The body and limb regions of the atlas
# are disjoint, so the fur follows the mesh without swimming as it moves.
_TEX_SCALE = 1.25
_ATLAS_CX = (316, 768, 1038)


def _face_distance(u, y):
    """Rounded opening with a wider brow and a gently flattened lower seam."""
    v = (y-132)/np.where(y < 132, 83, 72)
    width = 120 + 8*v
    power = np.where(y < 132, 2.16, 3.1)
    return (np.abs(u/width)**power + np.abs(v)**power)**(1/power)


def _noise(rng, size, grain):
    h, w = size
    field = rng.standard_normal((max(2, h//grain), max(2, w//grain)), dtype=np.float32)
    return cv2.resize(field, (w, h), interpolation=cv2.INTER_CUBIC)


@lru_cache(maxsize=1)
def _fleece():
    """Bake a combed pile with variations at the fibre, tuft and cloth scales."""
    rng = np.random.default_rng(146)
    h, w = int(576*_TEX_SCALE), int(1184*_TEX_SCALE)
    y, x = np.indices((h, w), dtype=np.float32)
    u = x/_TEX_SCALE - _ATLAS_CX[0]
    v = y/_TEX_SCALE - 5
    d = _face_distance(u, v).astype(np.float32)
    # Fibres curve around the hood and fall vertically across the belly.
    hood = np.exp(-((d-1)/.58)**2)
    angle = _noise(rng, (h,w), 35)*.16 + _noise(rng, (h,w), 10)*.13
    angle += hood * np.arctan2(u, v-127)
    dx, dy = np.sin(angle), np.cos(angle)
    seed = _noise(rng, (h,w), 1)
    streak = np.zeros_like(seed)
    for length in range(9):
        streak += cv2.remap(seed, x-length*dx, y-length*dy, cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_REFLECT)
    nap = 1 + .018*streak + .011*_noise(rng, (h,w), 5) + .008*_noise(rng, (h,w), 18)
    # The stitched rim casts a soft shadow into the smooth peach face.
    rim = d + .0014*seed + .0026*streak
    mask = np.clip((1.01-rim)*55, 0, 1).astype(np.float32)
    nap *= 1-.28*np.exp(-((rim-1)/.044)**2)
    skin = 1-.11*d**4-.075*np.exp(-((rim-.982)/.034)**2)+.006*seed
    pink = np.exp(-((abs(u)-65)/27)**2-((v-155)/24)**2)
    rgb = []
    for wool, face, blush in ((255, 255, 3), (237, 227, 42), (211, 195, 31)):
        channel = (1-mask)*nap*wool + mask*(skin*face-blush*pink)
        rgb.append(np.clip(channel*.79, 0, 255).astype(np.uint8))
    return cv2.merge(rgb)


def _rings(profile, side, region, samples):
    """Build a curved 3D surface from the profile with a centred UV seam."""
    rings = np.asarray(profile, np.float32)
    # Extra latitude samples keep the normals continuous across the face.
    rings = cv2.resize(rings, (5, 2*len(rings)-1), interpolation=cv2.INTER_CUBIC)
    rings[0], rings[-1] = profile[0], profile[-1]
    y, radius, offset, depth, z0 = rings.T[:, :, None]
    theta = np.linspace(-2.04, 2.04, samples, dtype=np.float32)[None, :]
    x = side*offset + radius*np.sin(theta)
    z = z0 + depth*np.cos(theta)
    y = np.broadcast_to(y, x.shape)
    u = np.broadcast_to(theta*(145, 51, 63)[region], x.shape)
    occ = np.ones_like(x)
    if region == 0:
        d = _face_distance(u, y)
        z -= 7*np.exp(-((d-1)/.085)**2)
        occ -= .36*np.exp(-((abs(x)-154)/23)**2-((y-360)/97)**2)
        occ -= .07*np.exp(-((y-492)/24)**2)
    elif region == 1:
        occ -= .38*np.exp(-((side*x-151)/27)**2-((y-363)/110)**2)
    else:
        occ -= .285*np.exp(-((y-490)/33)**2)
        occ -= .10*np.exp(-((abs(x)-18)/13)**2)
    xyz = np.stack((x, y, z), axis=-1)
    uv = np.stack((u+_ATLAS_CX[region], y+5), axis=-1)*_TEX_SCALE
    a = np.arange(x.size).reshape(x.shape)[:-1, :-1].ravel()
    b = a + samples
    triangles = np.vstack((np.column_stack((a, b, a+1)), np.column_stack((b, b+1, a+1))))
    return xyz, uv, occ, triangles.astype(np.int32)


@lru_cache(maxsize=1)
def _model():
    pieces = []
    faces = []
    count = 0
    for region, profile in enumerate((_BODY, _ARM, _LEG)):
        for side in ((0,) if region == 0 else (-1, 1)):
            xyz, uv, occ, tris = _rings(profile, side, region, (36, 16, 14)[region])
            pieces.append((xyz, uv, occ, region, side))
            faces.append(tris+count)
            count += xyz.shape[0]*xyz.shape[1]
    return pieces, np.vstack(faces)


def _ground_shadow(p, cx, cy, width, height, opacity):
    shade = QRadialGradient(0., 0., 1.)
    shade.setColorAt(0., QColor(98, 61, 35, opacity))
    shade.setColorAt(1., QColor(98, 61, 35, 0))
    p.save()
    p.translate(cx, cy)
    p.scale(width, height)
    _disk(p, 0, 0, 1, 1, shade)
    p.restore()


class PlushAvatar(HoloAvatar):
    """A soft companion driven by the same expression and audio tracks as the HUD."""
    full_body = True
    WIDTH_FACTOR = .465
    SPAN = 2.32

    def __init__(self):
        super().__init__()
        self._parts, self._faces = _model()
        self._material = _fleece()
        self._key = None
        self._motion, self._pointer = 1., (0., 0.)
        self._breath = 0.
        self._swing = 0.

    def set_view(self, motion, pointer):
        self._motion, self._pointer = float(motion), pointer

    def step(self, dt, amp, **kwargs):
        super().step(dt, amp, **kwargs)
        mx, my = self._pointer
        self._yaw = self._motion*(.21*self._yaw+.19*mx+.068*self._gaze[0])
        self._pitch = self._motion*(.35*self._pitch+.115*my-.031*self._gaze[1])
        self._breath = self._motion*(2.4*math.sin(self._sway*1.84)+3.1*self._emph)
        self._swing = self._motion*(2.7*math.sin(self._sway*2.1)+8.2*self._emph
                                    + 6.5*max(0, self._r_smile))

    def _pose(self, xyz, region=0, side=0):
        """Blend the head turn into the torso. Hands pivot from the shoulders."""
        x, y, z = np.moveaxis(xyz, -1, 0)
        if region == 2:
            return xyz
        weight = np.clip((423-y)/218, 0, 1)
        weight = weight*weight*(3-2*weight)
        if region == 1:
            lever = np.maximum(0., (y-238)/230)
            x = x + side*lever*self._swing
            z = z + lever*(self._swing*1.5 - side*20*self._yaw)
            y = y - .29*lever*self._swing
        yaw = self._yaw*weight
        pitch = self._pitch*weight
        roll = self._r_roll*self._motion*weight*.68
        x, z = x*np.cos(yaw)+z*np.sin(yaw), z*np.cos(yaw)-x*np.sin(yaw)
        y = y-151
        y, z = y*np.cos(pitch)+z*np.sin(pitch), z*np.cos(pitch)-y*np.sin(pitch)
        x, y = x*np.cos(roll)-y*np.sin(roll), y*np.cos(roll)+x*np.sin(roll)
        y = 151+y-self._breath*weight
        return np.stack((x, y, z), axis=-1)

    def _features(self, u, height):
        # Locate features by the very same longitude as the face opening.
        p = np.asarray(_BODY)
        a = u/145
        x = np.interp(height, p[:, 0], p[:, 1])*math.sin(a)
        z = np.interp(height, p[:, 0], p[:, 3])*math.cos(a)
        return self._pose(np.array([x, height, z]))[:2]

    def _render(self, size):
        key = (size, self._yaw, self._pitch, self._r_roll*self._motion,
               self._breath, self._swing)
        if key == self._key:
            return self._image
        xyzs, attrs = [], []
        for base, uv, occ, region, side in self._parts:
            pose = self._pose(base, region, side)
            du = np.gradient(pose, axis=1)
            dv = np.gradient(pose, axis=0)
            n = np.cross(du, dv)
            n /= np.maximum(.0001, np.linalg.norm(n, axis=2, keepdims=True))
            nx, ny, nz = np.moveaxis(n, -1, 0)
            # Softbox above the right shoulder, reflected warm floor and rim.
            key_light = np.clip(.44*nx-.49*ny+.73*nz, 0, 1)
            light = (.704+.292*key_light + .072*(1-nz)**3 + .060*np.maximum(ny, 0))*occ
            xyzs.append(pose.reshape(-1, 3))
            attrs.append(np.column_stack((uv.reshape(-1, 2), light.ravel())))
        v = np.vstack(xyzs)
        depth = v[self._faces, 2].sum(axis=1)
        faces = self._faces[np.argsort(depth)]
        points = (v[:, :2] + np.array([270, 20], np.float32))*(size/600)
        w = int(size*.90)
        (u, v, brightness), mask = _rasterize(points, faces, np.vstack(attrs), (w, size))
        cloth = cv2.remap(self._material, u, v, cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REPLICATE)
        brightness = np.where(mask, brightness.clip(.34, 1.1)/.79, 0.)
        rgb = cv2.multiply(cloth, cv2.merge([brightness]*3), dtype=cv2.CV_8U)
        # The nap extends a fraction past the silhouette, diffusing the edge.
        rgba = cv2.merge((*cv2.split(rgb), mask))
        mist = cv2.GaussianBlur(rgba, (7,7), 1.65)
        rgba = cv2.addWeighted(rgba, .55, mist, .45, 0)
        fmt = QImage.Format.Format_RGBA8888_Premultiplied
        self._image = QImage(rgba.data, w, size, rgba.strides[0], fmt).copy()
        self._key = key
        return self._image

    def _expression(self, p):
        ink = QColor(39, 27, 24)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for side in (-1, 1):
            x, y = self._features(57.5*side + self._gaze[0]*3*self._motion,
                                  128 - self._gaze[1]*2*self._motion - side*self._r_asym*4)
            open_amount = max(.04, self._lids*(1-self._blink))
            if open_amount <= .35:
                path = QPainterPath(QPointF(x-10, y))
                path.quadTo(x, y+7., x+10., y)
                p.setPen(QPen(ink, 3.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)
                continue
            rx, ry = 11.2, 12*open_amount*(1+.40*self._r_eye)
            _ground_shadow(p, x, y+4, 16, ry+4, 98)
            bead = QRadialGradient(x-3, y-5, 18)
            bead.setColorAt(0, QColor(69, 58, 53))
            bead.setColorAt(.72, QColor(23, 18, 17))
            bead.setColorAt(1, QColor(55, 37, 30))
            _disk(p, x, y, rx, ry, bead)
            _disk(p, x+3.6, y-ry*.49, 2.6, 2.9*open_amount, QColor(255, 255, 251, 242))
            _disk(p, x-3.8, y+ry*.55, 1., 1., QColor(255, 247, 221, 105))
        x, y = self._features(0, 149)
        smile = 11 + self._r_smile*6 - self._r_furrow*6
        w = 15.2+2.4*self._r_smile
        p.save()
        p.translate(float(x), float(y))
        p.rotate(math.degrees(self._r_roll*self._motion*.68))
        mouth = QPainterPath(QPointF(-w, 0))
        mouth.quadTo(0, smile-13*self._mouth, w, 0)
        mouth.quadTo(0, smile+21*self._mouth, -w, 0)
        p.setBrush(ink)
        p.setPen(QPen(ink, 3.6, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(mouth)
        if self._mouth > .42:
            p.setClipPath(mouth)
            _disk(p, 0, smile*.5+11*self._mouth, 11., 6*self._mouth, QColor(215, 120, 111))
        p.restore()

    def paint(self, p, cx, cy, r, primary, accent, bg):
        if r < 1:
            return
        size = 10*round(min(480, max(220, 2.33*r))/10)
        image = self._render(size)
        p.save()
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.translate(cx, cy-r*.95)
            p.scale(r/256, r/256)
            _ground_shadow(p, 0., 557., 217., 27., 67)
            for side in (-1, 1):
                _ground_shadow(p, 73*side, 558., 82., 12., 122)
            p.drawImage(QRectF(-270, -20, 540, 600), image)
            self._expression(p)
        finally:
            p.restore()
