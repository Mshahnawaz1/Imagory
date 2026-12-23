"""Keyboard and focus (docs/ui-revamp.md §3, §7): every shortcut from before the revamp still
fires, Tab runs sidebar, header, content, info panel, focus shows on screen, and icon-only
buttons have a name and a tooltip."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractButton,
    QApplication,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QTabBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from imagory import db  # noqa: E402
from imagory.ui.activity import Activity  # noqa: E402
from imagory.ui.face_groups_page import FaceGroupsPage  # noqa: E402
from imagory.ui.photo_grid import ThumbnailProvider  # noqa: E402
from imagory.ui.theme import DARK_MODE, LIGHT_MODE, apply_theme  # noqa: E402
from tests.ui import test_shell as shell  # noqa: E402
from tests.ui import test_viewer_browsing as browsing  # noqa: E402

calls, window = shell.calls, shell.window
conn = browsing.conn

Key, Mod = Qt.Key, Qt.KeyboardModifier
CTRL = Mod.ControlModifier


@pytest.fixture(scope="module", autouse=True)
def full_keyboard_navigation(qapp):
    # Cocoa follows the system's Keyboard navigation setting. Exercise the full app focus order.
    hints = qapp.styleHints()
    previous = hints.tabFocusBehavior()
    hints.setTabFocusBehavior(Qt.TabFocusBehavior.TabFocusAllControls)
    yield
    hints.setTabFocusBehavior(previous)


@pytest.fixture
def active(window, qtbot):
    """The shell window, active, so that shortcuts and the focus work as on screen."""
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    window.grid.setFocus()
    return window


def press(qtbot, key, modifiers=Mod.NoModifier) -> None:
    """A key press where the focus is, as the user's keyboard sends it."""
    qtbot.keyClick(QApplication.focusWidget(), key, modifiers)


def viewer_for(qtbot, conn, tmp_path):
    viewer, _ = browsing.make_viewer(qtbot, conn, tmp_path, count=3)
    viewer.move(100, 100)  # clear of the offscreen cursor: a hovered overlay never fades
    viewer.show()
    viewer.activateWindow()
    qtbot.waitUntil(viewer.isActiveWindow)
    viewer.setFocus()
    return viewer


def tab_stops(qtbot, window) -> list[QWidget]:
    """The widgets Tab visits, in order, starting from the sidebar's first row."""
    start = window.sidebar.rows["photos"]
    start.setFocus()
    stops = [start]
    for _ in range(100):
        press(qtbot, Key.Key_Tab)
        widget = QApplication.focusWidget()
        if widget is start:
            return stops
        stops.append(widget)
    raise AssertionError("Tab never came back to the first sidebar row")


def region(window, widget: QWidget) -> int:
    areas = (window.sidebar, window.header, window.filter_bar, window.grid, window.grid_page.info)
    return next((i for i, area in enumerate(areas) if area.isAncestorOf(widget)), 3)


# --- shortcuts from before the revamp -------------------------------------------------------


def test_the_window_shortcuts_still_fire(active, calls, qtbot):
    window = active
    press(qtbot, Key.Key_O, CTRL)  # File › Add source…
    assert calls[-2:] == ["show_sources", "add_source_interactive"]
    refresh = window.rescan_action.shortcut()[0]
    press(qtbot, refresh.key(), refresh.keyboardModifiers())
    assert calls[-1] == "rescan"
    collapsed = window.sidebar.collapsed
    press(qtbot, Key.Key_B, CTRL)  # View › Show sidebar
    assert window.sidebar.collapsed != collapsed
    press(qtbot, Key.Key_Q, CTRL)  # File › Exit
    assert window.closing


