"""A porcelain desktop companion. The shell, bezel and display share a 3D pose."""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPen, QRadialGradient

from core.android_avatar import AndroidAvatar, _surface, _gradient, _path, _disk
from core.avatar import _c, _blend


def _power(x, exponent):
    return np.sign(x)*np.abs(x)**exponent


@lru_cache(maxsize=1)
def _porcelain():
    """Studio softbox, reflected floor, warm edge and a cool rim on the right."""
    y, x = np.mgrid[1:-1:257j, -1:1:257j].astype(np.float32)
    z = np.sqrt(np.maximum(0, 1-x*x-y*y))
    diffuse = np.clip(.67*z + .67*y - .44*x, 0, 1)
    top = np.exp(-((x+.35)/.41)**4 - ((y-.57)/.15)**2)
    rim = np.exp(-((x-.90)/.09)**2 - ((y-.12)/.70)**4)
    bounce = np.exp(-((x+.5)/.49)**2 - ((y+.66)/.17)**2)
    light = .19 + .72*diffuse + .30*top + .45*rim + .30*(1-z)**3
    rgb = light[..., None]*np.array([252, 244, 226], np.float32)
    rgb += bounce[..., None]*np.array([126, 103, 79], np.float32)
    rgb += (1-diffuse)[..., None]*np.array([3, 10, 22], np.float32)
    return np.clip(rgb, 0, 255).astype(np.uint8)


@lru_cache(maxsize=1)
def _shell():
    lat, lon = np.mgrid[-np.pi/2:np.pi/2:25j, -np.pi:np.pi:41j]
    x = np.cos(lat)*np.sin(lon)
    y = np.sin(lat)
    z = np.cos(lat)*np.cos(lon)
    # The superellipsoid gradient provides smooth analytical normals.
    dims = np.array([.89, .84, .75], np.float32)
    sphere = np.column_stack((x.ravel(), y.ravel(), z.ravel())).astype(np.float32)
    verts = _power(sphere, .76)*dims
    normals = _power(sphere, 1.24)/dims
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    a = np.arange(len(verts)).reshape(lat.shape)[:-1, :-1].ravel()
    b = a + lat.shape[1]
    faces = np.vstack((np.column_stack((a, a+1, b)),
                       np.column_stack((b, a+1, b+1)))).astype(np.int32)
    return verts, normals, faces


@lru_cache(maxsize=16)
def _bezel(scale):
    angle = np.linspace(0, math.tau, 108, endpoint=False)
    x = .792*scale*_power(np.cos(angle), .71)
    y = .515*scale*_power(np.sin(angle), .71) - .02
    return _screen(x, y)


def _screen(x, y):
    # Offset the glass just above the shell, bending it around both temples.
    z = .75*np.maximum(.01, 1-abs(x/.89)**(2/.76)-abs(y/.84)**(2/.76))**.38
    return np.column_stack((x, y, z+.028)).astype(np.float32)


