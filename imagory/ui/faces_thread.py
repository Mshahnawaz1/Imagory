"""Face work off the main thread: the face thread, which runs one detection run and then a
group step and is the only writer of face data while it does (docs/face-recognition.md,
"Process and threads"); the thread that ranks Review suggestions, which writes nothing; and
the slow reads and deletes the Face recognition dialog runs on its own worker.

Pause gives the batch in progress time to finish and skips the group step. If the helper
doesn't answer promptly, or the app closes, the helper is stopped. The next run retries
any unfinished work.
"""

from __future__ import annotations

import contextlib
import logging
import os
import shutil
import threading
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from imagory import db, paths
from imagory.faces import client, grouping, pipeline

log = logging.getLogger(__name__)

# Photos are shrunk to this longest edge before detection (one pass until the eval says
# otherwise).
MAX_EDGE = 1024
HELPER_LOG = "faces-helper.log"
HELPER_LOG_MAX = 1_000_000  # bytes; a bigger log is moved aside before the next helper
PAUSE_GRACE_SECONDS = 3.0

# Settings
ACTIVE_MODEL = "faces.active_model"  # the model the library's face data comes from
FIRST_RUN_DONE = "faces.first_run_done"  # once set, Re-group is offered
LOW_IMPACT = "faces.low_impact"


