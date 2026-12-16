"""The Albums page and album edits (PRD §8.8): the page's tiles, the header's New album button,
and Rename and Delete of the album shown. Edits are locked while a scan or a cleanup runs."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu

from imagory import db
from imagory.ui.albums import (
    counted,
    create_album_interactive,
    delete_album_interactive,
    rename_album_interactive,
)
from imagory.ui.albums_page import AlbumsPage, NewAlbumButton
from imagory.ui.page_header import PageHeader
from imagory.ui.photo_grid import ThumbnailProvider

if TYPE_CHECKING:
    from imagory.ui.main_window.window import MainWindow


class AlbumsController:
    def __init__(self, window: MainWindow) -> None:
        self.window = window
        self.rename_action = QAction("Rename album…", window)
        self.rename_action.triggered.connect(lambda: self.rename(window.album))
        self.delete_action = QAction("Delete album…", window)
        self.delete_action.triggered.connect(lambda: self.delete(window.album))
        self.pin_action = QAction("Pin to sidebar", window)
        self.pin_action.triggered.connect(lambda: self.toggle_pin(window.album))

    def attach(
        self, thumbnails: ThumbnailProvider, header: PageHeader, grid_actions: Iterable[QAction]
    ) -> None:
        """Build the page and add the header's album buttons. ``grid_actions`` are the Photos
        ⋯ entries, which an album's ⋯ offers too."""
        self.page = AlbumsPage(thumbnails, self.window)
        self.page.albumRequested.connect(self.window.show_album)
        self.page.newRequested.connect(self.create)
        self.page.renameRequested.connect(self.rename)
        self.page.pinRequested.connect(self.toggle_pin)
        self.page.deleteRequested.connect(self.delete)
        self.rename_button = header.add_icon_button("pencil", "Rename album")
        self.rename_button.clicked.connect(self.rename_action.trigger)
        self.new_button = NewAlbumButton(header)
        self.new_button.clicked.connect(self.create)
        header.add_page_widget(self.new_button)
        self.album_menu = QMenu(self.window)
        self.album_menu.addActions(list(grid_actions))
        self.album_menu.addSeparator()
        self.album_menu.addActions([self.rename_action, self.pin_action, self.delete_action])

    def refresh(self, albums: list[db.Album] | None = None) -> None:
        """Show the albums and their covers as the database has them now."""
        conn = self.window.conn
        covers = db.album_covers(conn)
        if albums is None:
            albums = db.list_albums(conn)
        self.page.set_albums([(album, covers.get(album.id)) for album in albums])

    def update_header(self, header: PageHeader, *, on_page: bool, in_album: bool) -> None:
        """Fit the header to the Albums page or to one album's photos, and hide the album
        buttons elsewhere."""
        self.new_button.setVisible(on_page)
        self.rename_button.setVisible(in_album)
        if on_page:
            header.set_title("Albums", counted(len(self.page.tiles()), "album"))
            header.set_menu(None)
        elif in_album:
            self.pin_action.setText(
                "Unpin from sidebar" if self.window.album.pinned else "Pin to sidebar"
            )
            header.set_title(self.window.album.name, breadcrumb="Albums")
            header.set_menu(self.album_menu)

    def update_actions(self) -> None:
        idle = not self.window.busy
        for edit in (
            self.new_button,
            self.rename_button,
            self.rename_action,
            self.pin_action,
            self.delete_action,
        ):
            edit.setEnabled(idle)
        self.page.set_editable(idle)

    # --- edits --------------------------------------------------------------------------

    def create(self) -> None:
        if self.window.busy:
            return
        if create_album_interactive(self.window.conn, self.window) is not None:
            self._changed()

    def rename(self, album: db.Album) -> None:
        if self.window.busy:
            return
        if rename_album_interactive(self.window.conn, album, self.window):
            self._changed()

    def toggle_pin(self, album: db.Album | None) -> None:
        if self.window.busy or album is None:
            return
        db.set_album_pinned(self.window.conn, album.id, not album.pinned)
        self._changed()

    def delete(self, album: db.Album) -> None:
        window = self.window
        if window.busy or not delete_album_interactive(window.conn, album, window):
            return
        if window.album is not None and window.album.id == album.id:
            window.show_albums_page()  # not on to All photos
        self._changed()

    def _changed(self) -> None:
        self.window.sync_current_album()
        self.window.refresh_sidebar()