class StudioAvatar(AndroidAvatar):
    """Share the existing gaze, expression, blink and speech tracks."""
    WIDTH_FACTOR = .30

    def __init__(self):
        super().__init__()
        self.SPAN = 2.12
        self._case_key = None
        self._case = None

    def _case_image(self, matrix, r):
        unit = max(128, min(224, round(1.32*r)))
        key = (matrix.tobytes(), unit)
        if self._case_key != key:
            vertices, normals, faces = _shell()
            v, n = vertices @ matrix.T, normals @ matrix.T
            order = np.argsort(v[faces, 2].sum(axis=1))
            size = 2*unit
            points = (v[:, :2]*np.array([1, -1], np.float32) + 1)*unit
            data = _surface(points, faces[order], n, np.ones(len(v), np.float32),
                            _porcelain(), (size, size))
            fmt = QImage.Format.Format_RGBA8888_Premultiplied
            self._case = QImage(data.data, size, size, data.strides[0], fmt).copy()
            self._case_key = key
        return self._case

    def paint(self, p, cx, cy, r, primary, accent, bg):
        if r <= 0:
            return
        p.save()
        try:
            p.translate(cx, cy+.07*r)
            p.scale(r, r)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            self._portrait(p, r, primary, accent, bg)
        finally:
            p.restore()

    def _portrait(self, p, r, gold, accent, bg):
        yaw, pitch = self._yaw, self._pitch
        sy, cy = math.sin(yaw), math.cos(yaw)
        sp, cp = math.sin(pitch), math.cos(pitch)
        matrix = np.array([[cy, 0, sy], [sp*sy, cp, -sp*cy],
                           [-cp*sy, sp, cp*cy]], np.float32)
        ink = QColor(9, 12, 17)
        white = QColor(254, 250, 232)
        shadow = _blend(ink, gold, 89)
        shine = _blend(gold, white, 195)
        metal = _gradient(-.85, -.5, .65, .72, shadow, shine, gold, shadow, shine, gold)
        light = QRadialGradient(0, -.09, 1.42)
        light.setColorAt(0., _c(gold, 48))
        light.setColorAt(.63, _c(gold, 19 + self._glow*24))
        light.setColorAt(1., _c(gold, 0))
        p.fillRect(QRectF(-1.42, -1.51, 2.84, 2.84), light)
        # A floating head above a turned brass pedestal.
        for y, width, height, brush in (
                (1.0, .56, .072, _c(ink, 143)),
                (.964, .46, .066, ink),
                (.946, .46, .063, metal),
                (.937, .452, .054, _gradient(-.5, .9, .5, .95, ink, shadow, ink)),
                (.93, .37, .031, _c(gold, 128))):
            _disk(p, 0., y, width, height, brush)
        p.translate(0., -.053 + .018*self._motion*math.sin(self._t*1.42))
        p.rotate(-math.degrees(self._r_roll)*self._motion)
        # Foreshorten the machined ear caps as the head turns.
        def ear(side):
            ex, ey = side*.881*cy, -side*.88*sp*sy
            width = .112 + max(0, -side*sy)*.26
            for ratio, brush in ((1.08, ink), (1., metal), (.89, ink), (.70, metal),
                                 (.56, shadow), (.43, ink)):
                _disk(p, ex, ey, width*ratio, .324*ratio, brush)
            _disk(p, ex+side*width*.2, ey, .014, .078, shine)
        near = -1 if yaw > 0 else 1
        ear(-near)
        ear(near)
        p.drawImage(QRectF(-1, -1, 2, 2), self._case_image(matrix, r))

        def project(vertices):
            return (vertices @ matrix.T)[:, :2]*[1, -1]

        # Reflective bezel with a recessed gasket and a convex glass display.
        glass = QRadialGradient(-.32+sy*.5, -.47, 1.07)
        glass.setColorAt(0., QColor(66, 75, 84))
        glass.setColorAt(.48, QColor(18, 23, 30))
        glass.setColorAt(.83, QColor(6, 9, 14))
        glass.setColorAt(1., QColor(28, 32, 37))
        for scale, brush in ((1.05, _c(ink, 146)), (1.037, metal),
                             (1.009, ink), (.962, glass)):
            display = _path(project(_bezel(scale)), True)
            p.fillPath(display, brush)
        p.setPen(QPen(_c(white, 51), .005))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(display)
        p.save()
        p.setClipPath(display)
        band = _gradient(0, -.5, -.28, .08, _c(white, 65), _c(white, 0))
        p.fillPath(_path([(-1, -.61), (1, -.61), (1, -.41), (-1, .085)], True), band)
        for side in (-1, 1):
            gx = (.047*self._gaze[0]*self._motion)+.317*side
            gy = .012 + .048*self._gaze[1]*self._motion + side*self._r_asym*.05
            eye_x, eye_y = project(_screen(np.array([gx]), np.array([gy])))[0]
            h = max(.019, (.145 + .09*self._r_eye - .044*self._r_furrow)
                    * (1-self._blink)*max(.20, self._lids))
            w = .051 + .035*max(0., 1-h/.144)
            p.save()
            p.translate(float(eye_x), float(eye_y))
            p.rotate(side*(self._r_furrow*14 - self._r_smile*5))
            glow = QRadialGradient(0., 0., .27)
            glow.setColorAt(0, _c(gold, 114+self._glow*87))
            glow.setColorAt(1, _c(gold, 0))
            _disk(p, 0, 0, .27, .27, glow)
            p.setBrush(_gradient(0, -h, 0, h, white, shine, gold))
            p.drawRoundedRect(QRectF(-w, -h, 2*w, 2*h), w, w)
            p.restore()
        # Speech opens a small arch in the visor, with a soft reflection.
        x = np.linspace(-.126, .126, 21)
        curve = 1-(x/.126)**2
        opening = (.029+.05*self._r_smile)*curve
        top = -.184-opening+.041*self._mouth*curve
        bottom = -.184-opening-.076*self._mouth*curve
        smile = _path(project(_screen(np.r_[x, x[::-1]], np.r_[top, bottom[::-1]])), True)
        p.setPen(QPen(shine, .019, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(gold)
        p.drawPath(smile)
        p.restore()
        # Small flush microphone perforations set in the ceramic chin.
        for k in range(-3, 4):
            x, y = project(_screen(np.array([k*.041]), np.array([-.68])))[0]
            _disk(p, x, y, .009, .009, shadow)
