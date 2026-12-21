"""The application icon and bundled UI icons tinted to a theme colour."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from imagory import paths

STROKE_WIDTH = "1.75"  # Lucide ships 2; the plan's icons are a little lighter

_icons: dict[tuple[str, str, int, float], QIcon] = {}


def asset_path(name: str) -> Path:
    """Locate a file in the top-level ``assets`` folder (dev tree or PyInstaller bundle)."""
    if getattr(sys, "_MEIPASS", None) is not None:
        return paths.resource_path(f"assets/{name}")
    return Path(__file__).resolve().parents[2] / "assets" / name


def app_icon() -> QIcon:
    icon = QIcon()
    for name in ("imagory-256.png", "imagory.ico"):
        path = asset_path(name)
        if path.is_file():
            icon.addFile(str(path))
    return icon


def icon(name: str, colour: str, size: int = 16) -> QIcon:
    """The bundled icon ``assets/icons/<name>.svg`` drawn in ``colour`` (a theme token) at
    ``size`` logical pixels, for the screen's pixel ratio. Cached, so asking again is cheap."""
    ratio = QGuiApplication.instance().devicePixelRatio()
    key = (name, colour, size, ratio)
    if key not in _icons:
        svg = asset_path(f"icons/{name}.svg").read_text(encoding="utf-8")
        svg = svg.replace("currentColor", colour).replace(
            'stroke-width="2"', f'stroke-width="{STROKE_WIDTH}"'
        )
        pixmap = QPixmap(round(size * ratio), round(size * ratio))
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        QSvgRenderer(QByteArray(svg.encode())).render(painter)
        painter.end()
        pixmap.setDevicePixelRatio(ratio)
        _icons[key] = QIcon(pixmap)
    return _icons[key]


def button_icon(name: str, colour: str, disabled: str, size: int = 16) -> QIcon:
    """Give a themed control its own disabled colour without changing a cached icon."""
    result = QIcon(icon(name, colour, size))
    result.addPixmap(icon(name, disabled, size).pixmap(size, size), QIcon.Mode.Disabled)
    return result