def test_the_grid_keys_still_work(active, qtbot):
    window, grid = active, active.grid
    opened = []
    grid.activated.connect(opened.append)
    press(qtbot, Key.Key_Home)
    assert grid.current_index() == 0
    press(qtbot, Key.Key_Right)
    assert grid.current_index() == 1
    press(qtbot, Key.Key_Left)
    press(qtbot, Key.Key_Right, CTRL)  # moves the focus only
    press(qtbot, Key.Key_Space, CTRL)  # and toggles that photo too
    assert grid.selected_indexes() == [1]
    press(qtbot, Key.Key_Left, CTRL)
    press(qtbot, Key.Key_Space, CTRL)
    assert grid.selected_indexes() == [0, 1]
    press(qtbot, Key.Key_End)
    assert grid.current_index() == grid.count() - 1
    press(qtbot, Key.Key_A, CTRL)
    assert grid.selected_count() == grid.count()
    press(qtbot, Key.Key_Return)
    assert opened == [grid.count() - 1]
    assert window.viewer.isVisible()
    qtbot.waitUntil(window.viewer.hasFocus)
    press(qtbot, Key.Key_Escape)
    assert not window.viewer.isVisible()
    qtbot.waitUntil(grid.hasFocus)


def test_the_viewer_keys_still_work(qtbot, conn, tmp_path):
    viewer = viewer_for(qtbot, conn, tmp_path)
    closed = []
    viewer.closed.connect(closed.append)
    press(qtbot, Key.Key_Right)
    assert viewer.row == 1
    press(qtbot, Key.Key_Left)
    assert viewer.row == 0
    qtbot.waitUntil(lambda: not viewer.canvas._image.isNull())
    for key in (Key.Key_Plus, Key.Key_Equal):
        before = viewer.canvas.zoom
        press(qtbot, key)
        assert viewer.canvas.zoom > before
    press(qtbot, Key.Key_Minus)
    press(qtbot, Key.Key_0)
    assert viewer.canvas.zoom == 1.0
    press(qtbot, Key.Key_I)
    assert viewer.info_panel.isVisible()
    press(qtbot, Key.Key_F)
    assert viewer.canvas.faces_visible
    for key in (Key.Key_Escape, Key.Key_Backspace, Key.Key_Back):
        viewer.show()
        qtbot.keyClick(viewer, key)
        assert not viewer.isVisible()
    viewer.show()
    qtbot.mouseClick(viewer, Qt.MouseButton.BackButton)
    assert closed == [0] * 4


# --- Tab order ------------------------------------------------------------------------------


def test_tab_runs_sidebar_header_content_info_panel(active, qtbot):
    window = active
    window.grid_page.info_action.trigger()
    window.grid.set_current_index(0)
    window.filter_bar.duplicates_action.setChecked(True)
    window.filter_bar.duplicates_action.setChecked(False)
    window.filter_bar.search_box.setText("jpg")
    qtbot.waitUntil(lambda: window.filter_bar.isVisible() and window.grid_source.complete)
    stops = tab_stops(qtbot, window)
    order = [region(window, w) for w in stops]
    assert order == sorted(order) and set(order) == {0, 1, 2, 3, 4}
    header = [w for w in stops if window.header.isAncestorOf(w)]
    buttons = (window.header.filter_button, window.header.info_button, window.header.more_button)
    assert header[-4:] == [window.filter_bar.search_box, *buttons]
    assert window.grid_page.info.reveal_button in stops


def test_tab_reaches_the_page_buttons_before_the_cards(active, qtbot):
    window = active
    window.sidebar.rows["sources"].click()
    window.pages.setCurrentWidget(window.sources_page)  # the fixture replaces show_sources
    window.sources_page.refresh()
    window._update_bars()
    qtbot.wait(10)  # new cards are shown by their layout
    stops = tab_stops(qtbot, window)
    page = window.sources_page
    card = next(iter(page.cards.values()))
    wanted = [page.rescan_all_button, page.add_button, card.rescan_button, card.more_button]
    assert [w for w in stops if w in wanted] == wanted


