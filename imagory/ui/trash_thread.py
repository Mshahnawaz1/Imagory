"""Keep file moves off the GUI thread, including copies between drives."""

import logging
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import QThread

from imagory import db, paths
from imagory.trash import TrashResult, move_to_trash, restore_from_trash

log = logging.getLogger(__name__)


class TrashThread(QThread):
    def __init__(
        self,
        library_root: Path,
        photo_ids: list[int] | None = None,
        parent=None,
        *,
        copy_ids: set[int] | None = None,
        restore_names: list[str] | None = None,
        wait_for_previews: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.library_root = library_root
        self.photo_ids = photo_ids or []
        self.copy_ids = copy_ids
        self.restore_names = restore_names
        self.wait_for_previews = wait_for_previews
        self.result = TrashResult()

    def run(self) -> None:
        try:
            with closing(db.connect(paths.db_path(self.library_root))) as conn:
                if self.restore_names is None:
                    self.result = move_to_trash(
                        conn,
                        self.library_root,
                        self.photo_ids,
                        copy_ids=self.copy_ids,
                        cancelled=self.isInterruptionRequested,
                    )
                else:
                    if self.wait_for_previews is not None:
                        self.wait_for_previews()
                    self.result = restore_from_trash(
                        conn,
                        self.library_root,
                        self.restore_names,
                        cancelled=self.isInterruptionRequested,
                    )
        except (OSError, sqlite3.Error) as exc:
            log.exception("Trash operation stopped")
            self.result.errors.append(str(exc))
