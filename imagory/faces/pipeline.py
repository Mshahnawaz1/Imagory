"""A detection run: feeding photos to the faces helper in batches and saving what it finds
(docs/face-recognition.md, "Process and threads").

Run on the face thread, the only writer of face data during a run. Resume needs no saved
state: a photo is done once its ``face_scans`` row is committed, so the next run carries on
from the photos that have none.
"""

from __future__ import annotations

import logging
import sqlite3
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

from imagory import db
from imagory.faces import client
from imagory.faces.protocol import Detect, Detected, DetectItem

log = logging.getLogger(__name__)

BATCH_SIZE = 32
# One batch queued ahead, so the helper never waits while the app saves the previous one.
_IN_FLIGHT = 2


@dataclass(frozen=True)
class RunResult:
    photos: int  # photos looked at by this run, failed ones included
    faces: int
    errors: int
    stopped: bool


def run_detection(
    conn: sqlite3.Connection,
    helper: client.Helper,
    model_id: str,
    crops_dir: Path,
    max_edge: int,
    should_stop: Callable[[], bool],
    on_progress: Callable[[db.FaceCounts], None],
    source_id: int | None = None,
) -> RunResult:
    """Look for faces in every photo ``model_id`` hasn't looked at (in one source, if given),
    committing each batch,
    and record the run in ``face_runs``. When ``should_stop`` turns true, stop sending,
    save the batch in flight and return ``stopped=True``. A ``HelperError`` propagates with
    the batch in flight unsaved; the next run does it again."""
    run_id = db.start_face_run(conn, model_id, "detect")
    counts = db.face_counts(conn, model_id, source_id)
    on_progress(counts)
    batches = _batches(conn, model_id, crops_dir, max_edge, source_id)
    in_flight: deque[Detect] = deque()
    photos = faces = errors = 0
    stopped = False
    status = "failed"
    try:
        while True:
            while len(in_flight) < _IN_FLIGHT and not stopped:
                request = next(batches, None)
                if request is None:
                    break
                if should_stop():
                    stopped = True
                    break
                helper.send(request)
                in_flight.append(request)
            if not in_flight:
                break
            sent = in_flight.popleft()
            reply = _receive(helper, sent)
            with db.transaction(conn):
                db.save_detected(conn, model_id, reply.items)
            found = sum(len(item.faces) for item in reply.items if item.error is None)
            failed = _log_errors(sent, reply)
            photos += len(reply.items)
            faces += found
            errors += failed
            counts = replace(
                counts,
                done=counts.done + len(reply.items) - failed,
                errors=counts.errors + failed,
                faces=counts.faces + found,
            )
            on_progress(counts)
        status = "stopped" if stopped else "done"
    finally:
        db.finish_face_run(conn, run_id, status, photos, faces, errors)
        log.info(
            "Face run %s with %s: photos=%d faces=%d errors=%d",
            status,
            model_id,
            photos,
            faces,
            errors,
        )
    return RunResult(photos, faces, errors, stopped)


def _batches(
    conn: sqlite3.Connection,
    model_id: str,
    crops_dir: Path,
    max_edge: int,
    source_id: int | None,
) -> Iterator[Detect]:
    """The run's batches, each read only when it is about to be sent, so it starts after the
    photos already handed out but not yet saved."""
    after_id = 0
    batch_id = 0
    while work := db.face_work(conn, model_id, BATCH_SIZE, after_id, source_id):
        after_id = work[-1].photo_id
        batch_id += 1
        items = tuple(DetectItem(w.photo_id, str(w.path), w.content_hash) for w in work)
        yield Detect(batch_id, model_id, max_edge, str(crops_dir), items)


def _receive(helper: client.Helper, sent: Detect) -> Detected:
    """The helper's answer to ``sent``; anything else breaks the protocol."""
    reply = helper.receive()
    if (
        not isinstance(reply, Detected)
        or reply.batch_id != sent.batch_id
        or [item.photo_id for item in reply.items] != [item.photo_id for item in sent.items]
    ):
        raise client.HelperError(client.UNREADABLE_ANSWER)
    return reply


def _log_errors(sent: Detect, reply: Detected) -> int:
    """Log each photo the helper couldn't read and return how many there were."""
    failed = 0
    for request, item in zip(sent.items, reply.items, strict=True):
        if item.error is not None:
            failed += 1
            log.warning("No faces read from %s: %s", request.path, item.error)
    return failed
