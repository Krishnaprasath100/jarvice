"""Export the desktop 3D companion for the phone. Run python -m tools.render_companion."""
import math
from pathlib import Path

from PIL import Image
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QPainter

from core.plush_avatar import PlushAvatar


def render():
    avatar = PlushAvatar()
    frames = []
    for i in range(72):
        phase = math.tau * i / 72
        avatar._yaw = .13 * math.sin(phase)
        avatar._pitch = .042 * math.sin(phase * 2)
        avatar._breath = 2.3 * math.sin(phase * 2)
        avatar._swing = 3.5 * math.sin(phase * 2)
        avatar._r_roll = .055 * math.sin(phase)
        avatar._blink = max(0., 1 - abs(i - 42) / 2)
        avatar._r_smile = .5 * (1 - math.cos(phase))
        frame = QImage(256, 300, QImage.Format.Format_RGBA8888)
        frame.fill(Qt.GlobalColor.transparent)
        painter = QPainter(frame)
        try:
            avatar.paint(painter, 128, 123, 122, QColor(), QColor(), QColor())
        finally:
            painter.end()
        frames.append(Image.frombytes("RGBA", (256, 300),
                                      frame.constBits().asstring(frame.sizeInBytes())))
    target = Path(__file__).resolve().parents[1] / "dashboard" / "static"
    frames[0].save(target / "companion-still.webp", quality=91)
    frames[0].save(target / "companion.webp", save_all=True, append_images=frames[1:],
                   duration=65, loop=0, quality=84)


if __name__ == "__main__":
    render()
