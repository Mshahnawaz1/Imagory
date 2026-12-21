"""The Settings page: controls reflect preferences and emit the right signals."""

import os
from dataclasses import replace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

from imagory import __version__, preferences  # noqa: E402
from imagory.ui import theme  # noqa: E402
from imagory.ui.fonts import FONT_CHOICES  # noqa: E402
from imagory.ui.settings_page import SettingsPage, licences_path  # noqa: E402


def make_page(qtbot, tmp_path):
    page = SettingsPage(tmp_path / "data")
    qtbot.addWidget(page)
    return page


def button(page, text):
    return next(b for b in page.findChildren(QPushButton) if b.text() == text)


def test_controls_show_the_saved_preferences(qtbot, tmp_path):
    preferences.save(replace(preferences.load(), theme=theme.DARK_MODE, font="Inter"))
    page = make_page(qtbot, tmp_path)
    assert page.theme_buttons[theme.DARK_MODE].isChecked()
    assert page.font_combo.currentText() == "Inter"
    items = [page.font_combo.itemText(i) for i in range(page.font_combo.count())]
    assert items == list(FONT_CHOICES)


def test_defaults(qtbot, tmp_path):
    page = make_page(qtbot, tmp_path)
    assert page.theme_buttons[theme.SYSTEM].isChecked()
    assert page.font_combo.currentText() == "Source Sans 3"


def test_theme_radio_emits_and_does_not_save(qtbot, tmp_path):
    page = make_page(qtbot, tmp_path)
    with qtbot.waitSignal(page.themeChanged) as sig:
        page.theme_buttons[theme.LIGHT_MODE].click()
    assert sig.args == [theme.LIGHT_MODE]
    assert preferences.load().theme == theme.SYSTEM


def test_set_theme_mode_resyncs_quietly(qtbot, tmp_path):
    page = make_page(qtbot, tmp_path)
    with qtbot.assertNotEmitted(page.themeChanged):
        page.set_theme_mode(theme.DARK_MODE)
    assert page.theme_buttons[theme.DARK_MODE].isChecked()


def test_font_choice_is_saved_and_emitted(qtbot, tmp_path):
    page = make_page(qtbot, tmp_path)
    with qtbot.waitSignal(page.fontChanged) as sig:
        page.font_combo.setCurrentIndex(1)
        page.font_combo.activated.emit(1)
    assert sig.args == [FONT_CHOICES[1]]
    assert preferences.load().font == FONT_CHOICES[1]


def test_buttons_emit_their_signals(qtbot, tmp_path):
    page = make_page(qtbot, tmp_path)
    for text, signal in [
        ("Open folder", page.openDataFolderRequested),
        ("Manage sources ›", page.manageSourcesRequested),
        ("Open log folder", page.openLogFolderRequested),
    ]:
        with qtbot.waitSignal(signal):
            button(page, text).click()


def test_data_folder_is_shown_read_only_and_copyable(qtbot, tmp_path):
    page = make_page(qtbot, tmp_path)
    assert page.folder_edit.text() == str(tmp_path / "data")
    assert page.folder_edit.isReadOnly()
    button(page, "Copy").click()
    assert QApplication.clipboard().text() == str(tmp_path / "data")


def test_about_shows_the_version_and_the_licences_file_exists(qtbot, tmp_path):
    page = make_page(qtbot, tmp_path)
    assert f"Imagory {__version__}" in [label.text() for label in page.findChildren(QLabel)]
    assert licences_path().is_file()


def test_interface_size_is_saved_and_noted(qtbot, tmp_path):
    page = make_page(qtbot, tmp_path)
    assert page.size_combo.currentData() == preferences.DEFAULT_INTERFACE_SIZE
    assert not page.size_note.isHidden()
    assert "Restart Imagory" in page.size_combo.accessibleDescription()
    page.size_combo.setCurrentIndex(page.size_combo.findData(130))
    page.size_combo.activated.emit(page.size_combo.currentIndex())
    assert preferences.load().interface_size == 130
    assert not page.size_note.isHidden()