def helper_threads(low_impact: bool) -> int:
    """CPU count minus one, halved for Low impact; at least one."""
    threads = max(1, (os.cpu_count() or 2) - 1)
    return max(1, threads // 2) if low_impact else threads


def read_counts(library_root: Path, model_id: str, source_id: int) -> db.FaceCounts:
    """The model's counts for one source, on a connection of its own (slow on a large
    library)."""
    conn = db.connect(paths.db_path(library_root))
    try:
        return db.face_counts(conn, model_id, source_id)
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


def _start_helper(
    library_root: Path,
    command: list[str],
    *,
    on_started: Callable[[client.Helper], None] | None = None,
) -> client.Helper:
    logs = paths.logs_dir(library_root)
    logs.mkdir(parents=True, exist_ok=True)
    log_file = logs / HELPER_LOG
    with contextlib.suppress(OSError):  # no log yet, or another helper holds it (Windows)
        if log_file.stat().st_size > HELPER_LOG_MAX:
            log_file.replace(log_file.with_name(f"{HELPER_LOG}.1"))
    return client.Helper(command, log_file, on_started=on_started)


class FacesThread(QThread):
    """A detection run, then, unless it was paused, a group step on the same helper."""

    progressed = Signal(object)  # db.FaceCounts
    succeeded = Signal(object)  # pipeline.RunResult, when detection has ended
    grouping = Signal()  # the group step has started
    applying = Signal(bool)  # the group step's results are being written (people edits locked)
    grouped = Signal(object)  # grouping.GroupingResult
    failed = Signal(str)  # a message for the user

    def __init__(
        self,
        library_root: Path,
        command: list[str],
        model_id: str,
        source_id: int | None,
        threads: int,
        thresholds: Mapping[str, float],
        regroup: bool = False,
        parent=None,
    ) -> None:
        """Detection covers one source. A manual re-group skips detection."""
        super().__init__(parent)
        self._root = library_root
        self.command = [*command, "--threads", str(threads)]
        self.model_id = model_id
        self.source_id = source_id
        self.thresholds = thresholds
        self.regroup = regroup
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._grouping = regroup
        self._pause_timer: threading.Timer | None = None
        self._interrupt = False
        self._killed = False
        self._helper: client.Helper | None = None

    def pause(self) -> bool:
        """Request a pause during detection, with a deadline for the in-flight batch."""
        with self._lock:
            if self._grouping or self._interrupt or self._stop.is_set():
                return False
            self._stop.set()
            timer = threading.Timer(PAUSE_GRACE_SECONDS, self._interrupt_helper)
            self._pause_timer = timer
            timer.start()
            return True

    @property
    def pause_requested(self) -> bool:
        return self._stop.is_set()

    def kill(self) -> None:
        """Stop now (the app is closing): kill the helper, losing the batch in flight."""
        self._killed = True
        self._stop.set()
        self._interrupt_helper()

    def _interrupt_helper(self) -> None:
        with self._lock:
            self._interrupt = True
            helper = self._helper
        if helper is not None:
            helper.kill()

    def _helper_started(self, helper: client.Helper) -> None:
        with self._lock:
            self._helper = helper
            interrupted = self._interrupt
        if interrupted:
            helper.kill()

    def run(self) -> None:
        try:
            conn = db.connect(paths.db_path(self._root))  # connections belong to one thread
            try:
                helper = _start_helper(self._root, self.command, on_started=self._helper_started)
                try:
                    self._run(conn, helper)
                finally:
                    helper.close()
            finally:
                conn.close()
        except client.HelperError as exc:
            if self._killed:  # the app killed it on close: an expected stop
                log.info("Face run stopped: the app is closing")
            elif self.pause_requested:
                self.succeeded.emit(pipeline.RunResult(0, 0, 0, stopped=True))
            else:
                log.warning("Face run failed: %s", exc)
                self.failed.emit(str(exc))
        except Exception as exc:  # never crash the app; the window shows the message
            log.exception("Face run failed")
            self.failed.emit(str(exc) or exc.__class__.__name__)
        finally:
            with self._lock:
                self._interrupt = True
                self._helper = None
                timer = self._pause_timer
            if timer is not None:
                timer.cancel()
                timer.join()

    def _run(self, conn, helper: client.Helper) -> None:
        if not self.regroup:
            result = pipeline.run_detection(
                conn,
                helper,
                self.model_id,
                paths.face_crops_dir(self._root),
                MAX_EDGE,
                self._stop.is_set,
                self.progressed.emit,
                self.source_id,
            )
            with self._lock:
                # Once grouping begins, Pause can't interrupt the grouping transaction.
                paused = self._stop.is_set()
                self._grouping = not paused
            if self._killed:
                return
            self.succeeded.emit(replace(result, stopped=paused))
            if paused:
                return
        elif self._stop.is_set():
            return
        self.grouping.emit()
        self.grouped.emit(
            grouping.run_grouping(
                conn, helper, self.model_id, self.thresholds, self.regroup, self.applying.emit
            )
        )


class SimilarThread(QThread):
    """Ranks the faces that may be one person, for Review suggestions, on a helper of its
    own. It only reads the database."""

    ranked = Signal(list)  # [(db.FaceCrop, score)], best first
    failed = Signal(str)  # a message for the user

    def __init__(
        self,
        library_root: Path,
        command: list[str],
        model_id: str,
        person_id: int,
        min_score: float,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._root = library_root
        self.command = command
        self.model_id = model_id
        self.person_id = person_id
        self.min_score = min_score
        self._helper: client.Helper | None = None

    def kill(self) -> None:
        """Stop now (the app is closing): kill the helper; ``failed`` follows."""
        helper = self._helper
        if helper is not None:
            helper.kill()

    def run(self) -> None:
        conn = db.connect(paths.db_path(self._root))
        try:
            faces = db.review_faces(conn, self.person_id, self.model_id)
            self._helper = helper = _start_helper(self._root, self.command)
            try:
                matches = grouping.rank_similar(helper, self.model_id, faces, self.min_score)
            finally:
                helper.close()
            scores = dict(matches)
            crops = db.face_crops(conn, [face_id for face_id, _ in matches])
            self.ranked.emit([(crop, scores[crop.face_id]) for crop in crops])
        except client.HelperError as exc:
            log.warning("Ranking suggestions failed: %s", exc)
            self.failed.emit(str(exc))
        except Exception as exc:  # never crash the app; the window shows the message
            log.exception("Ranking suggestions failed")
            self.failed.emit(str(exc) or exc.__class__.__name__)
        finally:
            conn.close()
