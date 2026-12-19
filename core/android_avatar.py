"""A software-rendered android with a rigged face and reflective ceramic shell."""
from __future__ import annotations

import math

import cv2
import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QColor, QImage, QLinearGradient, QPainter, QPainterPath,
                         QPen, QRadialGradient)

from core.avatar import HoloAvatar, _blend, _c
from core.avatar_mesh import get_head_mesh

_AA_KERNEL = np.array([.18, .64, .18], np.float32)


def _studio(primary: QColor) -> np.ndarray:
    """Material capture map. Coordinates are the view-space normal's x and y."""
    y, x = np.mgrid[1:-1:257j, -1:1:257j].astype(np.float32)
    z = np.sqrt(np.maximum(0, 1 - x*x - y*y))
    key = np.maximum(0, -0.52*x + 0.66*y + 0.54*z)
    fill = np.maximum(0, 0.85*x + 0.38*y + 0.36*z)
    # Reflections of the overhead softbox and two narrow strip lights.
    box = np.exp(-((x + .32)/.32)**4 - ((y - .41)/.18)**4)
    strip = np.exp(-((x - .68)/.085)**2 - ((y - .12)/.58)**4)
    rim = (1 - z)**2 + .6*np.exp(-((x + .84)/.07)**2 - (y/.44)**4)
    light = .08 + .67*key + .19*fill + .33*box + .40*strip
    white = np.array([.87, .94, 1], np.float32)
    tint = np.array(primary.getRgbF()[:3], np.float32)
    rgb = light[..., None]*white + rim[..., None]*(.20*white + .73*tint)
    rgb += (.12*fill + .08*np.maximum(0, -y))[..., None]*tint
    return np.clip(rgb * 255, 0, 255).astype(np.uint8)


def _rasterize(points, faces, attr, size):
    """Rasterize triangle IDs and interpolate vertex attributes across pixels.

    The ID buffer lets OpenCV fill triangles in native code. Each attribute is
    a plane over a triangle, so the inner loops below are vector operations.
    """
    w, h = size
    corners = points[faces]
    a, b, c = corners.transpose(1, 0, 2)
    ux, uy = (b - a).T
    vx, vy = (c - a).T
    det = ux*vy - uy*vx
    visible = np.flatnonzero(det < -.1)
    ids = np.zeros((h, w), np.uint16)
    fixed = np.rint(corners * 16).astype(np.int32)
    # Faces arrive far to near. Zero is reserved for transparent pixels.
    for i in visible:
        cv2.fillConvexPoly(ids, fixed[i], int(i)+1, shift=4)

    # Use OpenCV's native indexed gather for all planes at once.
    lookup = np.zeros((h, w, 2), np.int16)
    lookup[:, :, 0] = ids

    def gather(rows):
        table = np.zeros((1, len(rows)+1, attr.shape[1]), np.float32)
        table[0, 1:] = rows
        return cv2.remap(table, lookup, None, cv2.INTER_NEAREST)

    start, b1, c1 = attr[faces].transpose(1, 0, 2)
    du, dv = b1-start, c1-start
    inv = 1 / np.minimum(-.1, det[:, None])
    dx = (du*vy[:, None] - dv*uy[:, None])*inv
    dy = (dv*ux[:, None] - du*vx[:, None])*inv
    values = gather(start - a[:, :1]*dx - a[:, 1:]*dy)
    values += gather(dx)*np.arange(w, dtype=np.float32)[None, :, None]
    values += gather(dy)*np.arange(h, dtype=np.float32)[:, None, None]
    return cv2.split(values), cv2.compare(ids, 0, cv2.CMP_NE)


def _surface(points, faces, normals, shade, material, size):
    attr = np.column_stack((128+128*normals[:, 0], 128-128*normals[:, 1], shade))
    (nx, ny, shade_map), mask = _rasterize(points, faces, attr, size)
    rgb = cv2.remap(material, nx, ny, cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_REPLICATE)
    shaded = cv2.multiply(rgb, cv2.merge([shade_map.clip(0, 1)]*3), dtype=cv2.CV_8U)
    rgba = cv2.merge((*cv2.split(shaded), mask))
    return cv2.sepFilter2D(rgba, -1, _AA_KERNEL, _AA_KERNEL)


def _path(points, close=False):
    path = QPainterPath(QPointF(*points[0]))
    for x, y in points[1:]:
        path.lineTo(float(x), float(y))
    if close:
        path.closeSubpath()
    return path


def _disk(p, x, y, rx, ry, brush):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(brush)
    p.drawEllipse(QPointF(float(x), float(y)), float(rx), float(ry))


