"""Face work off the main thread: the face thread, which runs one detection run and is the
only writer of face data while it does (docs/face-recognition.md, "Process and threads"),
and the slow reads and deletes the Face recognition dialog runs on its own worker.

Pause lets the batch in progress finish and be committed. Closing the app kills the helper
instead; the batch in flight is lost and the next run does it again.
"""

from __future__ import annotations

import logging
import os
import shutil
import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from imagory import db, paths
from imagory.faces import client, pipeline

log = logging.getLogger(__name__)

# Photos are shrunk to this longest edge before detection (one pass until the eval says
# otherwise).
MAX_EDGE = 1024
HELPER_LOG = "faces-helper.log"

# Settings
ACTIVE_MODEL = "faces.active_model"  # the model the library's face data comes from
FIRST_RUN_DONE = "faces.first_run_done"  # once set, a run follows every completed scan
LOW_IMPACT = "faces.low_impact"


def helper_threads(low_impact: bool) -> int:
    """CPU count minus one, halved for Low impact; at least one."""
    threads = max(1, (os.cpu_count() or 2) - 1)
    return max(1, threads // 2) if low_impact else threads


def read_counts(library_root: Path, model_id: str) -> db.FaceCounts:
    """The model's counts, on a connection of its own (slow on a large library)."""
    conn = db.connect(paths.db_path(library_root))
    try:
        return db.face_counts(conn, model_id)
    finally:
        conn.close()


def delete_all_face_data(library_root: Path) -> list[str]:
    """Delete every face, face run and face crop, and the people only faces created; returns
    their names. The face crops are Imagory's own files in ``thumbs/faces/`` in the data
    folder, never the user's."""
    conn = db.connect(paths.db_path(library_root))
    try:
        with db.transaction(conn):
            names = db.delete_all_face_data(conn)
            # No automatic run brings the data back; the next Find faces starts afresh.
            db.delete_setting(conn, FIRST_RUN_DONE)
            db.delete_setting(conn, ACTIVE_MODEL)
    finally:
        conn.close()
    shutil.rmtree(paths.face_crops_dir(library_root), ignore_errors=True)
    return names


class FacesThread(QThread):
    progressed = Signal(object)  # db.FaceCounts
    succeeded = Signal(object)  # pipeline.RunResult
    failed = Signal(str)  # a message for the user

    def __init__(
        self,
        library_root: Path,
        command: list[str],
        model_id: str,
        threads: int,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._root = library_root
        self.command = [*command, "--threads", str(threads)]
        self.model_id = model_id
        self._stop = threading.Event()
        self._killed = False
        self._helper: client.Helper | None = None

    def pause(self) -> None:
        """Stop after the batch in progress, which is committed."""
        self._stop.set()

    @property
    def pause_requested(self) -> bool:
        return self._stop.is_set()

    def kill(self) -> None:
        """Stop now (the app is closing): kill the helper, losing the batch in flight."""
        self._killed = True
        self._stop.set()
        helper = self._helper
        if helper is not None:
            helper.kill()

    def run(self) -> None:
        conn = db.connect(paths.db_path(self._root))  # sqlite connections belong to one thread
        try:
            logs = paths.logs_dir(self._root)
            logs.mkdir(parents=True, exist_ok=True)
            self._helper = client.Helper(self.command, logs / HELPER_LOG)
            try:
                result = pipeline.run_detection(
                    conn,
                    self._helper,
                    self.model_id,
                    paths.face_crops_dir(self._root),
                    MAX_EDGE,
                    self._stop.is_set,
                    self.progressed.emit,
                )
            finally:
                self._helper.close()
            self.succeeded.emit(result)
        except client.HelperError as exc:
            if self._killed:  # the app killed it on close: an expected stop
                log.info("Face run stopped: the app is closing")
            else:
                log.warning("Face run failed: %s", exc)
                self.failed.emit(str(exc))
        except Exception as exc:  # never crash the app; the window shows the message
            log.exception("Face run failed")
            self.failed.emit(str(exc) or exc.__class__.__name__)
        finally:
            conn.close()
