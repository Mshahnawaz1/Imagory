"""The main window: the sidebar, the page header, the pages (grid, viewer, People, Settings),
albums, and the window-level shortcuts. There is no menu bar, toolbar or status bar
(docs/ui-revamp.md §3).

Sources, scanning, Takeout cleanup, people editing, face runs and the face groups are run by
the controllers in this package (:mod:`.source_actions`, :mod:`.scan`, :mod:`.cleanup`,
:mod:`.people`, :mod:`.faces`, :mod:`.face_groups`), reached as ``window.source_actions``,
``window.scan``, ``window.cleanup``, ``window.people``, ``window.faces`` and
``window.face_groups``.
"""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QUrl, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QDesktopServices,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from imagory import __version__, db, paths, preferences, thumbs
from imagory.ui.activity import Activity
from imagory.ui.albums import AddToAlbumDialog, AlbumsDialog
from imagory.ui.faces_dialog import FacesDialog
from imagory.ui.filter_bar import FilterBar
from imagory.ui.grid import PhotoDataSource, PhotoThumbnails, view_queries
from imagory.ui.icons import app_icon
from imagory.ui.main_window.cleanup import CleanupController
from imagory.ui.main_window.face_groups import FaceGroupsController
from imagory.ui.main_window.faces import FacesController
from imagory.ui.main_window.people import PeopleController
from imagory.ui.main_window.scan import ScanController
from imagory.ui.main_window.source_actions import SourceActions
from imagory.ui.page_header import PageHeader
from imagory.ui.people_page import PeoplePage, PersonBar
from imagory.ui.photo_grid import PhotoGrid
from imagory.ui.sidebar import Sidebar
from imagory.ui.sources_dialog import SourcesDialog
from imagory.ui.theme import (
    DARK_MODE,
    LIGHT_MODE,
    SYSTEM,
    apply_theme,
    load_mode,
    save_mode,
)
from imagory.ui.viewer import PhotoViewer

PAGE_EMPTY, PAGE_GRID, PAGE_VIEWER, PAGE_PEOPLE, PAGE_GROUPS, PAGE_SETTINGS = range(6)
THUMBNAIL_LEVELS = ("small", "medium", "large")
DEFAULT_THUMBNAILS = "medium"
NARROW_WIDTH = 1100  # below this window width the sidebar becomes the icon strip


