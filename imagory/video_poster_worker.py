"""Decode video posters outside the GUI process."""

from __future__ import annotations

import os
from contextlib import suppress
from multiprocessing.connection import Connection
from pathlib import Path

from imagory.thumbs import write_video_thumbnail


def run(connection: Connection) -> None:
    # Some multimedia backends write directly to the process streams.
    with suppress(OSError), open(os.devnull, "wb") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
    with connection:
        while True:
            try:
                source, destination = connection.recv()
            except EOFError:
                return
            try:
                success = write_video_thumbnail(Path(source), Path(destination))
            except (OSError, ValueError):
                success = False
            try:
                connection.send(success)
            except OSError:  # The parent closed the pipe while stopping the worker.
                return
