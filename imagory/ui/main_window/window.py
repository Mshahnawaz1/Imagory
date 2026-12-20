"""The main window: the sidebar, the page header, the pages (grid, People, Albums,
Settings), and the window-level shortcuts. There is no menu bar, toolbar or status bar
(docs/ui-revamp.md §3).

Sources, scanning, Takeout cleanup, people editing, face runs, the face groups and albums are
run by the controllers in this package (:mod:`.source_actions`, :mod:`.scan`, :mod:`.cleanup`,
:mod:`.people`, :mod:`.faces`, :mod:`.face_groups`, :mod:`.albums`), reached as
``window.source_actions``, ``window.scan``, ``window.cleanup``, ``window.people``,
``window.faces``, ``window.face_groups`` and ``window.albums``.
"""

from __future__ import annotations

import logging
import os
import sqlite3
from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, QUrl, Signal
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QDesktopServices,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QMenu,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from imagory import db, paths, preferences, thumbs
from imagory.ui import empty_state, tab_order
from imagory.ui.activity import Activity
from imagory.ui.albums import AddToAlbumDialog
from imagory.ui.dialogs import ResultSection, confirm_destructive, open_result_dialog
from imagory.ui.filter_bar import FilterBar
from imagory.ui.fonts import apply_font
from imagory.ui.grid import PhotoDataSource, PhotoThumbnails, view_queries
from imagory.ui.grid_page import GridPage
from imagory.ui.grid_query import GridQuery
from imagory.ui.main_window.albums import AlbumsController
from imagory.ui.main_window.cleanup import CleanupController
from imagory.ui.main_window.face_groups import FaceGroupsController
from imagory.ui.main_window.faces import FacesController
from imagory.ui.main_window.people import PeopleController
from imagory.ui.main_window.scan import ScanController
from imagory.ui.main_window.source_actions import SourceActions
from imagory.ui.page_header import PageHeader
from imagory.ui.people_page import HIDDEN_TAB, PEOPLE_TAB, PeoplePage
from imagory.ui.places_page import PlacesPage
from imagory.ui.selection_actions import more_action
from imagory.ui.settings_page import SettingsPage
from imagory.ui.sidebar import Sidebar
from imagory.ui.sources_page import SourcesPage
from imagory.ui.theme import (
    apply_theme,
    load_mode,
    save_mode,
)
from imagory.ui.trash_page import TrashPage
from imagory.ui.trash_thread import TrashThread
from imagory.ui.viewer import PhotoViewer

log = logging.getLogger(__name__)

(
    PAGE_EMPTY,
    PAGE_GRID,
    PAGE_PEOPLE,
    PAGE_SETTINGS,
    PAGE_SOURCES,
    PAGE_ALBUMS,
    PAGE_TRASH,
    PAGE_PLACES,
) = range(8)
# Pages that stay up while the grid reloads under them; opening photos leaves them for the grid.
OTHER_PAGES = (PAGE_PEOPLE, PAGE_SETTINGS, PAGE_SOURCES, PAGE_ALBUMS, PAGE_TRASH, PAGE_PLACES)
NARROW_WIDTH = 1100  # below this window width the sidebar becomes the icon strip
BACKGROUND_FILTER_SIZE = 2000  # small libraries can show the first filtered rows immediately