class EmptyPage(QWidget):
    def __init__(self, on_choose, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.addStretch(1)
        logo = QLabel(self)
        logo.setPixmap(app_icon().pixmap(72, 72))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = QLabel("<h2>Welcome to Imagory</h2>", self)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text = QLabel(
            "Add a folder of photos, or an extracted Google Takeout export, to browse.",
            self,
        )
        text.setWordWrap(True)
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.button = QPushButton("Add a photo folder…", self)
        self.button.setDefault(True)
        self.button.clicked.connect(on_choose)
        promise = QLabel(
            "Imagory only reads your photos. It never changes, moves, or deletes them, "
            "and nothing leaves this computer.",
            self,
        )
        promise.setWordWrap(True)
        promise.setAlignment(Qt.AlignmentFlag.AlignCenter)
        promise.setStyleSheet("color: palette(placeholder-text);")
        layout.addWidget(logo)
        layout.addWidget(title)
        layout.addWidget(text)
        layout.addSpacing(12)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(24)
        layout.addWidget(promise)
        layout.addStretch(2)


class MainWindow(QMainWindow):
    sources_changed = Signal()
    scan_state_changed = Signal()

    def __init__(self, library_root: Path, conn: sqlite3.Connection) -> None:
        super().__init__()
        self.library_root = library_root
        self.db_file = paths.db_path(library_root)
        self.thumbs_root = paths.thumbs_dir(library_root)
        self.conn = conn
        self.sources: list[db.Source] = []
        # Shared with the grid loader and the viewer, so it is only ever updated in place.
        self.sources_by_id: dict[int, db.Source] = {}
        self._load_sources()
        # The work the window starts: managing sources, scanning, Takeout cleanup, people
        # edits and face runs.
        self.source_actions = SourceActions(self)
        self.scan = ScanController(self)
        self.cleanup = CleanupController(self)
        self.people = PeopleController(self)
        self.faces = FacesController(self)
        self.face_groups = FaceGroupsController(self)
        self._anchor_id: int | None = None  # photo to keep in view across a grid reload
        self.closing = False
        self.album: db.Album | None = None  # the album being shown, if any

        self.setWindowTitle("Imagory")
        self.resize(1200, 800)

        # The grid reads the database through these two; it never touches it itself.
        self.grid_source = PhotoDataSource(conn, self.db_file, parent=self)
        self.grid_source.completed.connect(self._on_rest_of_grid)
        self.thumbnails = PhotoThumbnails(
            self.thumbs_root,
            self.sources_by_id,
            device_pixel_ratio=self.devicePixelRatioF(),
            parent=self,
        )
        self.grid = PhotoGrid(self)
        self.grid.set_provider(self.thumbnails)
        self.grid.set_data_source(self.grid_source)
        self.grid.activated.connect(self.open_viewer)
        self.grid.selection_changed.connect(self.show_photo_count)
        self.grid.selection_changed.connect(self._update_album_actions)
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._show_grid_menu)
        self.viewer = PhotoViewer(self)
        self.viewer.set_connection(self.conn)
        self.viewer.closed.connect(self.close_viewer)
        self.viewer.photoShown.connect(self.face_groups.show_viewer_faces)
        self.viewer.faceClicked.connect(self.face_groups.show_face_menu)
        self.empty = EmptyPage(self.source_actions.add_source_interactive, self)
        # Covers are cropped from full-size thumbnails, so they stay sharp on large tiles.
        self.people_thumbnails = PhotoThumbnails(
            self.thumbs_root,
            self.sources_by_id,
            device_pixel_ratio=self.devicePixelRatioF(),
            icon_size=thumbs.THUMB_SIZE,
            cache_items=200,
            parent=self,
        )
        self.people_page = PeoplePage(
            self.people_thumbnails, self, face_crops=self.face_groups.crops
        )
        self.people_page.personRequested.connect(self.show_person)
        self.people_page.menuRequested.connect(self._show_person_menu)
        self.person_bar = PersonBar(self.people_thumbnails, self, face_crops=self.face_groups.crops)
        self.person_bar.backRequested.connect(self.show_people_page)
        self.person_bar.setVisible(False)

        self.settings_page = self._build_settings_placeholder()

        self.pages = QStackedWidget(self)
        self.pages.addWidget(self.empty)
        self.pages.addWidget(self.grid)
        self.pages.addWidget(self.viewer)
        self.pages.addWidget(self.people_page)
        self.pages.addWidget(self.face_groups.page)
        self.pages.addWidget(self.settings_page)

        self.filter_bar = FilterBar(
            self,
            sources=lambda: [(s.id, s.label) for s in self.sources],
            folders=lambda source_id: db.folder_paths(self.conn, source_id),
            people=lambda: [(p.id, p.name, p.photo_count) for p in db.list_people(self.conn)],
        )
        self.filter_bar.filterChanged.connect(self._on_filter_changed)
        self.activity = Activity(self)
        self.sidebar = Sidebar(self.activity, self)
        self.sidebar.pageRequested.connect(self._on_page_requested)
        self.sidebar.collapseRequested.connect(self.toggle_sidebar)
        self.sources_changed.connect(self.refresh_sidebar)
        self.header = PageHeader(self)
        # Until the Filter popover, the filter controls sit in the header's search slot.
        self.header.set_search_widget(self.filter_bar.toolbar_slot)
        self.header.installEventFilter(self)  # its width decides where the filters fit
        self.header.breadcrumbClicked.connect(self._on_breadcrumb)
        self.header.selectionCleared.connect(self.grid.clear_selection)
        central = QWidget(self)
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self.sidebar)
        content = QWidget(central)
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.header)
        column.addWidget(self.filter_bar)
        column.addWidget(self.person_bar)
        column.addWidget(self.face_groups.strip)
        column.addWidget(self.pages, 1)
        outer.addWidget(content, 1)
        self.setCentralWidget(central)

        self._counts: dict[db.PhotoFilter, int] = {}  # photos per view, until the next reload
        self.groups_available = False  # there are unnamed face groups to show
        self._narrow = False  # the window is narrower than NARROW_WIDTH
        self._build_actions()
        self.sidebar.set_collapsed(preferences.load().sidebar_collapsed, animate=False)
        self.refresh_sidebar()
        self.reload_grid()

    # --- construction -------------------------------------------------------------------

    def _build_actions(self) -> None:
        """The window-level shortcuts, and the actions the pages' menus share."""
        self.add_action = self._window_action(
            "Add source…", QKeySequence.StandardKey.Open, self.source_actions.add_source_interactive
        )
        self.add_action.setToolTip("Add a photo folder or an extracted Google Takeout export")
        self.rescan_action = self._window_action(
            "Rescan all", QKeySequence.StandardKey.Refresh, self.scan.rescan
        )
        self.settings_action = self._window_action("Settings", "Ctrl+,", self.show_settings)
        self.quit_action = self._window_action("Quit", "Ctrl+Q", self.close)
        self.sidebar_action = self._window_action("Collapse sidebar", "Ctrl+B", self.toggle_sidebar)
        self.cleanup_action = QAction("Clean up Takeout…", self)
        self.cleanup_action.triggered.connect(self.cleanup.open_wizard)
        self.add_to_album_action = QAction("Add to album…", self)
        self.add_to_album_action.setToolTip("Add the selected photos to an album")
        self.add_to_album_action.triggered.connect(self.add_selection_to_album)
        self.remove_from_album_action = QAction("Remove from album", self)
        self.remove_from_album_action.setToolTip(
            "Take the selected photos out of this album (the photos stay)"
        )
        self.remove_from_album_action.triggered.connect(self.remove_selection_from_album)
        self.manage_albums_action = QAction("Manage albums…", self)
        self.manage_albums_action.triggered.connect(self.show_albums)
        self.all_photos_action = QAction("All photos", self)
        self.all_photos_action.triggered.connect(lambda: self.show_album(None))
        self.groups_action = QAction("Unnamed groups", self)
        self.groups_action.setToolTip("Faces that have no name yet, as groups")
        self.groups_action.triggered.connect(self.show_face_groups_page)

        # Select all works where the grid has focus; the search box keeps its own Ctrl+A.
        self.select_all_action = QAction("Select all", self)
        self.select_all_action.setShortcut(QKeySequence.StandardKey.SelectAll)
        self.select_all_action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self.select_all_action.triggered.connect(self.grid.select_all)
        self.grid.addAction(self.select_all_action)
        self.photos_menu = QMenu(self)
        self.photos_menu.addAction("Larger thumbnails", lambda: self.step_thumbnails(1))
        self.photos_menu.addAction("Smaller thumbnails", lambda: self.step_thumbnails(-1))
        self.photos_menu.addAction(
            "Default thumbnails", lambda: self.grid.set_thumbnail_size(DEFAULT_THUMBNAILS)
        )
        self.photos_menu.addSeparator()
        self.photos_menu.addAction(self.select_all_action)
        self.photos_menu.addSeparator()
        self.photos_menu.addAction(self.filter_bar.duplicates_action)
        self.photos_menu.addAction(self.filter_bar.missing_action)

        self.people_menu = QMenu(self)
        self.people_menu.aboutToShow.connect(self.fill_people_menu)
        self.fill_people_menu()
        self.albums_menu = QMenu(self)
        self.albums_menu.aboutToShow.connect(self.fill_albums_menu)
        self.fill_albums_menu()

    def _window_action(self, text: str, shortcut, slot) -> QAction:
        """An action that works anywhere in the window by its shortcut."""
        action = QAction(text, self)
        action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(slot)
        self.addAction(action)
        return action

    def _build_settings_placeholder(self) -> QWidget:
        """A stand-in for the Settings page until ``ui/settings_page.py`` replaces it: the
        theme, face recognition, the log folder and About."""
        page = QWidget(self)
        column = QVBoxLayout(page)
        column.setContentsMargins(24, 16, 24, 24)
        self.theme_group = QActionGroup(self)
        self.theme_actions: dict[str, QAction] = {}
        saved_mode = load_mode(self.conn)
        row = QHBoxLayout()
        row.addWidget(QLabel("Theme", page))
        for mode, label in ((SYSTEM, "System"), (LIGHT_MODE, "Light"), (DARK_MODE, "Dark")):
            action = QAction(label, self)
            action.setCheckable(True)
            action.setChecked(mode == saved_mode)
            action.triggered.connect(lambda _checked=False, m=mode: self.set_theme(m))
            self.theme_group.addAction(action)
            self.theme_actions[mode] = action
            button = QToolButton(page)
            button.setDefaultAction(action)
            row.addWidget(button)
        row.addStretch(1)
        column.addLayout(row)
        self.faces_action = QAction("Face recognition…", self)
        self.faces_action.triggered.connect(self.show_faces)
        for text, slot in (
            ("Face recognition…", self.faces_action.trigger),
            ("Open log folder", self.open_log_folder),
            ("About Imagory", self.show_about),
        ):
            button = QPushButton(text, page)
            button.clicked.connect(slot)
            column.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        column.addStretch(1)
        return page

    def set_theme(self, mode: str) -> None:
        """Apply a theme mode to the whole app now and remember it."""
        save_mode(mode)
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, mode)

    # --- window and sidebar -------------------------------------------------------------

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        narrow = self.width() < NARROW_WIDTH
        if narrow != self._narrow:
            self._narrow = narrow
            self.sidebar.set_collapsed(narrow or preferences.load().sidebar_collapsed)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.header and event.type() == QEvent.Type.Resize:
            self._fit_filters()
        return super().eventFilter(watched, event)

    def _fit_filters(self) -> None:
        """Keep the filter controls in the header while they fit, else in a row under it."""
        self.filter_bar.fit(self.header.search_width())
        self._update_search_slot()

    def _update_search_slot(self) -> None:
        in_grid = bool(self.sources) and self.pages.currentIndex() == PAGE_GRID
        self.filter_bar.toolbar_slot.setVisible(in_grid and self.filter_bar.in_toolbar())

    def toggle_sidebar(self) -> None:
        """Ctrl+B: the icon strip or the labelled sidebar. The choice is remembered, except
        in a narrow window, where the strip comes back once the window is resized."""
        collapsed = not self.sidebar.collapsed
        self.sidebar.set_collapsed(collapsed)
        if not self._narrow:
            preferences.save(replace(preferences.load(), sidebar_collapsed=collapsed))

    def _on_page_requested(self, key: str) -> None:
        if key == "photos":
            self._sidebar_all_photos()
        elif key == "people":
            self.show_people_page()
        elif key == "albums":  # until the Albums page: the albums menu, beside the row
            row = self.sidebar.rows["albums"]
            self.albums_menu.popup(row.mapToGlobal(QPoint(row.width(), 0)))
        elif key == "sources":
            self.show_sources()
        elif key == "cleanup":
            self.cleanup_action.trigger()
        elif key == "settings":
            self.show_settings()

    def show_settings(self) -> None:
        if self.pages.currentIndex() == PAGE_VIEWER:
            self.close_viewer(-1)
        self.pages.setCurrentIndex(PAGE_SETTINGS)
        self._update_bars()

    def show_message(self, text: str) -> None:
        """A short note in the sidebar footer, such as the result of an edit."""
        self.activity.show_message(text)

    def _on_breadcrumb(self) -> None:
        """‹ People from a person or the Unnamed groups, ‹ All photos from an album."""
        if self.album is not None and self.pages.currentIndex() == PAGE_GRID:
            self.show_album(None)
        else:
            self.show_people_page()

    def step_thumbnails(self, step: int) -> None:
        """Larger (1) or smaller (-1) thumbnails, as far as the sizes go."""
        index = THUMBNAIL_LEVELS.index(self.grid.thumbnail_size) + step
        self.grid.set_thumbnail_size(
            THUMBNAIL_LEVELS[max(0, min(index, len(THUMBNAIL_LEVELS) - 1))]
        )

    # --- grid ---------------------------------------------------------------------------

    @property
    def photos(self) -> list[db.GridPhoto]:
        """The grid's loaded photos, in grid order."""
        return self.grid_source.photos

    def current_filter(self) -> db.PhotoFilter:
        """What the grid shows: the filter bar's filter, within the album if one is open."""
        return replace(self.filter_bar.filter(), album_id=self.album.id if self.album else None)

    def _apply_view(self) -> None:
        """Point the grid at the current filter and album, and show it from the top."""
        rows, counts, accepts = view_queries(self.current_filter())
        self.grid_source.rows_query = rows
        self.grid_source.counts_query = counts
        self.grid_source.accepts = accepts
        self.reload_grid(keep_position=False)

    def _on_filter_changed(self, _f: db.PhotoFilter) -> None:
        if self.pages.currentIndex() == PAGE_VIEWER:
            self.close_viewer(-1)
        self._apply_view()

    def reload_grid(self, keep_position: bool = True) -> None:
        """Show the library straight from the database. Never starts a scan.

        The first screen is queried directly; the rest loads on a background thread.
        The open photo, or the photo at the top left of the grid, stays in view.
        """
        self._anchor_id = self._current_anchor() if keep_position else None
        scroll_y = self.grid.scroll_y() if keep_position else 0
        self._counts.clear()
        if not self.sources:
            self.grid_source.clear()
            self.grid.set_data_source(self.grid_source)
            if self.pages.currentIndex() != PAGE_SETTINGS:
                self.pages.setCurrentIndex(PAGE_EMPTY)
            self._update_bars()  # also the counts
            self.update_actions()
            return
        self.grid_source.load()
        self.grid.set_data_source(self.grid_source)
        if not self._restore_anchor():
            # Until the anchor's row arrives, stay where the grid was rather than jump up.
            self.grid.verticalScrollBar().setValue(scroll_y)
        if self.grid_source.complete:
            self._anchor_id = None  # everything is loaded: a photo not found is gone
        self.update_empty_text()
        if self.pages.currentIndex() not in (PAGE_VIEWER, PAGE_PEOPLE, PAGE_GROUPS, PAGE_SETTINGS):
            self.pages.setCurrentIndex(PAGE_GRID)
        self._update_bars()  # also the counts
        self.update_actions()

    def _update_bars(self) -> None:
        """Fit the sidebar, the header and the bars under it to the page shown."""
        page = self.pages.currentIndex()
        in_grid = bool(self.sources) and page == PAGE_GRID
        self.filter_bar.set_shown(in_grid)
        self._update_search_slot()
        self._sync_sidebar_selection()
        person = self.people.shown_person() if in_grid else None
        self.person_bar.setVisible(person is not None)
        if person is not None:
            actions = self.people.person_actions(person)
            cover = self.people.cover(person.id)
            self.person_bar.set_person(person, cover, actions)
        self.face_groups.refresh_strip()
        self._update_header()

    def _update_header(self) -> None:
        """The header's title, count, breadcrumb and ⋯ menu for the page shown."""
        page = self.pages.currentIndex()
        header = self.header
        header.setVisible(page != PAGE_VIEWER)  # the viewer has its own bar
        if page == PAGE_PEOPLE:
            count = len(self.people_page.shown.tiles)
            header.set_title("People", f"{count:,} {'person' if count == 1 else 'people'}")
            header.set_menu(self.people_menu)
        elif page == PAGE_GROUPS:
            header.set_title("Unnamed groups", breadcrumb="People")
            header.set_menu(None)
        elif page == PAGE_SETTINGS:
            header.set_title("Settings")
            header.set_menu(None)
        elif page == PAGE_EMPTY:
            header.set_title("All photos")
            header.set_menu(None)
        else:
            person = self.people.shown_person()
            if self.album is not None:
                header.set_title(self.album.name, breadcrumb="All photos")
            elif person is not None:
                header.set_title(person.name, breadcrumb="People")
            else:
                header.set_title("All photos")
            header.set_menu(self.photos_menu)
            selection = [self.add_to_album_action, self.people.add_action]
            if self.album is not None:
                selection.insert(1, self.remove_from_album_action)
            if person is not None:
                selection.append(self.people.remove_action)
            if selection != header.selection_actions():
                header.set_selection_actions(selection)
        self.show_photo_count()

    def _on_rest_of_grid(self, positions: list[int]) -> None:
        if self.closing:
            return
        self._rebind_viewer(positions)
        self.grid.items_inserted(positions)  # the counts may have changed too
        self._restore_anchor()
        self._anchor_id = None  # the whole grid is loaded: a photo not found is gone
        self.show_photo_count()

    def _current_anchor(self) -> int | None:
        """The open photo, or the photo at the top left of the grid."""
        if self.pages.currentIndex() == PAGE_VIEWER:
            return self.viewer.current_photo_id()
        if self.pages.currentIndex() != PAGE_GRID or self.grid.scroll_y() == 0:
            return None  # at the top already: stay there
        first, end = self.grid.visible_range()
        photo = self.grid_source.item(first) if first < end else None
        return photo.photo_id if photo is not None else None

    def _restore_anchor(self) -> bool:
        """Bring the anchor photo back into view; False while it is not loaded yet."""
        if self._anchor_id is None:
            return True
        index = self.grid_source.index_of(self._anchor_id)
        if index is None:
            return False  # not loaded yet (or gone)
        self._anchor_id = None
        if self.pages.currentIndex() == PAGE_VIEWER:
            self.viewer.rebind(self.photos, index)
            self.grid.set_current_index(index)
        else:
            self.grid.scroll_to(index, at_top=True)
        return True

    def _rebind_viewer(self, positions: list[int] | None = None) -> None:
        """Keep the viewer on its photo after photos were inserted at ``positions``
        (ascending indexes after the insertion) or appended."""
        if self.pages.currentIndex() != PAGE_VIEWER or self.viewer.photos is not self.photos:
            return
        row = self.viewer.row
        if row < 0:
            return
        for position in positions or ():
            if position <= row:
                row += 1
        self.viewer.rebind(self.photos, row)  # also refreshes "n of total"

    def _on_scan_added(self, photos: list) -> None:
        if self.closing:
            return
        positions = self.grid_source.insert(photos)
        self.grid.items_inserted(positions)
        if positions:
            self._rebind_viewer(positions)

    def update_empty_text(self) -> None:
        if self.scanning:
            text = "Looking for photos…"
        elif self.album is not None:
            text = "This album has no photos to show. Select photos and use Add to album."
        elif not self.current_filter().is_empty:
            text = "No photos match the filter."
        else:
            text = "No photos to show. Add photos to your folders, then use Rescan all."
        self.grid.set_empty_text(text)

    def show_photo_count(self) -> None:
        """The header's count (or "n selected" while photos are selected) and the sidebar's
        Photos count. Kept as they are during a scan; the scan's end brings them up to date."""
        page = self.pages.currentIndex()
        in_grid = bool(self.sources) and page == PAGE_GRID
        selected = self.grid.selected_count() if in_grid else 0
        self.header.set_selection(selected)
        if self.scanning:
            return
        if not self.sources:
            self.sidebar.set_photo_count(None)
            return
        self.sidebar.set_photo_count(self._count_of(db.PhotoFilter()))
        if page not in (PAGE_GRID, PAGE_VIEWER):
            return
        photos = self.grid_source.count()
        text = f"{photos:,} photo{'s' if photos != 1 else ''}"
        f = self.current_filter()
        scope = db.PhotoFilter(album_id=f.album_id, person_id=f.person_id)
        if f != scope:  # filtered within the page: "6 of 10 photos"
            text = f"{photos:,} of {self._count_of(scope):,} photos"
        self.header.set_count(text)

    def _count_of(self, view: db.PhotoFilter) -> int:
        """How many photos ``view`` shows, counted once per grid reload."""
        if view == self.current_filter():
            self._counts[view] = self.grid_source.count()
        if view not in self._counts:
            rows = (
                db.month_counts(self.conn)
                if view.is_empty
                else db.filtered_month_counts(self.conn, view)
            )
            self._counts[view] = sum(n for _, n in rows)
        return self._counts[view]

    # --- albums -------------------------------------------------------------------------

    def fill_albums_menu(self) -> None:
        menu = self.albums_menu
        menu.clear()
        menu.addAction(self.manage_albums_action)
        menu.addAction(self.add_to_album_action)
        menu.addAction(self.remove_from_album_action)
        menu.addSeparator()
        menu.addAction(self.all_photos_action)
        for album in db.list_albums(self.conn):
            action = menu.addAction(f"{album.name}  ({album.photo_count:,})")
            action.setCheckable(True)
            action.setChecked(self.album is not None and self.album.id == album.id)
            action.triggered.connect(lambda _checked=False, a=album: self.show_album(a))

    def fill_people_menu(self) -> None:
        """The People page's ⋯: the old People menu, and the Unnamed groups page."""
        self.people.fill_menu(self.people_menu)
        self.people_menu.addAction(self.groups_action)

    def set_groups_available(self, available: bool) -> None:
        """Whether there are unnamed face groups, so the Unnamed groups page has something."""
        self.groups_available = available
        self.groups_action.setEnabled(available and not self.scanning)

    def refresh_sidebar(self) -> None:
        """Catch up with edits to people, albums and sources: the person filter, the People
        page, the face groups, the counts and the sidebar highlight."""
        people = db.list_people(self.conn)
        self.filter_bar.set_people([(p.id, p.name, p.photo_count) for p in people])
        if self.pages.currentIndex() == PAGE_PEOPLE:
            self.people_page.set_people(self.people.with_covers())
        self.face_groups.refresh()
        self._sync_sidebar_selection()
        self._update_header()

    def _sync_sidebar_selection(self) -> None:
        page = self.pages.currentIndex()
        if page in (PAGE_PEOPLE, PAGE_GROUPS):
            self.sidebar.set_current("people")
        elif page == PAGE_SETTINGS:
            self.sidebar.set_current("settings")
        elif self.album is not None:
            self.sidebar.set_current("albums")
        elif self.filter_bar.filter().person_id is not None:
            self.sidebar.set_current("people")
        else:
            self.sidebar.set_current("photos")

    def _sidebar_all_photos(self) -> None:
        self.filter_bar.clear()
        self.show_album(None)

    def show_people_page(self) -> None:
        """Every person as a tile. Locked during scans, like the People section."""
        if self.scanning or not self.sources:
            return
        self.people_page.set_people(self.people.with_covers())
        self.pages.setCurrentIndex(PAGE_PEOPLE)
        self._update_bars()

    def show_face_groups_page(self) -> None:
        """The faces that have no name yet, as groups. Locked during scans."""
        if self.scanning or not self.sources:
            return
        self.face_groups.show_page()
        self.pages.setCurrentIndex(PAGE_GROUPS)
        self._update_bars()

    def show_person(self, person_id: int) -> None:
        """Show one person's photos. Like an album, it combines with the other filters."""
        if self.scanning:
            return
        if self.pages.currentIndex() in (PAGE_PEOPLE, PAGE_GROUPS, PAGE_SETTINGS):
            self.pages.setCurrentIndex(PAGE_GRID)
        self.filter_bar.set_filter(replace(self.filter_bar.filter(), person_id=person_id))
        self._update_bars()

    def _show_person_menu(self, person_id: int, pos) -> None:
        menu = self.people.person_menu(person_id)
        menu.exec(pos)
        menu.deleteLater()

    def show_album(self, album: db.Album | None) -> None:
        """Show one album in the grid, or all photos with ``None``. The filters still apply."""
        self.album = album
        if self.pages.currentIndex() == PAGE_VIEWER:
            self.close_viewer(-1)
        elif self.pages.currentIndex() in (PAGE_PEOPLE, PAGE_GROUPS, PAGE_SETTINGS):
            self.pages.setCurrentIndex(PAGE_GRID)
        self._apply_view()

    def show_albums(self) -> None:
        if self.busy:
            return
        dialog = AlbumsDialog(self.conn, self)
        dialog.exec()
        dialog.deleteLater()
        self.sync_current_album()
        self.refresh_sidebar()

    def sync_current_album(self) -> None:
        """Catch up with the album being shown after it may have been renamed or deleted."""
        if self.album is None:
            return
        current = next((a for a in db.list_albums(self.conn) if a.id == self.album.id), None)
        if current is None:
            self.show_album(None)
        elif current != self.album:
            self.album = current
            self._update_bars()

    def selected_photo_ids(self) -> list[int]:
        ids = (self.grid_source.item(i) for i in self.grid.selected_indexes())
        return [p.photo_id for p in ids if p is not None]

    def add_selection_to_album(self) -> None:
        ids = self.selected_photo_ids()
        if self.busy or not ids:
            return
        dialog = AddToAlbumDialog(self.conn, ids, self)
        dialog.exec()
        dialog.deleteLater()
        self.refresh_sidebar()

    def remove_selection_from_album(self) -> None:
        ids = self.selected_photo_ids()
        if self.busy or self.album is None or not ids:
            return
        db.remove_photos_from_album(self.conn, self.album.id, ids)
        self.album = next((a for a in db.list_albums(self.conn) if a.id == self.album.id), None)
        self.refresh_sidebar()
        self.reload_grid()

    def _update_album_actions(self) -> None:
        idle = not self.busy
        has_selection = idle and self.grid.selected_count() > 0
        self.add_to_album_action.setEnabled(has_selection)
        self.remove_from_album_action.setEnabled(has_selection and self.album is not None)
        self.manage_albums_action.setEnabled(idle)
        self.people.update_actions()

    def build_grid_menu(self, index: int | None = None) -> QMenu:
        """The right-click menu of the grid for the current selection."""
        menu = QMenu(self)
        if index is not None:
            menu.addAction("Open in viewer").triggered.connect(lambda: self.open_viewer(index))
            menu.addSeparator()
        menu.addAction(self.add_to_album_action)
        if self.album is not None:
            menu.addAction(self.remove_from_album_action)
        menu.addAction(self.people.add_action)
        if self.people.shown_person() is not None:
            menu.addAction(self.people.remove_action)
        return menu

    def _show_grid_menu(self, pos) -> None:
        index = self.grid.index_at(pos)
        if index is None:
            return
        if not self.grid.is_selected(index):
            self.grid.click(index, Qt.KeyboardModifier.NoModifier)
        menu = self.build_grid_menu(index)
        menu.exec(self.grid.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def open_viewer(self, index: int) -> None:
        if not 0 <= index < len(self.photos):
            return  # not loaded yet
        self.pages.setCurrentIndex(PAGE_VIEWER)
        self._update_bars()
        self.viewer.show_photo(self.photos, self.sources_by_id, index)

    def close_viewer(self, index: int) -> None:
        self.pages.setCurrentIndex(PAGE_GRID)
        self._update_bars()
        self.grid.set_current_index(index)
        self.grid.setFocus()

    def refresh_viewer(self) -> None:
        """Redraw the open photo's details, e.g. after its source was renamed."""
        if self.pages.currentIndex() == PAGE_VIEWER and self.viewer.photos:
            self.viewer.rebind(self.viewer.photos, self.viewer.row)

    # --- sources ------------------------------------------------------------------------

    def _load_sources(self) -> None:
        self.sources = db.list_sources(self.conn)
        self.sources_by_id.clear()
        self.sources_by_id.update((s.id, s) for s in self.sources)

    def sources_updated(self) -> None:
        self._load_sources()
        self.filter_bar.refresh_options()  # may change the filter, which reloads the grid
        self.sources_changed.emit()

    def show_sources(self) -> None:
        dialog = SourcesDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def release_grid(self) -> None:
        """Let go of the photos on screen before a source's rows and thumbnails are removed."""
        if self.pages.currentIndex() == PAGE_VIEWER:
            self.close_viewer(-1)  # the photo showing may belong to this source
        self.grid_source.clear()
        self.grid.set_data_source(self.grid_source)  # also drops queued thumbnail loads
        self.thumbnails.wait()  # no thumbnail is written into the folder being removed
        self.people_thumbnails.wait()

    # --- state --------------------------------------------------------------------------

    @property
    def scanning(self) -> bool:
        """A scan is running, or waiting for a face run to pause."""
        return self.scan.thread is not None or self.scan.waiting

    @property
    def cleaning(self) -> bool:
        return self.cleanup.thread is not None

    @property
    def busy(self) -> bool:
        """A scan or a cleanup is running: sources, albums and scanning are locked."""
        return self.scanning or self.cleaning

    @property
    def people_locked(self) -> bool:
        """People edits are locked: while ``busy``, and while a group step writes its results."""
        return self.busy or self.faces.applying

    def update_actions(self) -> None:
        idle = not self.busy
        self.add_action.setEnabled(idle)
        self.cleanup_action.setEnabled(not self.scanning and not self.faces.running)
        self.rescan_action.setEnabled(bool(self.sources) and idle)
        self.empty.button.setEnabled(idle)
        self._update_album_actions()
        self.sidebar.rows["people"].setEnabled(not self.scanning)
        self.sidebar.rows["cleanup"].setEnabled(self.cleanup_action.isEnabled())
        self.groups_action.setEnabled(self.groups_available and not self.scanning)
        self.people_page.setEnabled(not self.scanning)
        self.face_groups.update_actions()

    # --- settings ---------------------------------------------------------------------------

    def open_log_folder(self) -> None:
        folder = paths.logs_dir(self.library_root)
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def show_faces(self) -> None:
        dialog = FacesDialog(self.library_root, self.faces, self)
        dialog.exec()
        dialog.deleteLater()

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            "About Imagory",
            f"<h3>Imagory {__version__}</h3>"
            "<p>A free, offline photo browser. Imagory only reads your photos and never "
            "changes, moves, or deletes them. It makes no network connections.</p>"
            "<p>Released under the MIT licence. Bundled components keep their own licences "
            "(see THIRD_PARTY_LICENSES.txt).</p>"
            f"<p>Imagory folder:<br>{self.library_root}</p>",
        )

    # --- shutdown -----------------------------------------------------------------------

    def closeEvent(self, event: QCloseEvent) -> None:
        self.closing = True
        self.cleanup.stop()
        self.scan.stop()
        self.faces.stop()
        self.face_groups.stop()
        self.grid_source.wait()
        for provider in (self.thumbnails, self.people_thumbnails, self.face_groups.crops):
            provider.reset()
            provider.wait()
        super().closeEvent(event)
