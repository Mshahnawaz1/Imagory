"""Keep file moves off the GUI thread, including copies between drives."""

import logging
import sqlite3
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import QThread

from imagory import db, paths
from imagory.trash import TrashResult, move_to_trash

log = logging.getLogger(__name__)


class TrashThread(QThread):
    def __init__(
        self,
        library_root: Path,
        photo_ids: list[int],
        parent=None,
        *,
        copy_ids: set[int] | None = None,
    ) -> None:
        super().__init__(parent)
        self.library_root = library_root
        self.photo_ids = photo_ids
        self.copy_ids = copy_ids
        self.result = TrashResult()

    def run(self) -> None:
        try:
            with closing(db.connect(paths.db_path(self.library_root))) as conn:
                self.result = move_to_trash(
                    conn,
                    self.library_root,
                    self.photo_ids,
                    copy_ids=self.copy_ids,
                    cancelled=self.isInterruptionRequested,
                )
        except (OSError, sqlite3.Error) as exc:
            log.exception("Move to trash stopped")
            self.result.errors.append(str(exc))
