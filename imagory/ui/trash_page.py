"""A square thumbnail grid for the files in the library's trash folder."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, QFileSystemWatcher, Qt, Signal
from PySide6.QtGui import QAction, QHideEvent, QImage, QKeySequence, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from imagory import paths
from imagory.media import VIDEO_EXTENSIONS
from imagory.thumbs import THUMB_SIZE
from imagory.trash import preview_content_hash, trash_record_times
from imagory.ui import theme
from imagory.ui.grid_layout import DayKey
from imagory.ui.icons import button_icon
from imagory.ui.images import load_qimage
from imagory.ui.info_panel import open_folder
from imagory.ui.photo_grid import PADDING, PhotoGrid
from imagory.ui.poster_thumbnails import PosterThumbnails
from imagory.ui.video_posters import VideoPoster

log = logging.getLogger(__name__)


class _TrashThumbnails(PosterThumbnails):
    def __init__(self, folder: Path, parent: QWidget) -> None:
        self.folder = folder
        self.thumbs_root = paths.thumbs_dir(folder.parent)
        ratio = parent.devicePixelRatioF()
        self.size = (round(THUMB_SIZE * ratio),) * 2
        super().__init__(
            self._load_preview,
            key=lambda name: name,
            load_poster=self._load_image,
            device_pixel_ratio=ratio,
            cache_items=256,
            parent=parent,
        )

    def is_video(self, item: object) -> bool:
        return isinstance(item, str) and Path(item).suffix.lower() in VIDEO_EXTENSIONS

    def thumbnail(self, index: int, item: object) -> QPixmap | None:
        if self.is_video(item):
            return self.video_thumbnail(index, item)
        return super().thumbnail(index, item)

    def _load_image(self, path: Path) -> QImage:
        return load_qimage(path, self.size, shrink_to_fit=True)

    def _load_preview(self, name: object) -> QImage | VideoPoster:
        if not isinstance(name, str):
            return QImage()
        path = self.folder / name
        if (
            self.folder.is_symlink()
            or self.folder.is_junction()
            or path.is_symlink()
            or not path.is_file()
        ):
            return QImage()
        if self.is_video(name):
            return self.load_video(path, self.thumbs_root, preview_content_hash(path))
        return self._load_image(path)


class _TrashFiles:
    def __init__(self) -> None:
        self.names: list[str] = []

    def day_counts(self) -> list[tuple[DayKey, int]]:
        return [(None, len(self.names))] if self.names else []

    def aspects(self) -> list[float]:
        return [1.0] * len(self.names)

    def item(self, index: int) -> str:
        return self.names[index]

    def tooltip(self, index: int) -> str:
        return self.item(index)


class TrashPage(QWidget):
    changed = Signal()

    def __init__(self, folder: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.folder = folder
        self._source = _TrashFiles()
        self.files = PhotoGrid(self, square=True, select_on_click=True)
        self.files.setAccessibleName("Trash files")
        self.previews = _TrashThumbnails(folder, self)
        self.files.set_provider(self.previews)
        self.files.set_data_source(self._source)
        self.files.set_empty_text("Trash is empty")
        self.restore_hint = QLabel(self)
        self.restore_hint.setObjectName("muted")
        self.restore_hint.setWordWrap(True)
        self.restore_hint.setContentsMargins(PADDING, 4, PADDING, 8)
        self.restore_results = QPushButton("View restore results", self)
        self.restore_results.clicked.connect(self._open_restore_result)
        self.restore_results.hide()
        self._restore_result: Callable[[], object] | None = None
        self.restore_totals = QLabel(self)
        self.restore_totals.setObjectName("muted")

        self.open_button = QPushButton("Open trash folder", self)
        self.open_button.setEnabled(False)
        self.open_button.clicked.connect(self._open_folder)
        self.restore_button = QPushButton("Restore to source", self)
        self.select_all_action, self.select_all_button = self._selection_control(
            "Select all", QKeySequence.StandardKey.SelectAll, self.files.select_all
        )
        self.clear_selection_action, self.clear_selection_button = self._selection_control(
            "Clear selection", Qt.Key.Key_Escape, self.files.clear_selection
        )
        self._tint()
        self._restorable: set[str] = set()
        self._restore_allowed = True
        self.files.selection_changed.connect(self._update_restore_button)
        self._update_restore_button()
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(self.refresh)
        self._read_failed = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        controls = QHBoxLayout()
        controls.setContentsMargins(PADDING, 0, PADDING, 0)
        controls.addWidget(self.select_all_button)
        controls.addWidget(self.clear_selection_button)
        controls.addStretch(1)
        layout.addLayout(controls)
        layout.addWidget(self.files, 1)
        layout.addWidget(self.restore_hint)

    def _selection_control(self, label, key, slot) -> tuple[QAction, QPushButton]:
        action = QAction(label, self)
        action.setShortcut(QKeySequence(key))
        action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        action.triggered.connect(slot)
        self.addAction(action)
        button = QPushButton(label, self)
        button.setProperty("variant", "secondary")
        button.setToolTip(f"{label} ({action.shortcut().toString()})")
        button.clicked.connect(action.trigger)
        action.changed.connect(lambda: button.setEnabled(action.isEnabled()))
        return action, button

    def _tint(self) -> None:
        t = theme.tokens()
        self.open_button.setIcon(button_icon("folder-open", t.text, t.text_disabled))
        self.restore_button.setIcon(button_icon("action-restore", t.text, t.text_disabled))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange) and hasattr(
            self, "restore_button"
        ):
            self._tint()

    def item(self, index: int) -> str:
        return self._source.item(index)

    def refresh(self) -> None:
        """Read the directory again so changes made in the file manager appear here."""
        names: list[str] = []
        available = False
        self._read_failed = False
        try:
            if self.folder.is_symlink() or self.folder.is_junction():
                raise OSError("The trash folder is a link")
            with os.scandir(self.folder) as entries:
                names = [entry.name for entry in entries if entry.is_file(follow_symlinks=False)]
            available = True
        except FileNotFoundError:
            pass  # Imagory creates the folder on first use.
        except OSError as exc:
            log.warning("Could not list trash folder %s: %s", self.folder, exc)
            self._read_failed = True

        watched = str(self.folder) in self._watcher.directories()
        if available and not watched:
            self._watcher.addPath(str(self.folder))
        elif watched and not available:
            self._watcher.removePath(str(self.folder))
        record_times = trash_record_times(self.folder) if available else {}
        self._restorable = set(record_times)
        names.sort(
            key=lambda name: (
                name not in record_times,
                -record_times.get(name, 0),
                name.casefold(),
                name,
            )
        )
        if names != self._source.names:
            selected = set(self._selected_names())
            old_current = self.files.current_index()
            current_name = self.item(old_current) if old_current >= 0 else None
            self._source.names = names
            self.files.reload()
            self.files.select_indexes(i for i, name in enumerate(names) if name in selected)
            if current_name in names:
                self.files.set_current_index(names.index(current_name))
        else:
            self.previews.reset()
            self.files.viewport().update()
        self.files.set_empty_text(
            "Could not read the trash folder." if self._read_failed else "Trash is empty"
        )
        self.open_button.setEnabled(available)
        self._update_restore_button()
        self.changed.emit()

    def _selected_names(self) -> list[str]:
        return [self.item(index) for index in self.files.selected_indexes()]

    def selected_for_restore(self) -> list[str]:
        return (
            [name for name in self._selected_names() if name in self._restorable]
            if self._restore_allowed
            else []
        )

    def set_restore_allowed(self, allowed: bool) -> None:
        self._restore_allowed = allowed
        self._update_restore_button()

    def set_restore_result(self, result: Callable[[], object] | None) -> None:
        self._restore_result = result
        self._update_restore_button()
        self.changed.emit()

    def has_restore_result(self) -> bool:
        return self._restore_result is not None

    def _open_restore_result(self) -> None:
        if self._restore_result is not None:
            self._restore_result()

    def pause_previews(self, paused: bool) -> bool:
        if paused:
            self.previews.cancel_pending()
        released = self.previews.posters.set_paused(paused)
        self.files.set_provider(None if paused else self.previews)
        return released

    def hideEvent(self, event: QHideEvent) -> None:
        self.previews.cancel_pending()
        super().hideEvent(event)

    def _update_restore_button(self) -> None:
        names = self._selected_names()
        can_select_more = len(names) < self.files.count()
        if self.select_all_button.hasFocus() and not can_select_more and names:
            self.clear_selection_action.setEnabled(True)
            self.clear_selection_button.setFocus()
        elif self.clear_selection_button.hasFocus() and not names and can_select_more:
            self.select_all_action.setEnabled(True)
            self.select_all_button.setFocus()
        self.select_all_action.setEnabled(can_select_more)
        self.clear_selection_action.setEnabled(bool(names))
        known = sum(name in self._restorable for name in names)
        unknown = len(names) - known
        self.restore_totals.setText(
            f"{len(names):,} selected, {known:,} with a saved location" if names else ""
        )
        self.restore_button.setEnabled(self._restore_allowed and known > 0)
        notes = []
        if names and not self._restore_allowed and known:
            notes.append("Restore is available when the current library task finishes.")
        if unknown:
            files = "1 file has" if unknown == 1 else f"{unknown:,} files have"
            notes.append(
                f"{files} no saved source location and will stay in Trash. Use Open trash folder."
            )
        if self._restore_result is not None:
            notes.append("Some files could not be restored. Check the results before trying again.")
        hint = "\n".join(notes)
        self.restore_hint.setText(hint)
        self.restore_hint.setVisible(bool(hint))
        self.restore_button.setToolTip(
            hint
            or (
                "Move selected files back to their sources."
                if names
                else "Select files to restore."
            )
        )

    def file_count(self) -> int | None:
        return None if self._read_failed else self.files.count()

    def count_text(self) -> str:
        count = self.file_count()
        return "" if count is None else f"{count:,} {'file' if count == 1 else 'files'}"

    def _open_folder(self) -> None:
        if self.folder.is_dir() and not (self.folder.is_symlink() or self.folder.is_junction()):
            open_folder(self.folder)
        else:
            self.refresh()
