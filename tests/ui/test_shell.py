"""The window shell (docs/ui-revamp.md §3): sidebar navigation and its icon strip, the page
header, the activity item, and a new home for every action of the old menus and bars."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QToolButton, QWidget  # noqa: E402

from imagory import db, paths, preferences  # noqa: E402
from imagory.ui import main_window as mw  # noqa: E402
from imagory.ui import sidebar as sidebar_module  # noqa: E402
from imagory.ui.activity import Activity  # noqa: E402
from tests.imaging import make_image  # noqa: E402

# The slots the old menus and bars reached; replaced before the window connects to them.
PATCHED = {
    mw.SourceActions: ("add_source_interactive",),
    mw.ScanController: ("rescan",),
    mw.CleanupController: ("open_wizard",),
    mw.MainWindow: ("show_sources", "open_log_folder"),
}


@pytest.fixture
def calls(monkeypatch):
    called: list[str] = []
    for cls, names in PATCHED.items():
        for name in names:
            monkeypatch.setattr(cls, name, lambda *_a, n=name: called.append(n))
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    return called


@pytest.fixture
def window(qtbot, tmp_path, calls):
    src = tmp_path / "pics"
    for i in range(3):
        make_image(src / f"{i}.jpg", (32, 24), taken=f"2020:01:{i + 1:02} 10:00:00")
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    win = mw.MainWindow(root, conn)
    qtbot.addWidget(win)
    win.show()
    win.resize(1280, 800)
    win.source_actions.add_source(src)
    qtbot.waitUntil(lambda: not win.scanning, timeout=60_000)
    qtbot.waitUntil(lambda: win.grid_source.complete, timeout=10_000)
    yield win
    win.close()
    conn.close()


def test_every_window_shortcut_is_listed_in_settings(window):
    listed = {label.text() for label in window.settings_page.findChildren(QLabel)}
    native = QKeySequence.SequenceFormat.NativeText
    wanted = {a.shortcut().toString(native) for a in window.actions() if not a.shortcut().isEmpty()}
    assert wanted and wanted <= listed


def test_the_logo_keeps_its_place_in_the_strip(window, qtbot):
    logo = window.sidebar.findChild(QWidget, "sidebar-logo")
    before = logo.x()
    for width in (150, sidebar_module.STRIP_WIDTH):  # mid-animation, then the strip
        window.sidebar._show_labels(False)
        window.sidebar.setFixedWidth(width)
        QApplication.processEvents()
        assert logo.x() == before
        icons = [
            row.mapTo(window.sidebar, row.rect().topLeft()).x()
            for row in window.sidebar.rows.values()
        ]
        assert len(set(icons)) == 1


def shortcut(action) -> str:
    return action.shortcut().toString(QKeySequence.SequenceFormat.PortableText)


def test_every_old_action_has_a_new_home(window, calls, qtbot):
    """Plan §3, "Where today's actions go", row by row (interim homes until the later pages)."""
    sidebar, header = window.sidebar, window.header
    assert window.menuBar().actions() == [] and window.statusBar().isHidden()

    # File › Add source…: Ctrl+O, and the empty library's button.
    assert window.add_action in window.actions() and shortcut(window.add_action) == "Ctrl+O"
    window.add_action.trigger()
    window.empty.button.click()
    assert calls[-2:] == ["add_source_interactive"] * 2

    # File › Clean up Takeout…: the sidebar's "Clean up Takeout".
    sidebar.rows["cleanup"].click()
    assert calls[-1] == "open_wizard"

    # File › Rescan all uses the platform's Refresh binding.
    assert window.rescan_action in window.actions()
    assert window.rescan_action.shortcut() == QKeySequence(QKeySequence.StandardKey.Refresh)
    window.rescan_action.trigger()
    assert calls[-1] == "rescan"

    # File › Sources…, sidebar "Manage sources…": the sidebar's "Sources".
    sidebar.rows["sources"].click()
    assert calls[-1] == "show_sources"

    # View › Show sidebar: Ctrl+B, and the "Collapse sidebar" row.
    assert shortcut(window.sidebar_action) == "Ctrl+B"
    window.sidebar_action.trigger()
    assert sidebar.collapsed
    sidebar.collapse_row.click()
    assert not sidebar.collapsed

    # View › Only duplicates / Only missing, status-bar size slider: the Photos ⋯ menu.
    sidebar.rows["photos"].click()
    assert sidebar.rows["photos"].isChecked()
    menu = header.more_button.menu()
    assert menu is window.photos_menu and not header.more_button.isHidden()
    # Only duplicates / Only missing moved into the Filter popover.
    form = header.filter_button.menu().actions()[0].defaultWidget()
    show_only = form.findChild(QToolButton, "filter-show-only")
    options = show_only.menu().actions()
    assert [option.text() for option in options] == ["Videos", "Duplicates", "Missing"]
    assert all(option.isCheckable() for option in options)
    by_text = {a.text(): a for a in menu.actions()}
    by_text["Larger thumbnails"].trigger()
    assert window.grid.thumbnail_size == "large"
    by_text["Smaller thumbnails"].trigger()
    by_text["Smaller thumbnails"].trigger()
    assert window.grid.thumbnail_size == "small"
    by_text["Default thumbnails"].trigger()
    assert window.grid.thumbnail_size == "medium"
    assert shortcut(by_text["Select all"]) == "Ctrl+A"
    select_all = header.selection_select_all_button
    assert not select_all.isVisible()
    window.grid.toggle(0)

    # Albums menu: add to album from the action bar and right-click; manage and the list are
    # the Albums page.
    assert window.add_to_album_action in header.selection_actions()
    assert window.add_to_album_action in window.build_grid_menu().actions()
    assert header.clear_button.isVisible()
    assert select_all.isVisible() and select_all.geometry().right() < header.clear_button.x()
    select_all.click()
    assert window.grid.selected_count() == 3
    header.clear_button.click()
    assert window.grid.selected_count() == 0 and not select_all.isVisible()
    qtbot.keyClick(window.grid, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert window.grid.selected_count() == 3
    header.clear_button.click()
    sidebar.rows["albums"].click()
    assert window.pages.currentIndex() == mw.PAGE_ALBUMS
    assert window.albums.new_button.isVisible() and window.albums.new_button.isEnabled()

    # People menu: the People page's ⋯ (the Unnamed groups are a tab of the page).
    sidebar.rows["people"].click()
    assert window.pages.currentIndex() == mw.PAGE_PEOPLE
    assert header.more_button.menu() is window.people_menu
    window.fill_people_menu()
    people = window.people
    assert window.people_menu.actions() == [people.reset_all_action]
    sidebar.rows["photos"].click()
    window.grid.toggle(0)
    assert people.add_action in window.selection_more.menu().actions()
    assert people.remove_action not in window.selection_more.menu().actions()
    window.grid.clear_selection()

    # View › Theme, Help › Face recognition, Open log folder, About: Settings (Ctrl+,).
    assert shortcut(window.settings_action) == "Ctrl+,"
    sidebar.rows["settings"].click()
    assert window.pages.currentIndex() == mw.PAGE_SETTINGS
    assert sidebar.rows["settings"].isChecked()
    page = window.settings_page
    assert set(page.theme_buttons) == {"system", "light", "dark"}
    assert page.font_combo.count() > 1
    for text in ("Open log folder", "Manage sources ›"):
        button = next(b for b in page.findChildren(QWidget) if _text(b) == text)
        button.click()
    assert calls[-2:] == ["open_log_folder", "show_sources"]

    # Status-bar photo count: the page header's count (and the Photos row's).
    sidebar.rows["photos"].click()
    assert header.count.text() == "3 photos"
    assert sidebar.rows["photos"].count.text() == "3"

    # Sidebar sources list: the filter's source control.
    assert [a.data() for a in window.filter_bar._source_menu.actions()] == [
        s.id for s in window.sources
    ]

    # File › Exit: Ctrl+Q and the window's close button.
    assert shortcut(window.quit_action) == "Ctrl+Q"
    window.quit_action.trigger()
    assert not window.isVisible()


def _text(widget) -> str | None:
    return widget.text() if hasattr(widget, "text") else None


def test_selection_turns_the_header_into_the_action_bar(window):
    header = window.header
    assert not header.in_selection_mode()
    window.grid.toggle(0)
    window.grid.click(1, Qt.KeyboardModifier.ShiftModifier)
    assert header.in_selection_mode() and header.selected_label.text() == "2 selected"
    assert header.selection_scope.text() == "All photos, 3 photos"
    header.clear_button.click()
    assert window.grid.selected_count() == 0 and not header.in_selection_mode()


def test_header_follows_the_page(window, qtbot):
    header = window.header
    assert header.title.text() == "All photos" and not header.breadcrumb.isVisible()
    album_id = db.create_album(window.conn, "Trip")
    db.add_photos_to_album(window.conn, album_id, [window.photos[0].photo_id])
    album = next(a for a in db.list_albums(window.conn) if a.id == album_id)
    window.show_album(album)
    qtbot.waitUntil(lambda: window.grid_source.complete)
    assert header.title.text() == "Trip" and header.breadcrumb.text() == "‹ Albums"
    assert window.sidebar.rows["albums"].isChecked()
    window.filter_bar.set_filter(db.PhotoFilter(text="nothing-like-this"))
    qtbot.waitUntil(lambda: window.grid_source.complete)
    assert header.count.text() == "0 of 1 photos"
    header.breadcrumb.click()
    qtbot.waitUntil(lambda: window.grid_source.complete)
    assert window.album is None and header.title.text() == "Albums"
    window.sidebar.rows["photos"].click()
    window.filter_bar.clear()
    qtbot.waitUntil(lambda: window.grid_source.complete)
    window.open_viewer(0)
    assert header.isVisible()
    window.show_settings()
    assert window.viewer.isVisible()
    window.viewer.close()
    assert header.title.text() == "Settings"


def test_collapsing_moves_nothing_vertically(window, qtbot):
    sidebar = window.sidebar
    rows = [*sidebar.rows.values(), sidebar.collapse_row]
    before = [row.mapTo(sidebar, row.rect().topLeft()) for row in rows]
    window.sidebar_action.trigger()
    qtbot.waitUntil(lambda: sidebar.width() == sidebar_module.STRIP_WIDTH)
    qtbot.wait(50)  # the layout follows the last width
    after = [row.mapTo(sidebar, row.rect().topLeft()) for row in rows]
    assert [p.y() for p in after] == [p.y() for p in before]
    assert [p.x() for p in after] == [p.x() for p in before]
    assert all(row.text() == "" for row in rows)  # labels give way to tooltips
    assert sidebar.rows["photos"].toolTip() == "Photos"
    assert sidebar.rows["settings"].toolTip() == "Settings (Ctrl+,)"
    assert sidebar.collapse_row.toolTip() == "Expand sidebar (Ctrl+B)"
    assert preferences.load().sidebar_collapsed
    window.sidebar_action.trigger()
    qtbot.waitUntil(lambda: sidebar.width() == sidebar_module.WIDTH)
    assert sidebar.rows["photos"].text() == "Photos"
    assert not preferences.load().sidebar_collapsed


def test_a_narrow_window_shows_the_strip_without_saving_it(window, qtbot):
    sidebar = window.sidebar
    window.resize(1024, 720)
    qtbot.waitUntil(lambda: sidebar.width() == sidebar_module.STRIP_WIDTH)
    assert not preferences.load().sidebar_collapsed
    window.sidebar_action.trigger()  # Ctrl+B still opens it for now
    assert not sidebar.collapsed and not preferences.load().sidebar_collapsed
    window.resize(1280, 800)
    window.resize(1024, 720)
    assert sidebar.collapsed
    window.resize(1280, 800)
    assert not sidebar.collapsed


def test_the_scan_shows_in_the_activity_item(window, qtbot, tmp_path):
    activity = window.activity
    assert not activity.running("scan") and activity.result_button.isVisible()
    make_image(tmp_path / "more" / "x.jpg", (32, 24))
    window.source_actions.add_source(tmp_path / "more")
    assert activity.running("scan") and activity.isVisible()
    assert activity.label.text() == "Scanning"
    assert activity.context.text() == "more" and activity.context.isVisible()
    assert not activity.cancel_button.isHidden()
    qtbot.waitUntil(lambda: not window.scanning, timeout=60_000)
    assert not activity.running("scan") and activity.result_button.isVisible()


def test_cleanup_cancel_from_the_activity_item_asks_first(window, monkeypatch):
    cancelled = []
    monkeypatch.setattr(window.cleanup, "cancel", lambda: cancelled.append(True))
    answers = iter((QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: next(answers))
    window.cleanup._cancel_from_activity()
    assert cancelled == []
    window.cleanup._cancel_from_activity()
    assert cancelled == [True]


def test_collapsed_activity_menu_reaches_other_jobs_and_results(qtbot):
    activity = Activity()
    qtbot.addWidget(activity)
    opened = []
    activity.start("scan", "Scan Phone", summary=lambda: opened.append("scan"))
    activity.start("copy", "Copy Takeout", summary=lambda: opened.append("copy"))
    activity.show_result(
        "View restore results", "2 files restored", lambda: opened.append("restore"), job="trash"
    )
    activity.set_collapsed(True)
    activity.show()
    qtbot.keyClick(activity, Qt.Key.Key_Return)
    menu = QApplication.activePopupWidget()
    assert menu is not None
    by_text = {action.text(): action for action in menu.actions()}
    by_text["Scan Phone"].trigger()
    by_text["View restore results"].trigger()
    menu.hide()
    assert opened == ["scan", "restore"]
    assert activity.label.text() == "Scan Phone"
    assert activity.running("copy")


def test_activity_item(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    activity = Activity(parent)
    parent.show()
    cancelled, opened = [], []
    activity.start(
        "scan",
        "Scanning",
        "Looking for photos…",
        cancel=lambda: cancelled.append(1),
        summary=lambda: opened.append(1),
    )
    assert activity.isVisible() and activity.bar.maximum() == 0  # busy until progress
    assert activity.toolTip() == "Looking for photos…"
    activity.update("scan", 42, 100, detail="Processing 42 of 100")
    assert activity.percent.text() == "42%" and activity.bar.value() == 42
    activity.cancel_button.click()
    assert cancelled == [1]
    qtbot.mouseClick(activity, Qt.MouseButton.LeftButton)
    assert opened == [1]

    activity.start("faces", "Finding faces")  # started last, so it shows; no ✕
    assert activity.label.text() == "Finding faces" and activity.cancel_button.isHidden()
    activity.end("faces")
    assert activity.label.text() == "Scanning"

    height = activity.height()
    activity.set_collapsed(True)  # the strip: the spinner and the bar only
    assert activity.label.isHidden() and activity.percent.isHidden()
    assert not activity.bar.isHidden() and not activity.spinner.isHidden()
    assert activity.height() == height
    activity.set_collapsed(False)

    activity.end("scan")
    assert activity.isHidden()
    activity.show_message("Scan finished.")
    assert activity.isVisible() and activity.message() == "Scan finished."
    assert activity.bar.isHidden()
