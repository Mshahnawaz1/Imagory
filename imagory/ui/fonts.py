"""The interface font (docs/ui-revamp.md §5): one of the bundled families, or the system font.

A family is registered with Qt only when it is used, not all at once."""

from __future__ import annotations

import logging

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from imagory.ui.icons import asset_path

log = logging.getLogger(__name__)

SYSTEM_FONT = "System"
FONT_CHOICES = (
    "Source Sans 3",
    "Inter",
    "IBM Plex Sans",
    "Noto Sans",
    SYSTEM_FONT,
)
BODY_PX = 14

_registered: set[str] = set()


def _register(family: str) -> bool:
    """Register a bundled family's files (``assets/fonts/source-sans-3/`` and so on)."""
    if family in _registered:
        return True
    folder = asset_path(f"fonts/{family.lower().replace(' ', '-')}")
    files = sorted(folder.glob("*.ttf"))
    if files and all(QFontDatabase.addApplicationFont(str(f)) != -1 for f in files):
        _registered.add(family)
        return True
    return False


def apply_font(app: QApplication, family: str) -> None:
    """Use ``family`` for the whole interface at body size, live. System, or a family that is
    unknown or fails to register, gives the system UI font (the failure is logged)."""
    if family != SYSTEM_FONT and family in FONT_CHOICES and _register(family):
        font = QFont(family)
    else:
        if family != SYSTEM_FONT:
            log.warning("Could not load the font %r; using the system font", family)
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    font.setPixelSize(BODY_PX)
    app.setFont(font)
    # Widgets polished by the app style sheet keep their old font until it is set again.
    app.setStyleSheet(app.styleSheet())


def role_font(px: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """A size and weight from the type table (docs/ui-revamp.md §5), in the interface family:
    only the size and weight are set, so the family still follows ``apply_font``."""
    font = QFont()
    font.setPixelSize(px)
    font.setWeight(weight)
    return font
