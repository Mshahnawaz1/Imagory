"""The viewer's overlay bar and arrows (fade, hover, zoom, more menu) and the info panel's
two colour contexts (offscreen Qt)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtWidgets import QApplication  # noqa: E402

from imagory import db  # noqa: E402
from imagory.ui import info_panel, theme  # noqa: E402
from tests.ui import test_viewer_browsing as browsing  # noqa: E402

conn, make_viewer = browsing.conn, browsing.make_viewer

pytestmark = pytest.mark.usefixtures("qapp")


def test_the_overlay_fades_after_idle_and_returns_on_input(qtbot, conn, tmp_path):
    viewer, _ = make_viewer(qtbot, conn, tmp_path)
    viewer.move(100, 100)
    viewer.show()
    assert viewer.overlay_shown and not viewer.bar.isHidden()
    assert viewer.edit_button.isVisible()
    viewer._fade_out()  # what the two-second timer does
    qtbot.waitUntil(lambda: viewer.bar.isHidden(), timeout=3000)
    assert not viewer.overlay_shown and viewer.previous_button.isHidden()
    assert viewer.edit_button.isVisible() and viewer.edit_button.accessibleName() == "Edit photo"
    qtbot.keyClick(viewer, Qt.Key.Key_Plus)  # keyboard input wakes it
    assert viewer.overlay_shown and not viewer.bar.isHidden()
    qtbot.waitUntil(lambda: viewer.overlay_opacity == 1.0, timeout=3000)
    viewer._fade_out()
    qtbot.waitUntil(lambda: viewer.bar.isHidden(), timeout=3000)
    move = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(40, 60),
        QPointF(40, 60),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(viewer.canvas, move)  # and so does the mouse
    assert viewer.overlay_shown


def test_the_overlay_waits_two_seconds_and_stays_while_the_menu_is_open(qtbot, conn, tmp_path):
    viewer, _ = make_viewer(qtbot, conn, tmp_path)
    assert viewer._idle.interval() == 2000 and viewer._idle.isActive()
    viewer.more_menu.popup(viewer.more_button.mapToGlobal(viewer.more_button.rect().bottomLeft()))
    viewer._fade_out()
    assert viewer.overlay_shown and viewer._idle.isActive()
    viewer.more_menu.hide()


def test_arrows_move_and_hide_at_the_ends(qtbot, conn, tmp_path):
    viewer, _ = make_viewer(qtbot, conn, tmp_path, count=3)
    assert viewer.previous_button.isHidden() and not viewer.next_button.isHidden()
    viewer.next_button.click()
    assert viewer.row == 1 and not viewer.previous_button.isHidden()
    viewer.next_button.click()
    assert viewer.row == 2 and viewer.next_button.isHidden()
    viewer.previous_button.click()
    assert viewer.row == 1


def test_zoom_buttons_and_label(qtbot, conn, tmp_path):
    viewer, _ = make_viewer(qtbot, conn, tmp_path)
    before = viewer.zoom_label.text()
    viewer.zoom_in_button.click()
    assert viewer.canvas.zoom == 1.25 and viewer.zoom_label.text() != before
    assert viewer.zoom_label.text() == f"{viewer.canvas.scale_percent()}%"
    viewer.zoom_out_button.click()
    assert viewer.canvas.zoom == 1.0 and viewer.zoom_label.text() == before


def test_more_menu_shows_the_photo_in_its_folder(qtbot, conn, tmp_path, monkeypatch):
    viewer, root = make_viewer(qtbot, conn, tmp_path)
    shown = []
    monkeypatch.setattr("imagory.ui.viewer.show_in_explorer", shown.append)
    viewer.reveal_action.trigger()
    assert shown == [root / "p0.jpg"]


def test_info_panel_label_is_muted_and_the_panel_follows_its_context(qtbot):
    info = db.PhotoInfo(1, None, None, None, None, 1, 1, None, None, ())
    grid_panel = info_panel.InfoPanel()
    viewer_panel = info_panel.InfoPanel(on_photo=True)
    for panel in (grid_panel, viewer_panel):
        qtbot.addWidget(panel)
        panel.set_info(info)
    t = theme.tokens()
    assert t.text_muted.lower() in grid_panel.details.text().lower()
    assert t.text_muted.lower() not in viewer_panel.details.text().lower()
    assert grid_panel._colours()[0] == t.text
    assert viewer_panel._colours()[0] == t.photo_overlay_text
    assert QColor(viewer_panel._colours()[1]).lightness() < QColor(t.photo_overlay_text).lightness()
    assert grid_panel.details.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
    assert grid_panel.reveal_button.text() == "Show in folder"
