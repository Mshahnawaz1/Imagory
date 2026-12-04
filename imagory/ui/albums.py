"""Album dialogs (PRD §8.8): create, rename and delete an album, and add photos to one.

The dialogs work on a database connection and photo ids only. They never touch photo files.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from imagory import db

_ID_ROLE = Qt.ItemDataRole.UserRole


def counted(n: int, noun: str) -> str:
    """ "1 album", "1,204 photos"."""
    return f"{n:,} {noun}" if n == 1 else f"{n:,} {noun}s"


def _label(album: db.Album) -> str:
    return f"{album.name}  ({counted(album.photo_count, 'photo')})"


def _ask_name(parent: QWidget, title: str, text: str = "") -> str | None:
    name, ok = QInputDialog.getText(parent, title, "Album name:", text=text)
    return name.strip() if ok and name.strip() else None


def create_album_interactive(conn: sqlite3.Connection, parent: QWidget) -> int | None:
    """Ask for a name and create the album; its id, or None if nothing was created."""
    name = _ask_name(parent, "New album")
    if name is None:
        return None
    try:
        return db.create_album(conn, name)
    except db.AlbumNameError as exc:
        QMessageBox.warning(parent, "New album", str(exc))
        return None


def rename_album_interactive(conn: sqlite3.Connection, album: db.Album, parent: QWidget) -> bool:
    """Ask for a new name; True if the album was renamed."""
    name = _ask_name(parent, "Rename album", album.name)
    if name is None or name == album.name:
        return False
    try:
        db.rename_album(conn, album.id, name)
    except db.AlbumNameError as exc:
        QMessageBox.warning(parent, "Rename album", str(exc))
        return False
    return True


def delete_album_interactive(conn: sqlite3.Connection, album: db.Album, parent: QWidget) -> bool:
    """Delete the album after a confirmation that the photos stay; True if it was deleted."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle("Delete album")
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(f"Delete the album “{album.name}”?")
    box.setInformativeText(
        "Only the album is removed. The photos stay in your library and on disk."
    )
    delete = box.addButton("Delete album", QMessageBox.ButtonRole.DestructiveRole)
    delete.setProperty("variant", "destructive")
    delete.style().polish(delete)  # it was styled before it had the property
    box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
    box.exec()
    confirmed = box.clickedButton() is delete
    box.deleteLater()
    if confirmed:
        db.delete_album(conn, album.id)
    return confirmed


class AddToAlbumDialog(QDialog):
    """Pick an existing album, or create one, and add the given photos to it.

    After the dialog is accepted, ``album_id``, ``added`` and ``already_present`` hold the
    result.
    """

    def __init__(
        self,
        conn: sqlite3.Connection,
        photo_ids: Sequence[int],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.conn = conn
        self.photo_ids = list(dict.fromkeys(photo_ids))
        self.album_id: int | None = None
        self.added = 0
        self.already_present = 0
        self.setWindowTitle("Add to album")
        self.resize(380, 340)

        self.list = QListWidget()
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.list.itemDoubleClicked.connect(lambda _item: self.accept())
        self.new_button = QPushButton("New album...")
        self.new_button.clicked.connect(self.create_album)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.ok_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok_button.setText("Add")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Add {counted(len(self.photo_ids), 'photo')} to:"))
        layout.addWidget(self.list)
        layout.addWidget(self.new_button)
        layout.addWidget(self.buttons)
        self.refresh()

    def refresh(self, select_id: int | None = None) -> None:
        self.list.clear()
        for album in db.list_albums(self.conn):
            item = QListWidgetItem(_label(album))
            item.setData(_ID_ROLE, album.id)
            self.list.addItem(item)
            if album.id == select_id:
                self.list.setCurrentItem(item)
        self._update_buttons()

    def _update_buttons(self) -> None:
        self.ok_button.setEnabled(bool(self.photo_ids) and self.list.currentItem() is not None)

    def create_album(self) -> None:
        album_id = create_album_interactive(self.conn, self)
        if album_id is not None:
            self.refresh(select_id=album_id)

    def accept(self) -> None:
        item = self.list.currentItem()
        if item is None or not self.photo_ids:
            return
        self.album_id = item.data(_ID_ROLE)
        self.added = db.add_photos_to_album(self.conn, self.album_id, self.photo_ids)
        self.already_present = len(self.photo_ids) - self.added
        text = f"Added {counted(self.added, 'photo')} to '{item.text().rsplit('  (', 1)[0]}'."
        if self.already_present:
            text += f"\n{counted(self.already_present, 'photo')} already in the album."
        QMessageBox.information(self, "Add to album", text)
        super().accept()
