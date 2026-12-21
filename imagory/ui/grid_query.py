"""Read grid rows and counts without holding up the event loop."""

from __future__ import annotations

import contextlib
import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path
from threading import Event

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from imagory import db

log = logging.getLogger(__name__)


class _QuerySignals(QObject):
    loaded = Signal(int, object)  # token, result (None on failure)


Fetch = Callable[[sqlite3.Connection], object]


class _QueryTask(QRunnable):
    """Runs ``fetch`` with its own connection. Read-only."""

    def __init__(self, signals: _QuerySignals, db_file: Path, fetch: Fetch, token: int):
        super().__init__()
        self.signals = signals
        self.db_file = db_file
        self.fetch = fetch
        self.token = token
        self.cancelled = Event()

    def run(self) -> None:
        try:
            uri = db.sqlite_file_uri(self.db_file.absolute(), "mode=ro")
            with contextlib.closing(sqlite3.connect(uri, uri=True)) as conn:
                conn.row_factory = sqlite3.Row
                conn.set_progress_handler(self.cancelled.is_set, 1000)
                with db.read_snapshot(conn):
                    result = self.fetch(conn)
        except Exception:
            if self.cancelled.is_set():
                return
            log.exception("Could not load the library view")
            result = None
        # The query object may have been destroyed while this task ran (shutdown).
        if not self.cancelled.is_set():
            with contextlib.suppress(RuntimeError):
                self.signals.loaded.emit(self.token, result)


class GridQuery(QObject):
    """Runs grid queries on a pool thread and reports each result through ``loaded``.

    Pool threads are reused rather than created and deleted per query: deleting a
    finished ``QThread`` subclass crashed now and then ("pure virtual method called",
    see docs/archive/issues.md).
    """

    loaded = Signal(int, object)  # token, result (None on failure)

    def __init__(self, db_file: Path, parent=None) -> None:
        super().__init__(parent)
        self._db_file = db_file
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._signals = _QuerySignals()
        self._signals.loaded.connect(self.loaded)
        self._cancelled: Event | None = None

    def start(self, fetch: Fetch, token: int) -> None:
        """Run ``fetch(conn)`` on the pool thread; ``loaded`` reports its rows with ``token``.

        ``fetch`` gets a fresh connection of its own and must only read.
        """
        self.cancel()
        task = _QueryTask(self._signals, self._db_file, fetch, token)
        self._cancelled = task.cancelled
        self._pool.start(task)

    def cancel(self) -> None:
        """Drop queued work and interrupt SQLite reads for a superseded view."""
        if self._cancelled is not None:
            self._cancelled.set()
        self._pool.clear()

    def wait(self) -> None:
        self._pool.waitForDone()
