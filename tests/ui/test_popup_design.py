"""Exercise the shared popup styling through the application's controls."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QComboBox, QInputDialog

from imagory.ui import theme
from tests.ui import test_shell as shell

calls, window = shell.calls, shell.window


def escape_combo(qtbot, combo):
    assert combo.isVisible() and combo.isEnabled()
    index = combo.currentIndex()
    combo.setFocus()
    qtbot.waitUntil(combo.hasFocus)
    combo.showPopup()
    view = combo.view()
    qtbot.waitUntil(view.isVisible)
    assert view.visualRect(view.model().index(0, 0)).height() >= 20
    qtbot.keyClick(view, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: not view.isVisible())
    qtbot.waitUntil(combo.hasFocus)
    assert combo.currentIndex() == index


def escape_menu(qtbot, menu):
    menu.popup(QPoint(100, 100))
    qtbot.waitUntil(menu.isVisible)
    first = next(
        action for action in menu.actions() if action.isEnabled() and not action.isSeparator()
    )
    menu.setActiveAction(first)
    assert menu.actionGeometry(first).height() >= 20
    qtbot.keyClick(menu, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: not menu.isVisible())


def test_long_dialog_picker_opens_below_the_field_and_scrolls(qtbot):
    theme.apply_theme(QApplication.instance(), theme.LIGHT_MODE)
    dialog = QInputDialog()
    qtbot.addWidget(dialog)
    dialog.setComboBoxItems([f"Folder {i}" for i in range(60)])
    dialog.show()
    picker = dialog.findChild(QComboBox)
    picker.showPopup()
    view = picker.view()
    qtbot.waitUntil(view.isVisible)
    assert picker.maxVisibleItems() == 8
    assert view.objectName() == "choice-popup"
    assert view.height() <= view.sizeHintForRow(0) * 8 + 12
    assert view.verticalScrollBar().maximum() > 0
    assert view.mapToGlobal(QPoint()).y() >= picker.mapToGlobal(picker.rect().bottomLeft()).y()
    qtbot.keyClick(view, Qt.Key.Key_Escape)


@pytest.mark.parametrize("mode", (theme.LIGHT_MODE, theme.DARK_MODE))
def test_page_and_selection_popups(window, qtbot, mode):
    theme.apply_theme(QApplication.instance(), mode)
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    escape_menu(qtbot, window.header.more_button.menu())
    grid_menu = window.build_grid_menu(0)
    escape_menu(qtbot, grid_menu)
    grid_menu.deleteLater()
    window.grid.select_all()
    escape_menu(qtbot, window.selection_more.menu())
    window.grid.clear_selection()
    window.pages.setCurrentWidget(window.sources_page)
    window.sources_page.refresh()
    escape_menu(qtbot, next(iter(window.sources_page.cards.values())).more_button.menu())
    window.show_albums_page()
    escape_menu(qtbot, window.albums.album_menu)
    window.show_people_page()
    escape_menu(qtbot, window.people_menu)

    window.show_settings()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    combos = [combo for combo in window.settings_page.findChildren(QComboBox) if combo.isVisible()]
    assert window.settings_page.font_combo in combos and window.settings_page.size_combo in combos
    for combo in combos:
        escape_combo(qtbot, combo)


@pytest.mark.parametrize("mode", (theme.LIGHT_MODE, theme.DARK_MODE))
def test_filter_popups(window, qtbot, mode):
    theme.apply_theme(QApplication.instance(), mode)
    bar = window.filter_bar
    bar.set_providers(folders=lambda _source: ["Camera"], people=lambda: [(1, "Person", 1, False)])
    button = window.header.filter_button
    window.activateWindow()
    button.setFocus()
    qtbot.waitUntil(button.hasFocus)
    popover = button.menu()
    popover.popup(button.mapToGlobal(button.rect().bottomLeft()))
    qtbot.waitUntil(bar._source_button.hasFocus)
    for control in (bar._folder, bar._person):
        escape_combo(qtbot, control)
    date = bar._date_from
    qtbot.mouseClick(
        date, Qt.MouseButton.LeftButton, pos=QPoint(date.width() - 10, date.height() // 2)
    )
    calendar = date.calendarWidget()
    qtbot.waitUntil(calendar.isVisible)
    qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: not calendar.isVisible())
    for control in (bar._source_button, bar._show_only_button):
        assert control.property("dropdown")
        escape_menu(qtbot, control.menu())
    qtbot.keyClick(popover, Qt.Key.Key_Escape)
    qtbot.waitUntil(button.hasFocus)


@pytest.mark.parametrize("mode", (theme.LIGHT_MODE, theme.DARK_MODE))
def test_viewer_and_editor_dropdowns(window, qtbot, mode):
    theme.apply_theme(QApplication.instance(), mode)
    window.open_viewer(0)
    viewer = window.viewer
    qtbot.waitUntil(viewer.edit_button.isVisible)
    escape_menu(qtbot, viewer.more_menu)
    viewer.activateWindow()
    qtbot.waitUntil(viewer.isActiveWindow)
    viewer.edit_button.click()
    editor = viewer._editor
    qtbot.waitUntil(editor.save_button.isEnabled)
    escape_menu(qtbot, editor.save_menu)
    viewer.activateWindow()
    qtbot.waitUntil(viewer.isActiveWindow)
    editor.tabs.setCurrentIndex(2)
    for combo in (editor.markup_kind, editor.markup_direction, editor.markup_color):
        escape_combo(qtbot, combo)
    editor.tabs.setCurrentIndex(3)
    escape_combo(qtbot, editor.format)


@pytest.mark.parametrize("mode", (theme.LIGHT_MODE, theme.DARK_MODE))
def test_the_photo_focus_outline_is_continuous(window, qtbot, mode):
    theme.apply_theme(QApplication.instance(), mode)
    window.activateWindow()
    window.grid.set_current_index(0)
    window.grid.setFocus()
    qtbot.waitUntil(window.grid.hasFocus)
    tile = window.grid.visual_rect(0)
    pixmap = window.grid.viewport().grab()
    ratio = pixmap.devicePixelRatio()
    image = pixmap.toImage()
    focus = QColor(theme.tokens().focus)
    y = round((tile.top() - 2) * ratio)
    center = tile.center().x()
    assert all(
        image.pixelColor(round(x * ratio), y) == focus for x in range(center - 16, center + 16)
    )
