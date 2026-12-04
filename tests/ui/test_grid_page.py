"""The Photos page: the grid with its info panel, and the sizes kept in ui.json."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from dataclasses import replace  # noqa: E402

from PySide6.QtCore import Qt  # noqa: E402

from imagory import preferences  # noqa: E402
from imagory.ui.grid_page import GridPage, size_for  # noqa: E402


class Source:
    def day_counts(self):
        return [((2020, 1, 1), 10)]

    def aspects(self):
        return [None] * 10

    def item(self, index):
        return index

    def tooltip(self, index):
        return ""


def make_page(qtbot, width=1200):
    page = GridPage()
    qtbot.addWidget(page)
    page.resize(width, 700)
    page.show()
    qtbot.waitExposed(page)
    page.grid.set_data_source(Source())
    return page


def test_size_for_saved_pixels():
    assert size_for(160) == "medium"
    assert size_for(100) == "small"
    assert size_for(400) == "large"


def test_thumbnail_size_is_remembered(qtbot):
    preferences.save(replace(preferences.load(), thumb_size=240))
    page = make_page(qtbot)
    assert page.grid.thumbnail_size == "large"
    page.grid.step_thumbnail_size(-1)
    assert preferences.load().thumb_size == 160


def test_info_panel_toggles_with_i_and_is_remembered(qtbot):
    page = make_page(qtbot)
    asked, toggled = [], []
    page.info_requested.connect(asked.append)
    page.info_toggled.connect(toggled.append)
    assert not page.info_shown()
    page.grid.click(3, Qt.KeyboardModifier.NoModifier)
    assert asked == []  # nothing to show while closed
    assert page.info_action.shortcut().toString() == "I"
    page.info_action.trigger()  # I, anywhere on the page
    assert page.info_shown() and toggled == [True] and asked == [3]
    assert page.info_action.isChecked()
    assert preferences.load().info_open
    page.grid.click(5, Qt.KeyboardModifier.NoModifier)
    assert asked == [3, 5]  # follows the current photo
    page.toggle_info()  # the header's ⓘ
    assert not page.info_shown() and toggled == [True, False]
    assert not page.info_action.isChecked()
    assert not preferences.load().info_open

    preferences.save(replace(preferences.load(), info_open=True))
    assert make_page(qtbot).info_shown()


def test_narrow_page_hides_the_panel_without_forgetting(qtbot):
    preferences.save(replace(preferences.load(), info_open=True))
    page = make_page(qtbot)
    assert page.info_shown()
    page.resize(800, 700)
    assert not page.info_shown() and preferences.load().info_open
    page.resize(1200, 700)
    assert page.info_shown()
    page.resize(800, 700)
    page.toggle_info()  # asked for in a narrow page: it shows
    assert page.info_shown()
