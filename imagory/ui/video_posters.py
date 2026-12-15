"""Generate visible videos' missing posters in a disposable process."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from multiprocessing import get_context
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from imagory import thumbs
from imagory.video_poster_worker import run

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class VideoPoster:
    source: Path
    destination: Path

    @classmethod
    def for_file(cls, source: Path, root: Path, content_hash: str | None) -> VideoPoster:
        digest = content_hash or thumbs.hash_file(source)
        return cls(source, thumbs.video_thumb_path(root, digest))


class VideoPosters(QObject):
    ready = Signal(object, bool)  # destination, success

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self._queued: dict[Path, tuple[VideoPoster, set[QObject]]] = {}
        self._active: VideoPoster | None = None
        self._paused = False
        self._process: BaseProcess | None = None
        self._connection: Connection | None = None
        self._poll = QTimer(self, interval=10)
        self._poll.timeout.connect(self._read_result)
        self._timeout = QTimer(self, singleShot=True, interval=12_000)
        self._timeout.timeout.connect(self._worker_failed)
        self._idle = QTimer(self, singleShot=True, interval=15_000)
        self._idle.timeout.connect(self.stop)

    def request(self, poster: VideoPoster, owner: QObject) -> None:
        key = poster.destination
        if self._active is not None and self._active.destination == key:
            return
        self._queued.setdefault(key, (poster, set()))[1].add(owner)
        self._start_next()

    def discard(self, owner: QObject) -> None:
        """Drop queued work this view no longer needs."""
        for key, (_, owners) in list(self._queued.items()):
            owners.discard(owner)
            if not owners:
                del self._queued[key]

    def stop(self) -> None:
        """Release source files before changing libraries or closing the app."""
        self._queued.clear()
        self._active = None
        self._poll.stop()
        self._timeout.stop()
        self._idle.stop()
        self._stop_worker()

    def set_paused(self, paused: bool) -> bool:
        """Defer work during file moves and report whether the decoder has stopped."""
        if self._paused != paused:
            self._paused = paused
            if paused:
                self.stop()
            else:
                self._start_next()
        return self._process is None or not self._process.is_alive()

    def _start_next(self) -> None:
        if self._paused or self._active is not None:
            return
        if not self._queued:
            if self._process is not None:
                self._idle.start()
            return
        self._idle.stop()
        # A stop can return while the OS still owns the worker. Wait for it before
        # opening another decoder or allowing it to replace the same cache files.
        if self._connection is None and self._process is not None and self._process.is_alive():
            self._poll.start()
            return
        self._active, _ = self._queued.pop(next(iter(self._queued)))
        try:
            connection = self._worker_connection()
            connection.send((str(self._active.source), str(self._active.destination)))
        except OSError:
            self._worker_failed()
            return
        self._timeout.start()
        self._poll.start()

    def _worker_connection(self) -> Connection:
        if self._connection is not None and self._process is not None and self._process.is_alive():
            return self._connection
        self._stop_worker()
        # Spawn and pass an inherited pipe, as used by the scanner. This also works
        # when the Windows GUI build has no standard input or output streams.
        context = get_context("spawn")
        connection, child = context.Pipe()
        process = context.Process(target=run, args=(child,), daemon=True)
        try:
            process.start()
        except OSError:
            connection.close()
            raise
        finally:
            child.close()
        self._process, self._connection = process, connection
        return connection

    def _read_result(self) -> None:
        connection = self._connection
        if connection is None:
            if self._process is None or not self._process.is_alive():
                self._poll.stop()
                self._start_next()
            return
        try:
            if connection.poll():
                self._finish(connection.recv())
        except (OSError, EOFError):
            self._worker_failed()

    def _stop_worker(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None
        process = self._process
        if process is None:
            return
        if process.is_alive():
            try:
                process.kill()
            except OSError as exc:
                log.warning("Could not stop video thumbnail worker: %s", exc)
        process.join(0.5)
        if process.is_alive():
            log.warning("Video thumbnail worker did not exit within 500 ms")
            return
        process.close()
        self._process = None

    def _worker_failed(self) -> None:
        if self._active is not None:
            log.warning("Video thumbnail worker stopped while reading %s", self._active.source)
        self._stop_worker()
        self._finish(False)

    def _finish(self, success: bool) -> None:
        self._timeout.stop()
        self._poll.stop()
        poster, self._active = self._active, None
        if poster is not None:
            self.ready.emit(poster.destination, success)
        self._start_next()