def test_tab_goes_from_a_tile_to_its_menu_button(active, qtbot):
    window = active
    db.add_photos_to_album(
        window.conn, db.create_album(window.conn, "Trip"), [window.photos[0].photo_id]
    )
    window.show_albums_page()
    qtbot.wait(10)
    tile = window.albums.page.tiles()[0]
    tile.setFocus()
    press(qtbot, Key.Key_Tab)
    assert QApplication.focusWidget() is tile.more_button and tile.more_button.isVisible()
    press(qtbot, Key.Key_Tab)
    assert not tile.more_button.isVisible()


def test_tabbing_into_the_grid_shows_where_the_focus_is(active, qtbot):
    window = active
    window.header.more_button.setFocus()
    assert window.grid.current_index() == -1
    press(qtbot, Key.Key_Tab)
    assert QApplication.focusWidget() is window.grid
    assert window.grid.current_index() == 0 and window.grid.selected_count() == 0


# --- the viewer's buttons -------------------------------------------------------------------


def test_escaping_the_viewer_returns_keyboard_focus_to_the_photo_tile(active, qtbot):
    window = active
    window.grid.set_current_index(1)
    press(qtbot, Key.Key_Return)
    qtbot.waitUntil(window.viewer.isActiveWindow)
    press(qtbot, Key.Key_Escape)
    qtbot.waitUntil(lambda: QApplication.focusWidget() is window.grid)
    assert window.grid.current_index() == 1


def test_tab_reaches_the_viewer_buttons_and_the_keys_still_work(qtbot, conn, tmp_path):
    viewer = viewer_for(qtbot, conn, tmp_path)
    viewer._fade_out()
    qtbot.waitUntil(lambda: not viewer.bar.isVisible())
    press(qtbot, Key.Key_Tab)  # brings the overlay back
    assert viewer.bar.isVisible() and QApplication.focusWidget() is viewer.back_button
    viewer._fade_out()
    assert viewer.overlay_shown  # it stays while one of its buttons has the focus
    press(qtbot, Key.Key_Right)
    assert viewer.row == 1
    press(qtbot, Key.Key_Tab)
    press(qtbot, Key.Key_Space)  # the focused button: Zoom out, after the hidden Faces
    assert QApplication.focusWidget() is viewer.zoom_out_button


def test_a_mouse_click_on_a_viewer_button_leaves_the_focus(qtbot, conn, tmp_path):
    viewer = viewer_for(qtbot, conn, tmp_path)
    qtbot.mouseClick(viewer.zoom_in_button, Qt.MouseButton.LeftButton)
    assert QApplication.focusWidget() is viewer


# --- other keyboard reach -------------------------------------------------------------------


def test_the_activity_item_opens_its_summary_from_the_keyboard(qtbot):
    activity = Activity()
    qtbot.addWidget(activity)
    opened = []
    activity.start("scan", "Scanning", summary=lambda: opened.append(True))
    assert activity.focusPolicy() == Qt.FocusPolicy.TabFocus
    qtbot.keyClick(activity, Key.Key_Return)
    assert opened == [True] and activity.accessibleName() == "Scanning"
    activity.end("scan")
    assert activity.focusPolicy() == Qt.FocusPolicy.NoFocus


def test_space_selects_a_face_group(qtbot):
    page = FaceGroupsPage(ThumbnailProvider())
    qtbot.addWidget(page)
    cover = db.FaceCrop(1, 1, "model", "hash", 0, None, (0, 0, 1, 1))
    page.set_groups([(db.FaceGroup(1, 3, 3, cover, False), None)])
    tile = page.tiles()[0]
    qtbot.keyClick(tile, Key.Key_Space)
    assert page.selected_ids() == [1]
    assert tile.accessibleName() and tile.name_box.accessibleName()


