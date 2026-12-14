"""Generate visible videos' missing posters in a disposable process."""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from imagory import thumbs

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
        self._process = QProcess(self)
        self._process.setStandardOutputFile(QProcess.nullDevice())
        self._process.setStandardErrorFile(QProcess.nullDevice())
        self._process.finished.connect(self._finished)
        self._process.errorOccurred.connect(self._process_error)
        self._timeout = QTimer(self, singleShot=True, interval=12_000)
        self._timeout.timeout.connect(self._process.kill)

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
        self._timeout.stop()
        if self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()
            self._process.waitForFinished(500)

    def _start_next(self) -> None:
        if self._active is not None or not self._queued:
            return
        if self._process.state() != QProcess.ProcessState.NotRunning:
            return
        poster, _ = self._queued.pop(next(iter(self._queued)))
        self._active = poster
        args = [] if getattr(sys, "frozen", False) else ["-m", "imagory"]
        args.extend(("--video-poster", str(poster.source), str(poster.destination)))
        self._timeout.start()
        self._process.start(sys.executable, args)

    def _process_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._finish(False)

    def _finished(self, status: int, exit_status: QProcess.ExitStatus) -> None:
        if exit_status == QProcess.ExitStatus.CrashExit and self._active is not None:
            log.warning("Video thumbnail worker stopped while reading %s", self._active.source)
        self._finish(status == 0 and exit_status == QProcess.ExitStatus.NormalExit)

    def _finish(self, success: bool) -> None:
        self._timeout.stop()
        poster, self._active = self._active, None
        if poster is not None:
            self.ready.emit(poster.destination, success)
        self._start_next()
