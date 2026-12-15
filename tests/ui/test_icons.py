import os
import xml.etree.ElementTree as ET

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from imagory.ui.icons import app_icon, asset_path  # noqa: E402


def test_app_icon_not_null():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    assert app is not None
    assert not app_icon().isNull()


@pytest.mark.parametrize("name", ["imagory-mark.svg", "imagory-logo.svg", "imagory-logo-dark.svg"])
def test_svgs_are_well_formed(name):
    root = ET.parse(asset_path(name)).getroot()
    assert root.tag.endswith("svg")


def test_every_bundled_icon_draws_in_the_given_colour():
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication

    from imagory.ui.icons import icon

    QApplication.instance() or QApplication([])
    names = sorted(p.stem for p in asset_path("icons").glob("*.svg"))
    assert {"pencil", "editor-crop", "editor-undo", "editor-rotate-left"} <= set(names)
    for name in names:
        image = icon(name, "#ff0000", 24).pixmap(24, 24).toImage()
        pixels = [
            image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())
        ]
        darkest = max(pixels, key=lambda c: c.alpha())
        assert darkest.alpha() > 128, name
        assert darkest.rgb() == QColor("#ff0000").rgb(), name
    assert icon("x", "#ff0000", 24) is icon("x", "#ff0000", 24)