def test_changing_filters_never_opens_a_stray_window(active, qtbot):
    """A chip rebuilt before its layout had shown it opened as a window and took the focus."""
    window = active
    window.filter_bar.duplicates_action.setChecked(True)
    window.filter_bar.duplicates_action.setChecked(False)
    window.filter_bar.search_box.setText("jpg")
    qtbot.wait(window.filter_bar.DEBOUNCE_MS * 2)
    assert window.isActiveWindow()


def test_filter_popup_focus_returns_to_its_button(active, qtbot):
    button = active.header.filter_button
    button.setFocus()
    button.menu().popup(button.mapToGlobal(button.rect().bottomLeft()))
    qtbot.waitUntil(active.filter_bar._source_button.hasFocus)
    press(qtbot, Key.Key_Escape)
    qtbot.waitUntil(button.hasFocus)
    assert not button.menu().isVisible()


def test_removing_the_last_filter_chip_returns_to_filter(active, qtbot):
    bar = active.filter_bar
    bar.duplicates_action.setChecked(True)
    chip = bar._chips[0][1]
    chip.setFocus()
    assert chip.accessibleName() == "Remove filter: Duplicates"
    press(qtbot, Key.Key_Space)
    assert not bar.duplicates_action.isChecked()
    assert active.header.filter_button.hasFocus()


# --- names, tooltips and the focus ring -----------------------------------------------------


def test_icon_only_buttons_have_a_name_and_a_tooltip(active):
    window = active
    window.toggle_sidebar()  # the strip: every sidebar row is an icon
    window.activity.start("scan", "Scanning", cancel=lambda: None)
    window.grid.select_all()  # builds the action bar
    ids = ("header-icon", "tile-menu", "activity-cancel")
    buttons = [
        b
        for b in window.findChildren(QAbstractButton)
        if not isinstance(b.parentWidget(), QLineEdit)  # Qt's own clear button
        and (
            b.objectName() in ids
            or b.property("overlay")
            or b.property("nav")
            or (isinstance(b, QToolButton) and b.defaultAction() is not None)
        )
    ]
    icon_only = [b for b in buttons if not b.text()]
    assert len(icon_only) > 15
    assert [b for b in icon_only if not (b.accessibleName() and b.toolTip())] == []


def test_the_window_shortcuts_are_in_the_tooltips(window):
    native = QKeySequence.SequenceFormat.NativeText
    assert window.add_action.shortcut().toString(native) in window.sources_page.add_button.toolTip()
    assert window.rescan_action.shortcut().toString(native) in (
        window.sources_page.rescan_all_button.toolTip()
    )
    assert "Ctrl+," in window.sidebar.rows["settings"].toolTip()
    assert "Ctrl+B" in window.sidebar.collapse_row.toolTip()


def primary():
    button = QPushButton("Add")
    button.setProperty("variant", "primary")
    return button


def checked_radio():
    radio = QRadioButton("Dark")
    radio.setChecked(True)
    return radio


def secondary_tool_button():
    button = QToolButton()
    button.setText("Relocate…")
    button.setProperty("variant", "secondary")
    return button


def tab_bar():
    bar = QTabBar()
    bar.addTab("People")
    bar.addTab("Hidden")
    return bar


@pytest.mark.parametrize("mode", [DARK_MODE, LIGHT_MODE])
@pytest.mark.parametrize("make", [primary, checked_radio, secondary_tool_button, tab_bar])
def test_focus_changes_how_a_control_looks(qtbot, qapp, mode, make):
    """The focus ring must not be the colour of what it is drawn on."""
    apply_theme(qapp, mode)
    host = QWidget()
    qtbot.addWidget(host)
    layout = QVBoxLayout(host)
    other, control = QPushButton("Elsewhere"), make()
    layout.addWidget(other)
    layout.addWidget(control)
    host.show()
    host.activateWindow()
    qtbot.waitUntil(host.isActiveWindow)
    other.setFocus()
    before = control.grab().toImage()
    control.setFocus(Qt.FocusReason.TabFocusReason)
    assert control.grab().toImage() != before