def _recent_cutoff() -> str:
    return (datetime.now(UTC) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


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
        # and album edits, and face runs.
        self.source_actions = SourceActions(self)
        self.scan = ScanController(self)
        self.cleanup = CleanupController(self)
        self.people = PeopleController(self)
        self.faces = FacesController(self)
        self.face_groups = FaceGroupsController(self)
        self.albums = AlbumsController(self)
        self.trash_thread: TrashThread | None = None
        self._anchor_id: int | None = None  # photo to keep in view across a grid reload
        self._pending_grid_scroll: int | None = None
        self._focus_grid_anchor = False
        self.closing = False
        self.album: db.Album | None = None  # the album being shown, if any
        self.place: str | None = None
        self._places: list[db.PlaceCollection] | None = None
        self._places_loading = False
        self._places_token = 0
        self._places_query = GridQuery(self.db_file, self)
        self._places_query.loaded.connect(self._on_places_loaded)

        self.setWindowTitle("Imagory")
        self.resize(1200, 800)

        # The grid reads the database through these two; it never touches it itself.
        self.grid_source = PhotoDataSource(
            conn, self.db_file, sources=self.sources_by_id, parent=self
        )
        self.grid_source.completed.connect(self._on_rest_of_grid)
        self.thumbnails = PhotoThumbnails(
            self.thumbs_root,
            self.sources_by_id,
            device_pixel_ratio=self.devicePixelRatioF(),
            parent=self,
        )
        self.grid_page = GridPage(self)
        self.grid_page.info_requested.connect(self._show_grid_info)
        self.grid_page.info.favorite_requested.connect(self._set_favorite)
        self.grid = self.grid_page.grid
        self.grid.setAccessibleName("Photos")
        self.grid.set_provider(self.thumbnails)
        self.grid.set_data_source(self.grid_source)
        self.grid.activated.connect(self.open_viewer)
        self.grid.selection_changed.connect(self.show_photo_count)
        self.grid.selection_changed.connect(self._update_album_actions)
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._show_grid_menu)
        self.no_results = empty_state.no_results(lambda: self.filter_bar.clear())
        self.no_results.cover(self.grid.viewport())
        self.viewer = PhotoViewer(
            self,
            thumbs_root=self.thumbs_root,
            posters=self.thumbnails.posters,
            library_copy_action=self._saved_copy_action,
            navigate_to_copy=self._navigate_to_saved_copy,
        )
        self._viewer_filter: db.PhotoFilter | None = None
        self.viewer.set_connection(self.conn)
        self.viewer.info_panel.favorite_requested.connect(self._set_favorite)
        self.viewer.closed.connect(self._on_viewer_closed)
        self.viewer.photoShown.connect(self.face_groups.show_viewer_faces)
        self.viewer.faceClicked.connect(self.face_groups.show_face_menu)
        self.empty = empty_state.empty_library(self.source_actions.add_source_interactive, self)
        # Covers are cropped from full-size thumbnails, so they stay sharp on large tiles.
        self.people_thumbnails = PhotoThumbnails(
            self.thumbs_root,
            self.sources_by_id,
            device_pixel_ratio=self.devicePixelRatioF(),
            icon_size=thumbs.THUMB_SIZE,
            cache_items=200,
            posters=self.thumbnails.posters,
            parent=self,
        )
        self.people_page = PeoplePage(
            self.people_thumbnails,
            self,
            face_crops=self.face_groups.crops,
            groups=self.face_groups.page,
        )
        self.people_page.personRequested.connect(self.show_person)
        self.people_page.menuRequested.connect(self._show_person_menu)
        self.people_page.tabs.currentChanged.connect(self.face_groups.on_tab_changed)
        self.people_page.tabs.currentChanged.connect(self.faces.update_people_status)
        self.people_page.hintDismissed.connect(self.faces.update_people_status)
        self.face_groups.page.countChanged.connect(self.faces.update_people_status)
        self.scan_state_changed.connect(self.faces.update_people_status)

        self.settings_page = SettingsPage(library_root, self)
        self.settings_page.set_theme_mode(load_mode(conn))
        self.settings_page.themeChanged.connect(self.set_theme)
        self.settings_page.fontChanged.connect(
            lambda family: apply_font(QApplication.instance(), family)
        )
        self.settings_page.openDataFolderRequested.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(library_root)))
        )
        self.settings_page.openLogFolderRequested.connect(self.open_log_folder)
        self.settings_page.manageSourcesRequested.connect(self.show_sources)
        self.faces.attach(self.settings_page)
        self.sources_page = SourcesPage(self, self)
        self.trash_page = TrashPage(paths.trash_dir(library_root), self)

        self.pages = QStackedWidget(self)
        self.pages.addWidget(self.empty)
        self.pages.addWidget(self.grid_page)
        self.pages.addWidget(self.people_page)
        self.pages.addWidget(self.settings_page)
        self.pages.addWidget(self.sources_page)

        self.filter_bar = FilterBar(
            self,
            sources=lambda: [(s.id, s.label) for s in self.sources],
            folders=lambda source_id: db.folder_paths(self.conn, source_id),
            people=self._person_options,
        )
        self.filter_bar.filterChanged.connect(self._on_filter_changed)
        self.filter_bar.albumRequested.connect(self._open_album_by_id)
        self.activity = Activity(self)
        self.sidebar = Sidebar(self.activity, self)
        self.sidebar.pageRequested.connect(self._on_page_requested)
        self.sidebar.collapseRequested.connect(self.toggle_sidebar)
        self.sources_changed.connect(self.refresh_sidebar)
        self.header = PageHeader(self)
        self.header.set_search_widget(self.filter_bar.search_box)
        self.header.add_page_widget(self.sources_page.header_buttons)
        self.header.add_page_widget(self.trash_page.restore_totals)
        self.header.add_page_widget(self.trash_page.restore_button)
        self.header.add_page_widget(self.trash_page.restore_results)
        self.header.add_page_widget(self.trash_page.open_button)
        self.trash_page.restore_button.clicked.connect(self.restore_trash_selection)
        self.trash_page.changed.connect(self._update_trash_count)
        self.filter_bar.attach(self.header.filter_button)
        self.header.breadcrumbClicked.connect(self._on_breadcrumb)
        self.header.selectionCleared.connect(self.grid.clear_selection)
        self.header.selectionCleared.connect(self.grid.setFocus)
        self.header.info_button.clicked.connect(self.grid_page.info_action.trigger)
        self.grid_page.info_toggled.connect(self.header.info_button.setChecked)
        self.header.info_button.setChecked(self.grid_page.info_shown())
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
        column.addWidget(self.pages, 1)
        column.addWidget(self.cleanup.compact_bar)
        outer.addWidget(content, 1)
        self.setCentralWidget(central)
        self.grid.set_top_widget(self.face_groups.strip)
        self.people.attach()

        self._counts: dict[db.PhotoFilter, db.MediaCounts] = {}  # until the next reload
        self._narrow = False  # the window is narrower than NARROW_WIDTH
        self._build_actions()
        self.albums.attach(self.people_thumbnails, self.header, self.photos_menu.actions())
        self.pages.addWidget(self.albums.page)  # PAGE_ALBUMS
        self.pages.addWidget(self.trash_page)  # PAGE_TRASH
        self.places_page = PlacesPage(self.people_thumbnails, self)
        self.places_page.placeRequested.connect(self.show_place)
        self.pages.addWidget(self.places_page)  # PAGE_PLACES
        self.sidebar.set_collapsed(preferences.load().sidebar_collapsed, animate=False)
        self.trash_page.refresh()
        self.refresh_sidebar()
        self.reload_grid()

    # --- construction -------------------------------------------------------------------

    def _build_actions(self) -> None:
        """The window-level shortcuts, and the actions the pages' menus share."""
        self.add_action = self._window_action(
            "Add source…", QKeySequence.StandardKey.Open, self.source_actions.open_add_source
        )
        self.add_action.setToolTip("Add a photo folder or an extracted Google Takeout export")
        self.rescan_action = self._window_action(
            "Rescan all", QKeySequence.StandardKey.Refresh, self.scan.rescan
        )
        self.settings_action = self._window_action("Settings", "Ctrl+,", self.show_settings)
        self.quit_action = self._window_action("Quit", "Ctrl+Q", self.close)
        self.viewer.addAction(self.quit_action)
        self.sidebar_action = self._window_action("Collapse sidebar", "Ctrl+B", self.toggle_sidebar)
        self.cleanup_action = QAction("Clean up Takeout…", self)
        self.cleanup_action.triggered.connect(self.cleanup.open_wizard)
        cleanup_button = self.empty.add_secondary_action(
            "Clean up Takeout", self.cleanup_action.trigger
        )
        self.cleanup_action.changed.connect(
            lambda: cleanup_button.setEnabled(self.cleanup_action.isEnabled())
        )
        self.add_to_album_action = QAction("Add to album…", self)
        self.add_to_album_action.setToolTip("Add the selected photos to an album")
        self.add_to_album_action.setProperty("icon_name", "plus")
        self.add_to_album_action.triggered.connect(self.add_selection_to_album)
        self.remove_from_album_action = QAction("Remove from album", self)
        self.remove_from_album_action.setToolTip(
            "Take the selected photos out of this album (the photos stay)"
        )
        self.remove_from_album_action.triggered.connect(self.remove_selection_from_album)
        self.trash_action = QAction("Move to trash…", self)
        self.trash_action.triggered.connect(self.trash_selection)
        self.selection_more = more_action(self)
        # The search box keeps its own Ctrl+A.
        self.select_all_action = QAction("Select all", self)
        self.select_all_action.setShortcut(QKeySequence.StandardKey.SelectAll)
        self.select_all_action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self.select_all_action.triggered.connect(self.select_all_photos)
        self.grid.addAction(self.select_all_action)
        self.header.set_select_all_action(self.select_all_action)
        self.grid_page.info_action.setProperty("icon_only", True)
        self.header.set_selection_actions(
            [self.add_to_album_action, self.grid_page.info_action, self.selection_more]
        )

        self.photos_menu = QMenu(self)
        self.photos_menu.addAction("Larger thumbnails", lambda: self.grid.step_thumbnail_size(1))
        self.photos_menu.addAction("Smaller thumbnails", lambda: self.grid.step_thumbnail_size(-1))
        self.photos_menu.addAction("Default thumbnails", lambda: self.grid.step_thumbnail_size(0))
        self.photos_menu.addSeparator()
        self.photos_menu.addAction(self.select_all_action)

        self.people_menu = QMenu(self)
        self.people_menu.aboutToShow.connect(self.fill_people_menu)
        self.fill_people_menu()

    def _window_action(self, text: str, shortcut, slot) -> QAction:
        """An action that works anywhere in the window by its shortcut."""
        action = QAction(text, self)
        action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(slot)
        self.addAction(action)
        return action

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
        elif key == "favorites":
            self._show_library_view(db.PhotoFilter(favorites_only=True))
        elif key == "recent":
            cutoff = _recent_cutoff()
            self._refresh_collection_counts(cutoff)
            self._show_library_view(db.PhotoFilter(added_since=cutoff))
        elif key == "places":
            self.show_places_page()
        elif key == "videos":
            self._show_library_view(db.PhotoFilter(videos_only=True))
        elif key == "duplicates":
            self._show_library_view(db.PhotoFilter(has_duplicates=True))
        elif key == "people":
            self.show_people_page()
        elif key == "albums":
            self.show_albums_page()
        elif key == "sources":
            self.show_sources()
        elif key == "cleanup":
            self.cleanup_action.trigger()
        elif key == "trash":
            self.show_trash()
        elif key == "settings":
            self.show_settings()
        elif key.startswith("album:"):
            self._open_album_by_id(int(key.removeprefix("album:")))

    def _open_album_by_id(self, album_id: int) -> None:
        album = next((a for a in db.list_albums(self.conn) if a.id == album_id), None)
        if album is not None:
            self._show_library_view(db.PhotoFilter(), album=album)

    def show_settings(self) -> None:
        self.pages.setCurrentIndex(PAGE_SETTINGS)
        self._update_bars()

    def show_message(self, text: str) -> None:
        """A short note in the sidebar footer, such as the result of an edit."""
        self.activity.show_message(text)

    def _on_breadcrumb(self) -> None:
        """Return to the collection containing the current grid."""
        if self.place is not None and self.pages.currentIndex() == PAGE_GRID:
            place = self.place
            self.show_places_page()
            self.places_page.focus_place(place)
        elif self.album is not None and self.pages.currentIndex() == PAGE_GRID:
            album_id = self.album.id
            self.show_albums_page()
            tile = next((t for t in self.albums.page.tiles() if t.album.id == album_id), None)
            if tile is not None:
                self.albums.page.ensureWidgetVisible(tile)
                tile.setFocus(Qt.FocusReason.BacktabFocusReason)
        else:
            person = self.people.shown_person()
            self.show_people_page()
            if self.pages.currentIndex() == PAGE_PEOPLE and person is not None:
                self.people_page.show_tab(HIDDEN_TAB if person.hidden else PEOPLE_TAB)
                tile = next(
                    (
                        t
                        for t in self.people_page.tiles()
                        if t.person.id == person.id and t.isVisible()
                    ),
                    None,
                )
                if tile is not None:
                    self.people_page.reveal_tile(tile)
                (tile or self.people_page.tabs).setFocus(Qt.FocusReason.BacktabFocusReason)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self.header.in_selection_mode():
            self.header.selectionCleared.emit()
            event.accept()
            return
        if (
            event.key() == Qt.Key.Key_Escape
            and self.pages.currentIndex() == PAGE_GRID
            and self.header.breadcrumb.isVisible()
        ):
            self._on_breadcrumb()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusNextPrevChild(self, forward: bool) -> bool:
        """Tab follows the sidebar, header, page and minimized cleanup bar."""
        tab_order.chain(
            self.sidebar, self.header, self.filter_bar, self.pages, self.cleanup.compact_bar
        )
        return super().focusNextPrevChild(forward)

    # --- grid ---------------------------------------------------------------------------

    @property
    def photos(self) -> list[db.GridPhoto]:
        """The grid's loaded photos, in grid order."""
        return self.grid_source.photos

    def current_filter(self) -> db.PhotoFilter:
        """The filter bar's filter scoped to the open album or place."""
        return replace(
            self.filter_bar.filter(),
            album_id=self.album.id if self.album else None,
            place=self.place,
        )

    def _apply_view(self) -> None:
        """Point the grid at the current filter and album, and show it from the top."""
        rows, counts, accepts = view_queries(self.current_filter())
        self.grid_source.rows_query = rows
        self.grid_source.counts_query = counts
        self.grid_source.accepts = accepts
        self.reload_grid(keep_position=False)

    def _on_filter_changed(self, _f: db.PhotoFilter) -> None:
        self._apply_view()

    def reload_grid(self, keep_position: bool = True) -> None:
        """Show the library straight from the database. Never starts a scan.

        The plain grid can show its first page while the rest loads. Large filtered
        views load their first page and totals on a background thread.
        The photo at the top left of the grid stays in view.
        """
        self._focus_grid_anchor = False
        self._anchor_id = self._current_anchor() if keep_position else None
        scroll_y = self.grid.scroll_y() if keep_position else 0
        self._pending_grid_scroll = None
        self._counts.clear()
        if not self.sources:
            self.viewer.close()
            self.grid_source.clear()
            self.grid.set_data_source(self.grid_source)
            if self.pages.currentIndex() not in (
                PAGE_SETTINGS,
                PAGE_SOURCES,
                PAGE_ALBUMS,
                PAGE_TRASH,
                PAGE_PLACES,
            ):
                self.pages.setCurrentIndex(PAGE_EMPTY)
            self._update_bars()  # also the counts
            self.update_actions()
            return
        view = self.current_filter()
        use_background = False
        if not keep_position or not view.is_empty:
            # Retry through the first-page loader if the size check fails.
            with suppress(sqlite3.Error):
                use_background = db.grid_exceeds(self.conn, BACKGROUND_FILTER_SIZE)
        if use_background:
            scopes = {db.PhotoFilter(), self._count_scope(view)} - {view}
            self.grid_source.load_in_background(scopes)
            self._pending_grid_scroll = scroll_y
        else:
            self.grid_source.load()
        self.grid.set_data_source(self.grid_source)
        self._restore_viewer()
        if not self._restore_anchor():
            # Until the anchor's row arrives, stay where the grid was rather than jump up.
            self.grid.verticalScrollBar().setValue(scroll_y)
        if self.grid_source.complete:
            self._anchor_id = None  # everything is loaded: a photo not found is gone
        self.update_empty_text()
        if self.pages.currentIndex() not in OTHER_PAGES:
            self.pages.setCurrentIndex(PAGE_GRID)
        self._update_bars()  # also the counts
        self.update_actions()

    def _update_bars(self) -> None:
        """Fit the sidebar, the header and the bars under it to the page shown."""
        page = self.pages.currentIndex()
        in_grid = bool(self.sources) and page == PAGE_GRID
        self.filter_bar.set_shown(in_grid)
        self._sync_sidebar_selection()
        self.face_groups.refresh_strip()
        self._update_header()

    def _update_header(self) -> None:
        """The header's title, count, breadcrumb and ⋯ menu for the page shown."""
        page = self.pages.currentIndex()
        header = self.header
        header.info_button.setVisible(page == PAGE_GRID)
        self.sources_page.header_buttons.setVisible(page == PAGE_SOURCES)
        self.trash_page.open_button.setVisible(page == PAGE_TRASH)
        self.trash_page.restore_button.setVisible(page == PAGE_TRASH)
        self._update_restore_result_visibility()
        self.trash_page.restore_totals.setVisible(page == PAGE_TRASH)
        search = self.people_page.search_box if page == PAGE_PEOPLE else self.filter_bar.search_box
        header.set_search_widget(search)
        if page != PAGE_PEOPLE:
            search.setVisible(bool(self.sources) and page == PAGE_GRID)
        if page == PAGE_PEOPLE:
            count = self.people_page.people_count()
            header.set_title("People", f"{count:,} {'person' if count == 1 else 'people'}")
            header.set_menu(self.people_menu)
        elif page == PAGE_SOURCES:
            header.set_title("Sources", self.sources_page.count_text())
            header.set_menu(None)
        elif page == PAGE_TRASH:
            header.set_title("Trash", self.trash_page.count_text())
            header.set_menu(None)
        elif page == PAGE_SETTINGS:
            header.set_title("Settings")
            header.set_menu(None)
        elif page == PAGE_PLACES:
            count = len(self._places) if self._places is not None else None
            header.set_title(
                "Places",
                "" if count is None else f"{count:,} {'place' if count == 1 else 'places'}",
            )
            header.set_menu(None)
        elif page == PAGE_EMPTY:
            header.set_title("All photos")
            header.set_menu(None)
        elif page != PAGE_ALBUMS:
            person = self.people.shown_person()
            header.set_menu(self.photos_menu)
            if self.place is not None:
                header.set_title(self.place, breadcrumb="Places")
            elif self.album is None and person is not None:
                self.people.show_in_header(person, self.photos_menu)
            else:
                shortcut = self._grid_shortcut()
                header.set_title(self.sidebar.rows[shortcut].label if shortcut else "All photos")
            more = self.selection_more.menu()
            more.clear()
            more.addAction(self.people.add_action)
            if self.album is not None:
                more.addAction(self.remove_from_album_action)
            if person is not None:
                more.addAction(self.people.remove_action)
            more.addSeparator()
            more.addAction(self.trash_action)
        self.albums.update_header(
            header,
            on_page=page == PAGE_ALBUMS,
            in_album=page == PAGE_GRID and self.album is not None,
        )
        self.show_photo_count()

    def _show_grid_info(self, index: int) -> None:
        """The grid's info panel shows the current photo's details."""
        photo = self.grid_source.item(index)
        info = (
            db.photo_info(self.conn, photo.photo_id, photo.file_id) if photo is not None else None
        )
        self.grid_page.info.set_info(info)

    def _set_favorite(self, photo_id: int, favorite: bool) -> None:
        if self.busy:
            return
        db.set_photo_favorite(self.conn, photo_id, favorite)
        self.sidebar.set_count(
            "favorites", db.grid_media_counts(self.conn, db.PhotoFilter(favorites_only=True)).total
        )
        self._show_grid_info(self.grid.current_index())
        self.refresh_viewer()
        if self.current_filter().favorites_only:
            self.reload_grid()

    def _on_rest_of_grid(self, positions: list[int]) -> None:
        if self.closing:
            return
        self._counts.update(self.grid_source.summary)
        self._rebind_viewer(positions)
        self.grid.items_inserted(positions)  # the counts may have changed too
        self._restore_viewer()
        restored = self._anchor_id is not None and self._restore_anchor()
        if not restored and self._pending_grid_scroll is not None:
            self.grid.verticalScrollBar().setValue(self._pending_grid_scroll)
        self._pending_grid_scroll = None
        self._anchor_id = None  # the whole grid is loaded: a photo not found is gone
        self.update_empty_text()
        self.show_photo_count()
        self._update_album_actions()

    def _current_anchor(self) -> int | None:
        """The photo at the top left of the grid."""
        if self.pages.currentIndex() != PAGE_GRID or self.grid.scroll_y() == 0:
            return None  # at the top already: stay there
        first, end = self.grid.visible_range()
        photo = self.grid_source.item(first) if first < end else None
        return photo.grid_key if photo is not None else None

    def _restore_anchor(self) -> bool:
        """Bring the anchor photo back into view; False while it is not loaded yet."""
        if self._anchor_id is None:
            return True
        index = self.grid_source.index_of(self._anchor_id)
        if index is None:
            return False  # not loaded yet (or gone)
        self._anchor_id = None
        if self._focus_grid_anchor:
            self._focus_grid_anchor = False
            self.grid.set_current_index(index)
            self.grid.setFocus()
        else:
            self.grid.scroll_to(index, at_top=True)
        return True

    def _restore_viewer(self) -> None:
        """Reconnect the viewer to reloaded rows when its photo arrives."""
        if self._viewer_filter != self.current_filter() or self.viewer.photos is self.photos:
            return
        grid_key = self.viewer.current_grid_key()
        if grid_key is None:
            return
        index = self.grid_source.index_of(grid_key)
        if index is not None:
            self.viewer.rebind(self.photos, index)

    def _rebind_viewer(self, positions: list[int] | None = None) -> None:
        """Keep the viewer on its photo after photos were inserted at ``positions``
        (ascending indexes after the insertion) or appended."""
        if self._viewer_filter is None or self.viewer.photos is not self.photos:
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
        if self.grid_source.loading:
            return
        self.grid.items_inserted(positions)
        if positions:
            self._rebind_viewer(positions)
            if self.no_results.isVisible():
                self.update_empty_text()

    def update_empty_text(self) -> None:
        """Give empty and failed grid views a next action for their current state."""
        filters = self.filter_bar.filter()
        filtered = not filters.is_empty
        if self.grid.count() and not self.grid_source.load_failed:
            self.no_results.hide()
            self.filter_bar.show_clear_button(True)
            return
        show_clear_in_filter_bar = True
        detail = ""
        if self.grid_source.loading:
            text = "Loading results…"
            action = None
        elif self.grid_source.load_failed:
            text = "Could not load the photos"
            detail = "Try loading this view again."
            action = ("Retry", self.reload_grid, "refresh-cw")
        elif self.scanning:
            text = "Looking for photos…"
            action = ("View scan in Sources", self.show_sources, "folder-open")
        elif self._source_folders_unavailable(filters):
            text = "Source folders are unavailable"
            detail = "Reconnect the drive or relocate the folder in Sources."
            action = ("Manage sources", self.show_sources, "folder-open")
        elif filters == db.PhotoFilter(favorites_only=True) and self.album is None:
            text = "No favourites yet"
            detail = "Open a photo’s info panel and choose Add to favourites."
            action = ("Browse photos", self._sidebar_all_photos, "image")
        elif self.place is not None and not filtered:
            text = f"No photos near {self.place}"
            action = ("Browse places", self.show_places_page, "map-pin")
        elif (
            self.album is None
            and filters.added_since
            and filters == db.PhotoFilter(added_since=filters.added_since)
        ):
            text = "No items added in the last 30 days"
            action = ("Browse photos", self._sidebar_all_photos, "image")
        elif filtered:
            text = (
                "No videos match these filters" if filters.videos_only else empty_state.NO_RESULTS
            )
            action = ("Clear filters", self._clear_grid_filters, "filter")
            show_clear_in_filter_bar = False
        elif self.album is not None:
            text = "This album has no photos to show. Select photos and use Add to album."
            action = None
        else:
            text = "No photos or videos in these sources"
            detail = "Add files to a source folder, then rescan it."
            action = ("Manage sources", self.show_sources, "folder-open")
        self.grid.set_empty_text(text)
        if action is not None:
            label, callback, picture = action
            self.no_results.set_message(text, detail, label, callback, picture=picture)
        self.no_results.setVisible(action is not None)
        self.filter_bar.show_clear_button(show_clear_in_filter_bar)

    def _source_folders_unavailable(self, filters: db.PhotoFilter) -> bool:
        if self.album is not None or filters.person_ids or filters.missing:
            return False
        sources = [
            source
            for source in self.sources
            if not filters.source_ids or source.id in filters.source_ids
        ]
        return bool(sources) and not any(os.path.isdir(source.root_path) for source in sources)

    def _clear_grid_filters(self) -> None:
        self.filter_bar.clear()
        self.filter_bar.search_box.setFocus()

    def show_photo_count(self) -> None:
        """Update the header and sidebar counts once the current results are available."""
        page = self.pages.currentIndex()
        in_grid = bool(self.sources) and page == PAGE_GRID
        selected = self.grid.selected_count() if in_grid else 0
        self.header.set_selection(selected, copies=in_grid and self.current_filter().has_duplicates)
        if self.scanning:
            return
        if not self.sources:
            self.sidebar.set_count("photos", None)
            self.sidebar.set_count("videos", None)
            return
        if self.grid_source.loading or self.grid_source.load_failed:
            if in_grid:
                self.header.set_count("")
            return
        f = self.current_filter()
        total = self.grid_source.count()
        current_counts = self.grid_source.media_counts()
        library_counts = current_counts if f.is_empty else self._count_of(db.PhotoFilter())
        self.sidebar.set_count("photos", library_counts.total if library_counts else total)
        if library_counts is not None:
            self.sidebar.set_count("videos", library_counts.videos)
        if page != PAGE_GRID:
            return
        scope = self._count_scope(f)
        counts = current_counts if f == scope else self._count_of(scope)
        if f.has_duplicates:
            singular, plural = "copy", "copies"
        elif f.videos_only or (counts is not None and counts.total == counts.videos > 0):
            singular, plural = "video", "videos"
        elif counts is None or counts.videos:
            singular, plural = "item", "items"
        else:
            singular, plural = "photo", "photos"
        text = f"{total:,} {singular if total == 1 else plural}"
        if f != scope and counts is not None:  # filtered within the page: "6 of 10 photos"
            text = f"{total:,} of {counts.total:,} {plural}"
        self.header.set_count(text)

    @staticmethod
    def _count_scope(f: db.PhotoFilter) -> db.PhotoFilter:
        """The view against which the header compares the filtered results."""
        return db.PhotoFilter(
            album_id=f.album_id,
            person_ids=f.person_ids if len(f.person_ids) == 1 else frozenset(),
            has_duplicates=f.has_duplicates,
            missing=f.has_duplicates and f.missing,
            videos_only=f.videos_only,
            favorites_only=f.favorites_only,
            place=f.place,
            added_since=f.added_since,
        )

    def _count_of(self, view: db.PhotoFilter) -> db.MediaCounts:
        if view not in self._counts:
            self._counts[view] = db.grid_media_counts(self.conn, view)
        return self._counts[view]

    # --- albums -------------------------------------------------------------------------

    def fill_people_menu(self) -> None:
        """The People page's ⋯: the old People menu."""
        self.people.fill_menu(self.people_menu)

    def refresh_sidebar(self) -> None:
        """Catch up with edits to people, albums and sources: the person filter, the People
        page, the face groups, the counts and the sidebar highlight."""
        people = self._person_options()
        self.filter_bar.set_people(people)
        albums = db.list_albums(self.conn)
        self.sidebar.set_count("people", sum(not hidden for _, _, _, hidden in people))
        self.sidebar.set_count("albums", len(albums))
        self.filter_bar.set_albums((album.id, album.name) for album in albums)
        self.sidebar.set_count("sources", len(self.sources))
        self.sidebar.set_pinned_albums(
            [(album.id, album.name, album.photo_count) for album in albums if album.pinned]
        )
        self._refresh_collection_counts()
        self._refresh_places()
        if self.pages.currentIndex() == PAGE_PEOPLE:
            self.people.refresh_page()
        elif self.pages.currentIndex() == PAGE_ALBUMS:
            self.albums.refresh(albums)
        self.face_groups.refresh()
        self._sync_sidebar_selection()
        self._update_header()

    def _refresh_collection_counts(self, cutoff: str | None = None) -> None:
        if self.scanning:
            return
        counts = db.sidebar_collection_counts(self.conn, cutoff or _recent_cutoff())
        for key, count in zip(("favorites", "recent", "duplicates"), counts, strict=True):
            self.sidebar.set_count(key, count)

    def _refresh_places(self) -> None:
        """Refresh the shared Places overview, sidebar badge and search suggestions."""
        if self.scanning or self.closing:
            return
        self._places_token += 1
        token = self._places_token
        self._places_query.cancel()
        try:
            if self.sources and db.grid_exceeds(self.conn, BACKGROUND_FILTER_SIZE):
                self._places_loading = True
                self._places_query.start(db.place_collections, token)
                return
            places = db.place_collections(self.conn) if self.sources else []
        except sqlite3.Error:
            log.exception("Could not load places")
            places = None
        self._on_places_loaded(token, places)

    def _on_places_loaded(self, token: int, places: list[db.PlaceCollection] | None) -> None:
        if self.closing or token != self._places_token:
            return
        self._places_loading = False
        self._places = places
        self.filter_bar.set_places(place.name for place in (places or ()))
        self.sidebar.set_count("places", None if places is None else len(places))
        if self.pages.currentIndex() == PAGE_PLACES:
            self._render_places()
            self._update_header()

    def _render_places(self) -> None:
        if self._places is not None:
            self.places_page.set_places(self._places)
        elif self._places_loading:
            self.places_page.set_status("Loading places…")
        else:
            self.places_page.set_status("Could not load places.")

    def _person_options(self) -> list[tuple[int, str, int, bool]]:
        return [(p.id, p.name, p.photo_count, p.hidden) for p in db.list_people(self.conn)]

    def _sync_sidebar_selection(self) -> None:
        page = self.pages.currentIndex()
        if page == PAGE_PEOPLE:
            self.sidebar.set_current("people")
        elif page == PAGE_SETTINGS:
            self.sidebar.set_current("settings")
        elif page == PAGE_SOURCES:
            self.sidebar.set_current("sources")
        elif page == PAGE_TRASH:
            self.sidebar.set_current("trash")
        elif page == PAGE_PLACES or (page == PAGE_GRID and self.place is not None):
            self.sidebar.set_current("places")
        elif page == PAGE_GRID and self.album is not None:
            key = f"album:{self.album.id}"
            self.sidebar.set_current(key if key in self.sidebar.rows else "albums")
        elif page == PAGE_ALBUMS:
            self.sidebar.set_current("albums")
        elif len(self.filter_bar.filter().person_ids) == 1:
            self.sidebar.set_current("people")
        else:
            self.sidebar.set_current(self._grid_shortcut() or "photos")

    def _grid_shortcut(self) -> str | None:
        """The sidebar destination for the current library grid."""
        if self.pages.currentIndex() != PAGE_GRID or self.album is not None:
            return None
        filters = self.filter_bar.filter()
        if filters.favorites_only:
            return "favorites"
        if filters.added_since:
            return "recent"
        if filters.has_duplicates:
            return "duplicates"
        if filters.videos_only:
            return "videos"
        return None

    def _sidebar_all_photos(self) -> None:
        self._show_library_view(db.PhotoFilter())

    def _show_library_view(self, filters: db.PhotoFilter, album: db.Album | None = None) -> None:
        """Leave the current page and open a library-wide filter in one grid reload."""
        with QSignalBlocker(self.filter_bar):
            self.filter_bar.set_filter(filters)
        self.show_album(album)

    def show_people_page(self) -> None:
        """Every person as a tile. Locked during scans, like the People section."""
        if self.scanning or not self.sources:
            return
        self.people.refresh_page()
        self.face_groups.show_page()
        self.pages.setCurrentIndex(PAGE_PEOPLE)
        self._update_bars()

    def show_person(self, person_id: int) -> None:
        """Show one person's photos. Like an album, it combines with the other filters."""
        if self.scanning:
            return
        if self.pages.currentIndex() in OTHER_PAGES:
            self.pages.setCurrentIndex(PAGE_GRID)
        f = replace(self.filter_bar.filter(), person_ids=frozenset({person_id}))
        if self.place is not None:
            self._show_library_view(f)
            self.grid.setFocus()
            return
        self.filter_bar.set_filter(f)
        self._update_bars()
        self.grid.setFocus()

    def _show_person_menu(self, person_id: int, pos) -> None:
        menu = self.people.person_menu(person_id)
        menu.exec(pos)
        menu.deleteLater()

    def show_album(self, album: db.Album | None) -> None:
        """Show one album in the grid, or all photos with ``None``. The filters still apply."""
        self._open_grid(album=album)
        if album is not None:
            self.grid.setFocus()

    def _open_grid(self, *, album: db.Album | None = None, place: str | None = None) -> None:
        self.album = album
        self.place = place
        if self.pages.currentIndex() in OTHER_PAGES:
            self.pages.setCurrentIndex(PAGE_GRID)
        self._apply_view()

    def show_albums_page(self) -> None:
        """Every album as a tile. It leaves the album shown; edits are locked during scans."""
        self.albums.refresh()
        self.pages.setCurrentIndex(PAGE_ALBUMS)
        if self.album is not None or self.place is not None:
            self.album = None
            self.place = None
            self._apply_view()
        else:
            self._update_bars()

    def show_places_page(self) -> None:
        """Show the matched locations as cover tiles."""
        if self._places is None and not self._places_loading:
            self._refresh_places()
        self._render_places()
        self.pages.setCurrentIndex(PAGE_PLACES)
        if self.album is not None or self.place is not None:
            self.album = None
            self.place = None
            self._apply_view()
        else:
            self._update_bars()

    def show_place(self, place: str) -> None:
        """Open the photos matched to one place."""
        with QSignalBlocker(self.filter_bar):
            self.filter_bar.clear()
        self._open_grid(place=place)
        self.grid.setFocus()

    def sync_current_album(self) -> None:
        """Catch up with the album being shown after it may have been renamed or deleted."""
        if self.album is None:
            return
        current = next((a for a in db.list_albums(self.conn) if a.id == self.album.id), None)
        if current is None:
            page = self.pages.currentIndex()
            self.show_album(None)
            if page == PAGE_SOURCES:  # removing a source deleted it: stay there
                self.show_sources()
        elif current != self.album:
            self.album = current
            self._update_bars()

    def _selected_photos(self) -> list[db.GridPhoto]:
        rows = (self.grid_source.item(i) for i in self.grid.selected_indexes())
        return [row for row in rows if row is not None]

    def selected_photo_ids(self) -> list[int]:
        return list(dict.fromkeys(photo.photo_id for photo in self._selected_photos()))

    def select_all_photos(self) -> None:
        f = self.current_filter()
        if not f.has_duplicates:
            self.grid.select_all()
            self.grid.setFocus()
            return
        if f.missing or self.busy or not self.grid_source.complete:
            return
        kept = set()
        indexes = []
        for index, photo in enumerate(self.photos):
            # The duplicate query puts the primary copy first if it matches the filters.
            if photo.photo_id in kept:
                indexes.append(index)
            kept.add(photo.photo_id)
        self.grid.select_indexes(indexes)
        self.grid.setFocus()
        if not indexes:
            self.show_message("Each visible group has at most one available copy.")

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
        f = self.current_filter()
        duplicates = f.has_duplicates and self.pages.currentIndex() == PAGE_GRID
        self.select_all_action.setText("Select all duplicates" if duplicates else "Select all")
        self.select_all_action.setToolTip(
            "Select extra copies and keep one per photo"
            if duplicates
            else "Select every photo in this view (Ctrl+A)"
        )
        self.select_all_action.setEnabled(
            (idle and not f.missing and self.grid_source.complete and bool(self.photos))
            if duplicates
            else self.grid.count() > 0
        )
        has_selection = idle and self.grid.selected_count() > 0
        self.add_to_album_action.setEnabled(has_selection)
        self.remove_from_album_action.setEnabled(has_selection and self.album is not None)
        self.trash_action.setEnabled(
            has_selection and not (self.faces.running or (duplicates and f.missing))
        )
        self.albums.update_actions()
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
        menu.addSeparator()
        menu.addAction(self.trash_action)
        return menu

    def _show_grid_menu(self, pos) -> None:
        index = self.grid.index_at(pos)
        if index is None:
            return
        self.grid.ensure_selected(index)
        menu = self.build_grid_menu(index)
        menu.exec(self.grid.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def open_viewer(self, index: int) -> None:
        if self.trashing or not 0 <= index < len(self.photos):
            return  # not loaded yet
        previous_filter = self._viewer_filter
        self._viewer_filter = self.current_filter()
        if self.viewer.isMinimized():
            self.viewer.setWindowState(self.viewer.windowState() & ~Qt.WindowState.WindowMinimized)
        self.viewer.show()
        self.viewer.raise_()
        self.viewer.activateWindow()
        if not self.viewer.show_photo(self.photos, self.sources_by_id, index):
            self._viewer_filter = previous_filter

    def _saved_copy_location(self, path: Path) -> tuple[db.Source, int | None] | None:
        path = path.resolve()
        for source in self.sources:
            root = Path(source.root_path).resolve()
            if path.is_relative_to(root):
                try:
                    stat = path.stat()
                except OSError:
                    return None
                ids = db.file_and_photo_ids_at_path(
                    self.conn,
                    source.id,
                    path.relative_to(root).as_posix(),
                    stamp=(stat.st_size, stat.st_mtime_ns),
                )
                return source, ids[1] if ids is not None else None
        return None

    def _saved_copy_action(self, path: Path) -> tuple[str, bool] | None:
        location = self._saved_copy_location(path)
        if location is None:
            return None
        _, photo_id = location
        return ("Show in Photos" if photo_id is not None else "Rescan source", not self.busy)

    def _navigate_to_saved_copy(self, path: Path) -> None:
        if self.busy or (location := self._saved_copy_location(path)) is None:
            return
        source, photo_id = location
        if photo_id is None:
            self.scan.start([source], quiet=True)
        elif self.viewer.close():
            self._sidebar_all_photos()
            self._anchor_id = photo_id
            self._focus_grid_anchor = True
            self._restore_anchor()
            self.activateWindow()

    def _on_viewer_closed(self, _row: int) -> None:
        view, self._viewer_filter = self._viewer_filter, None
        if self.closing or view is None:
            return
        if self.viewer.isActiveWindow():
            self.activateWindow()
        if self.pages.currentIndex() != PAGE_GRID or view != self.current_filter():
            return
        grid_key = self.viewer.current_grid_key()
        index = self.grid_source.index_of(grid_key) if grid_key is not None else None
        if index is not None:
            self.grid.set_current_index(index)
        self.grid.setFocus()

    def refresh_viewer(self) -> None:
        """Redraw the open photo's details, e.g. after its source was renamed."""
        if self._viewer_filter is not None and self.viewer.photos:
            self.viewer.rebind(self.viewer.photos, self.viewer.row)

    def trash_selection(self) -> None:
        rows = self._selected_photos()
        f = self.current_filter()
        if self.busy or self.faces.running or not rows or (f.has_duplicates and f.missing):
            return
        ids = list(dict.fromkeys(row.photo_id for row in rows))
        copy_ids = {row.file_id for row in rows if row.file_id is not None}
        items = "this item" if len(rows) == 1 else f"{len(rows):,} items"
        effect = (
            "Only the selected copies will be moved to:"
            if copy_ids
            else ("All indexed copies will be moved from their source folders to:")
        )
        if (
            not confirm_destructive(
                self,
                f"Move {items} to trash?",
                f"{effect}\n{paths.trash_dir(self.library_root)}\n\n"
                "They will disappear from the library. You can manage the files in that folder.",
                "Move to trash",
            )
            or self.busy
            or self.faces.running
        ):
            return
        self.thumbnails.cancel_pending()
        self.people_thumbnails.cancel_pending()
        if not self.thumbnails.posters.set_paused(True):
            self.thumbnails.posters.set_paused(False)
            self.grid.viewport().update()
            self.show_message("The video preview is still closing. Retry Move to trash shortly.")
            return
        if not self.viewer.close():
            self.thumbnails.posters.set_paused(False)
            self.grid.viewport().update()
            return
        self._close_playback_for_trash(set(ids), copy_ids)
        thread = TrashThread(self.library_root, ids, self, copy_ids=copy_ids or None)
        self._start_trash_task(thread, "Moving to trash", f"Moving {items} to trash…")

    def _close_playback_for_trash(self, photo_ids: set[int], copy_ids: set[int]) -> None:
        path = self.viewer.playback_path
        if path is None:
            return
        for source in self.sources:
            root = Path(source.root_path)
            if not path.is_relative_to(root):
                continue
            ids = db.file_and_photo_ids_at_path(
                self.conn, source.id, path.relative_to(root).as_posix()
            )
            if ids is not None:
                file_id, photo_id = ids
                if (copy_ids and file_id in copy_ids) or (not copy_ids and photo_id in photo_ids):
                    self.viewer.close_playback()
                    return

    def restore_trash_selection(self) -> None:
        names = self.trash_page.selected_for_restore()
        if self.busy or self.faces.running or not names:
            return
        self.trash_page.set_restore_result(None)
        # Open image handles can prevent Windows from moving a file.
        if not self.trash_page.pause_previews(True):
            self.trash_page.pause_previews(False)
            self.show_message(
                "The video preview is still closing. Retry Restore to source shortly."
            )
            return
        thread = TrashThread(
            self.library_root,
            parent=self,
            restore_names=names,
            wait_for_previews=self.trash_page.previews.wait,
        )
        self._start_trash_task(
            thread, "Restoring from trash", "Moving files back to their sources…"
        )

    def _start_trash_task(self, thread: TrashThread, title: str, detail: str) -> None:
        thread.finished.connect(self._trash_finished)
        self.trash_thread = thread
        self.activity.start("trash", title, detail, summary=self.show_trash)
        self.update_actions()
        self.scan_state_changed.emit()
        thread.start()

    def _trash_finished(self) -> None:
        thread, self.trash_thread = self.trash_thread, None
        assert thread is not None
        result = thread.result
        restoring = thread.restore_names is not None
        thread.deleteLater()
        if self.closing:
            return
        if restoring:
            self.trash_page.pause_previews(False)
        self.activity.end("trash")
        self.trash_page.refresh()
        self.sources_updated()
        self.sync_current_album()
        self.refresh_sidebar()
        self.reload_grid()
        if not restoring:
            self.thumbnails.posters.set_paused(False)
        self.update_actions()
        self.scan_state_changed.emit()
        files = f"{result.moved:,} {'file' if result.moved == 1 else 'files'}"
        action = "restored from trash" if restoring else "moved to trash"
        title = "Restore from trash" if restoring else "Move to trash"
        summary = f"{files} {action}."
        restored_sources = [
            source for source in self.sources if source.id in result.restored_sources
        ]
        if restored_sources:
            self.scan.start(restored_sources, quiet=True)
        self.show_message(summary)
        if result.errors:

            def open_trash_result() -> None:
                open_result_dialog(
                    self,
                    f"{title} finished with problems",
                    summary,
                    [ResultSection("Files that need attention", "\n".join(result.errors))],
                    tone="warning",
                )

            if restoring:
                self.trash_page.set_restore_result(open_trash_result)
            self.activity.show_result(
                "View restore results" if restoring else "View trash results",
                summary,
                open_trash_result,
                job="trash",
            )

    def show_trash(self) -> None:
        self.pages.setCurrentIndex(PAGE_TRASH)
        self.trash_page.refresh()
        self._update_bars()

    def _update_trash_count(self) -> None:
        self.sidebar.set_count("trash", self.trash_page.file_count())
        self._update_restore_result_visibility()
        if self.pages.currentIndex() == PAGE_TRASH:
            self.header.set_count(self.trash_page.count_text())

    def _update_restore_result_visibility(self) -> None:
        self.trash_page.restore_results.setVisible(
            self.pages.currentIndex() == PAGE_TRASH and self.trash_page.has_restore_result()
        )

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
        self.pages.setCurrentIndex(PAGE_SOURCES)
        self._update_bars()

    def release_grid(self) -> bool:
        """Let go of the photos on screen before a source's rows and thumbnails are removed."""
        if not self.viewer.close():  # the photo showing may belong to this source
            return False
        self.viewer.close_playback()
        self.grid_source.clear()
        self.grid.set_data_source(self.grid_source)  # also drops queued thumbnail loads
        self.thumbnails.posters.stop()
        self.thumbnails.wait()  # no thumbnail is written into the folder being removed
        self.people_thumbnails.wait()
        return True

    # --- state --------------------------------------------------------------------------

    @property
    def scanning(self) -> bool:
        """A scan is running, or waiting for a face run to pause."""
        return self.scan.thread is not None or self.scan.waiting

    @property
    def cleaning(self) -> bool:
        return self.cleanup.thread is not None

    @property
    def trashing(self) -> bool:
        return self.trash_thread is not None

    @property
    def busy(self) -> bool:
        """A library job is running: sources, albums and scanning are locked."""
        return self.scanning or self.cleaning or self.trashing

    @property
    def people_locked(self) -> bool:
        """People edits are locked: while ``busy``, and while a group step writes its results."""
        return self.busy or self.faces.applying

    def update_actions(self) -> None:
        idle = not self.busy
        self.viewer.update_library_copy_action()
        self.add_action.setEnabled(idle)
        self.cleanup_action.setEnabled(not (self.scanning or self.faces.running or self.trashing))
        self.rescan_action.setEnabled(bool(self.sources) and idle)
        self.empty.button.setEnabled(idle)
        self._update_album_actions()
        self.trash_page.set_restore_allowed(idle and not self.faces.running)
        self.sidebar.rows["people"].setEnabled(not self.scanning)
        self.sidebar.rows["cleanup"].setEnabled(self.cleanup_action.isEnabled())
        for key in ("favorites", "recent", "places", "videos", "duplicates"):
            self.sidebar.rows[key].setEnabled(bool(self.sources))
        self.grid_page.info.favorite_button.setEnabled(idle)
        self.viewer.info_panel.favorite_button.setEnabled(idle)
        self.people_page.setEnabled(not self.scanning)
        self.face_groups.update_actions()

    # --- settings ---------------------------------------------------------------------------

    def open_log_folder(self) -> None:
        folder = paths.logs_dir(self.library_root)
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # --- shutdown -----------------------------------------------------------------------

    def closeEvent(self, event: QCloseEvent) -> None:
        self.closing = True
        if not self.viewer.close():
            self.closing = False
            if self._places_loading:
                self._refresh_places()
            event.ignore()
            return
        self._places_query.cancel()
        self.viewer.close_playback()
        self.thumbnails.posters.stop()
        self.trash_page.pause_previews(True)
        self.cleanup.stop()
        self.scan.stop()
        self.faces.stop()
        self.face_groups.stop()
        if self.trash_thread is not None:
            self.trash_thread.requestInterruption()
            self.trash_thread.wait()
        self.grid_source.wait()
        self._places_query.wait()
        for provider in (
            self.thumbnails,
            self.people_thumbnails,
            self.face_groups.crops,
            self.trash_page.previews,
        ):
            provider.reset()
            provider.wait()
        super().closeEvent(event)
