"""The interface font: bundled families load, anything else falls back to the system font."""

import logging
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFontInfo  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from imagory.ui.fonts import BODY_PX, FONT_CHOICES, SYSTEM_FONT, apply_font  # noqa: E402


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    yield app
    apply_font(app, SYSTEM_FONT)


@pytest.mark.parametrize("family", [f for f in FONT_CHOICES if f != SYSTEM_FONT])
def test_bundled_family_is_used(app, family):
    apply_font(app, family)
    assert QFontInfo(app.font()).family() == family
    assert app.font().pixelSize() == BODY_PX


def test_unknown_family_falls_back_to_the_system_font(app, caplog):
    with caplog.at_level(logging.WARNING):
        apply_font(app, "No Such Font")
    assert "No Such Font" in caplog.text
    assert app.font().family() != "No Such Font"
    assert app.font().pixelSize() == BODY_PX


def test_a_new_family_reaches_widgets_under_the_style_sheet(app, qtbot):
    from PySide6.QtWidgets import QLabel

    from imagory.ui.fonts import role_font
    from imagory.ui.theme import apply_theme

    apply_theme(app, "light")
    plain, titled = QLabel("plain"), QLabel("title")
    titled.setFont(role_font(20))
    for label in (plain, titled):
        qtbot.addWidget(label)
        label.show()
    apply_font(app, "Inter")
    apply_font(app, "IBM Plex Sans")  # the change the theme switch used to be needed for
    for label in (plain, titled):
        assert QFontInfo(label.font()).family() == "IBM Plex Sans"
    assert titled.font().pixelSize() == 20