def _gradient(x1, y1, x2, y2, *colors):
    gradient = QLinearGradient(float(x1), float(y1), float(x2), float(y2))
    for i, color in enumerate(colors):
        gradient.setColorAt(i / (len(colors) - 1), color)
    return gradient


class AndroidAvatar(HoloAvatar):
    """Uses the same voice, gaze, expression and reaction tracks as the hologram."""

    def __init__(self):
        super().__init__()
        self.SPAN = 2.34
        self._material_key = None
        self._collar_key = None
        self._motion = 1.
        self._pointer = (0., 0.)
        self._head_faces = self._f[self._fgroup == 1].copy()
        # Taper the back of the mandible up toward the ear. The hologram's
        # cranium has a flat underside that would read as a second chin here.
        mesh = get_head_mesh()
        self._v0 = self._v0.copy()
        side = self._v0[mesh["n_face"]:mesh["n_head"]]
        side[:, 1] += np.maximum(0, -.42 - side[:, 1])*.41
        x, y, z = self._v0.T
        socket = np.exp(-((abs(x)-.28)/.175)**2 - ((y-.09)/.10)**2)
        lips = np.exp(-(x/.21)**4 - ((y+.535)/.083)**2)
        self._shade = (1 - .52*socket - .40*lips).clip(.24, 1)
        self._shade *= .28 + .72*np.clip((z+.08)/.29, 0, 1)
        # The lip rim has several intermediate rings. Make them travel with
        # the lower lip instead of folding back over the corners mid-vowel.
        lower = ((y < -.54) & (z > .30) & (abs(x) < .22))
        self._jaw = self._jaw.copy()
        self._jaw[lower] = np.maximum(self._jaw[lower], .92)
        self._jaw[self._lm["lips_in"][[0, 10]]] = .48
        self._jaw[self._lm["lips_out"][[0, 10]]] = .45
        # Mirror each seam onto its opposite landmark once, before posing.
        front = self._v0[:mesh["n_face"]]
        self._mirror = {i: int(np.argmin(np.linalg.norm(front - front[i]*[-1, 1, 1], axis=1)))
                        for i in (10, 338, 297, 332, 298, 301, 383, 372, 345, 346,
                                  280, 411, 416, 431, 369, 378, 364, 433, 376,
                                  352, 449, 347, 427, 432, 422, 424)}
        # Average adjacent normals to soften the low-poly landmark mesh.
        self._edges = np.concatenate([self._head_faces[:, [i, (i+1)%3]]
                                      for i in range(3)])
        self._edges = np.unique(np.vstack((self._edges, self._edges[:, ::-1])), axis=0)
        self._counts = np.maximum(1, np.bincount(self._edges[:, 0], minlength=len(x)))
        self._n0 = self._smooth(self._n0)
        self._cached_frame = None

    def _smooth(self, normals):
        dest, src = self._edges.T
        avg = np.stack([np.bincount(dest, col[src], minlength=len(col))
                        for col in normals.T], axis=1)
        n = normals + 1.45*avg/self._counts[:, None]
        # Avoid lighting the underside of the nose like a silhouette.
        face = n[:get_head_mesh()["n_face"]]
        face[:, 2] = np.maximum(.32, face[:, 2])
        return (n / np.maximum(1e-6, np.linalg.norm(n, axis=1)[:, None])).astype(np.float32)

    def set_view(self, motion, pointer):
        self._motion = motion
        self._pointer = pointer

    def step(self, dt, amp, **kwargs):
        super().step(dt, amp, **kwargs)
        px, py = self._pointer
        self._yaw = self._motion * (.52*self._yaw + .23*px + .065*self._gaze[0])
        self._pitch = self._motion * (.62*self._pitch + .12*py - .035*self._gaze[1])
        if self._motion == 0:
            self._r_roll = 0.

    def paint(self, p, cx, cy, r, primary, accent, bg):
        p.save()
        try:
            p.translate(cx, cy)
            p.scale(r, r)
            self._draw(p, r, primary, accent, bg)
        finally:
            p.restore()

    def _draw(self, p, r, primary, accent, bg):
        white = _blend(primary, QColor.fromRgbF(1., 1., 1.), 228)
        dark = _blend(bg, primary, 22)
        steel = _blend(dark, white, 128)
        glow = QRadialGradient(0., 0., 1.34)
        glow.setColorAt(.0, _c(primary, 100 + 70*self._glow))
        glow.setColorAt(.57, _c(primary, 38 + 28*self._glow))
        glow.setColorAt(1., _c(primary, 0))
        p.fillRect(QRectF(-1.34, -1.34, 2.68, 2.68), glow)
        # The neck stays fixed as the head turns. Cache its detailed metalwork
        # until a new theme or a change of assistant state relights it.
        collar_key = (primary.rgb(), accent.rgb(), bg.rgb())
        if self._collar_key != collar_key:
            self._collar = QImage(360, 240, QImage.Format.Format_ARGB32_Premultiplied)
            self._collar.fill(Qt.GlobalColor.transparent)
            painter = QPainter(self._collar)
            try:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.scale(300, 300)
                painter.translate(.6, -.55)
                self._draw_collar(painter, dark, steel, bg, primary, accent)
            finally:
                painter.end()
            self._collar_key = collar_key
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRectF(-.6, .55, 1.2, .8), self._collar)
        self._draw_head(p, r, primary, accent, bg, white, dark, steel)

    @staticmethod
    def _draw_collar(p, dark, steel, bg, primary, accent):
        spine = _gradient(-.35, 0, .35, 0, dark, steel, bg, dark, bg, steel, dark)
        p.fillRect(QRectF(-.35, .58, .7, .64), spine)
        for i in range(8):
            _disk(p, 0, .82+i*.052, .36, .052, bg)
            _disk(p, 0, .83+i*.052, .36, .047, spine)
        collar = _gradient(-.59, 0, .59, 0, dark, steel, dark, bg, dark, steel, dark)
        for y, radius, brush in ((1.19, .57, collar), (1.16, .55, accent),
                                 (1.14, .56, collar), (1.105, .50, spine)):
            _disk(p, 0, y, radius, .118, brush)
        for s in (-1, 1):
            x = s*.31
            p.fillPath(_path([(x*.6, .77), (x*1.16, .62), (x*1.4, 1.08),
                              (x, 1.18)], True),
                       _gradient(x*.76, 1., x*1.34, .89, bg, steel, dark, bg))
            p.setPen(QPen(_c(primary, 190), .012))
            p.drawLine(QPointF(x*.93, .79), QPointF(x*1.14, 1.09))

    def _draw_head(self, p, r, primary, accent, bg, white, dark, steel):
        verts, normals = self._pose()

        def project(v):
            return v[:, :2] * np.array([1, -1], np.float32) / (1 - v[:, 2:3]/6.)

        xy = project(verts)
        ears = project(np.array([[-.68, -.07, -.10], [.68, -.07, -.10]],
                                np.float32) @ self._rotation().T)
        for x, y in ears:
            rim = _gradient(x, y-.22, x, y+.22, white, dark, steel, bg)
            for width, height, brush in ((.137, .248, rim), (.117, .232, bg),
                                         (.093, .195, accent), (.074, .178, rim)):
                _disk(p, x, y, width, height, brush)
            p.setPen(QPen(_c(white, 145), .006))
            for angle in range(0, 360, 15):
                a = math.radians(angle)
                p.drawLine(QPointF(x+.095*math.sin(a), y+.201*math.cos(a)),
                           QPointF(x+.108*math.sin(a), y+.221*math.cos(a)))

        if self._material_key != primary.rgb():
            self._material = _studio(primary)
            self._material_key = primary.rgb()
        # Bound the pixel cost independently of window size and display DPI.
        scale = max(90, min(176, round(r * p.device().devicePixelRatioF())))
        w, h = int(scale*1.8), int(scale*2.30)
        offset = np.array([w/2, scale*1.08], np.float32)
        # Reuse the surface for eye movements, the idle Still mode and any
        # extra repaints Qt requests between two animation ticks.
        key = (scale, self._material_key, (xy * (scale*2)).round().astype(np.int16).tobytes())
        if key != self._cached_frame:
            depth = verts[self._head_faces, 2].mean(axis=1)
            faces = self._head_faces[np.argsort(depth)]
            self._pixels = _surface(xy*scale + offset, faces, normals, self._shade,
                                    self._material, (w, h))
            self._cached_frame = key
        rgba = self._pixels
        image = QImage(rgba.data, w, h, rgba.strides[0], QImage.Format.Format_RGBA8888_Premultiplied)
        p.drawImage(QRectF(-w/(2*scale), -1.08, w/scale, h/scale), image)
        self._plates(p, xy, primary, accent, bg, white)
        # The crown inserts follow the same camera and rotation as the head.
        for side in (-1, 1):
            insert = np.array([[.30, .56, .34], [.33, .71, .17], [.20, .85, .09],
                               [.18, .83, .11], [.29, .70, .19], [.275, .56, .35]],
                              np.float32)
            insert[:, 0] *= side
            cap = project(insert @ self._rotation().T)
            p.fillPath(_path(cap, True), _c(bg, 165))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(white, 165), .006))
            p.drawPath(_path(cap[:3]))
            p.setPen(QPen(primary, .009))
            p.drawPath(_path([(cap[1]+cap[4])/2, (cap[2]+cap[3])/2]))
        self._features(p, xy, primary, accent, bg, white, steel)

    def _plates(self, p, xy, primary, accent, bg, white):
        """Inset cheek plates, temple vents and recessed status lights."""
        for mirror in (False, True):
            def pts(*indices):
                return xy[[self._mirror[i] if mirror else i for i in indices]]

            def seam(indices, width, color):
                points = pts(*indices)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_c(white, 145), width*.72))
                p.drawPath(_path(points + [0, width*.76]))
                p.setPen(QPen(color, width))
                p.drawPath(_path(points))

            border = (10, 338, 297, 332, 298, 301, 383, 372, 345, 352, 376,
                      433, 416, 364, 378)
            seam(border, .012, _c(bg, 220))
            seam((345, 346, 347, 449), .009, _c(bg, 200))
            seam((352, 280, 427, 432, 422, 424, 431, 369), .008, _c(bg, 194))
            p.fillPath(_path(pts(352, 376, 433, 416, 411, 280), True), _c(bg, 135))
            seam((298, 301, 383), .026, bg)
            seam((298, 301, 383), .010, primary)
            seam((376, 433, 416), .023, bg)
            seam((376, 433, 416), .009, accent)
            a, b, c = pts(352, 376, 280)
            for t in (.24, .48, .72):
                start = a*(1-t)+b*t
                end = start + (c-a)*.54
                p.setPen(QPen(bg, .013))
                p.drawPath(_path([start, end]))
            for x, y in pts(332, 345, 369):
                _disk(p, x, y, .017, .017, bg)
                _disk(p, x, y, .010, .010, primary)

    def _features(self, p, xy, primary, accent, bg, white, steel):
        for side in ("l", "r"):
            eye = xy[self._lm["eye_"+side]].copy()
            x, y = eye.mean(axis=0)
            openness = max(.05, self._lids + self._r_eye*.25)
            eye[:, 1] = y + (eye[:, 1]-y)*1.36*(1-self._blink)*openness
            p.fillPath(_path(xy[self._lm["eye_"+side]], True), steel)
            aperture = _path(eye, True)
            p.setPen(QPen(bg, .020))
            p.setBrush(_gradient(x, y-.045, x, y+.05, bg, steel, white, steel))
            p.drawPath(aperture)
            p.save()
            p.setClipPath(aperture)
            x += (.035*self._gaze[0] + self._pointer[0]*.021)*self._motion
            y -= (.026*self._gaze[1] - self._pointer[1]*.015)*self._motion
            iris = QRadialGradient(float(x), float(y), .067)
            for pos, color in ((0, bg), (.43, bg), (.51, white), (.66, primary),
                               (.78, accent), (.86, bg), (1, bg)):
                iris.setColorAt(pos, color)
            _disk(p, x, y, .067, .067, iris)
            _disk(p, x-.019, y-.016, .010, .010, white)
            p.restore()
            brow = xy[self._lm["brow_"+side]]
            lower = brow + np.column_stack((np.zeros(5), [.002, .022, .033, .038, .025]))
            p.fillPath(_path(np.vstack((brow, lower[::-1])), True), bg)
        for i in (60, 290):
            x, y = xy[i]
            _disk(p, x, y, .032, .010, _c(bg, 185))

        lips = xy[self._lm["lips_in"]].copy()
        rim = xy[self._lm["lips_out"]]
        x, y = lips.mean(axis=0)
        dark_lip = _blend(bg, steel, 66)
        p.fillPath(_path(rim, True), _gradient(x, y-.09, x, y+.12, _c(steel, 165),
                                              dark_lip, _blend(bg, steel, 158), dark_lip))
        # Blend paired opposing points, keeping a smile and head roll intact.
        opposite = lips[np.arange(0, -len(lips), -1)]
        lips += (opposite-lips) * (.39*(1-self._mouth))
        opening = _path(lips, True)
        p.fillPath(opening, bg)
        if self._mouth > .12:
            p.save()
            p.setClipPath(opening)
            p.setPen(QPen(steel, .045*self._mouth))
            p.drawPath(_path(lips[11:]))
            p.restore()
