"""Detection runs (docs/face-recognition.md, "Process and threads") with the fake helper on a
scanned library: batching one ahead, a commit per batch, stop and resume, bad images,
helper crashes, duplicates, progress, crops, and an untouched source folder."""

from __future__ import annotations

import pytest

from imagory import db, paths
from imagory.faces import client, pipeline
from imagory.faces.crops import crop_relative_path
from imagory.scanner import Scanner
from tests.fake_faces_helper import FAKE_MODEL, command
from tests.fs_snapshot import assert_unchanged, snapshot
from tests.imaging import make_image

MODEL = FAKE_MODEL.id
BATCH = 4
PEOPLE = 11
UNIQUE = PEOPLE + 2  # the people, nobody and bad; the copy is the same photo as person-1


@pytest.fixture(autouse=True)
def small_batches(monkeypatch):
    monkeypatch.setattr(pipeline, "BATCH_SIZE", BATCH)


@pytest.fixture
def photos(tmp_path):
    src = tmp_path / "photos"
    for k in range(1, PEOPLE + 1):
        make_image(src / f"person-{k}-a.jpg", color=(k * 20, 10, 10))
    make_image(src / "nobody.jpg", color=(10, 200, 10))
    make_image(src / "bad.jpg", color=(10, 10, 200))
    make_image(src / "zz-copy" / "person-1-a.jpg", color=(20, 10, 10))  # same bytes as person-1
    return src


@pytest.fixture
def lib(library, photos):
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    source = db.create_source(conn, str(photos), "photos")
    Scanner(conn, source, paths.thumbs_dir(root), root, workers=2).run()
    before = snapshot(photos)
    yield root, conn
    assert_unchanged(photos, before)
    conn.close()


class Recorder:
    """Wraps a helper, noting each batch sent and received in order."""

    def __init__(self, helper: client.Helper) -> None:
        self.helper = helper
        self.events: list[tuple[str, int]] = []

    def send(self, request) -> None:
        self.events.append(("send", request.batch_id))
        self.helper.send(request)

    def receive(self):
        reply = self.helper.receive()
        self.events.append(("receive", reply.batch_id))
        return reply


@pytest.fixture
def start(tmp_path):
    """Start a fake helper in a mode; every one started is closed at the end."""
    started: list[client.Helper] = []

    def start_helper(mode: str = "ok") -> client.Helper:
        started.append(client.Helper(command(mode), tmp_path / "helper.log"))
        return started[-1]

    yield start_helper
    for helper in started:
        helper.close()


def run(root, conn, helper, should_stop=lambda: False, progress=None):
    return pipeline.run_detection(
        conn,
        helper,
        MODEL,
        paths.face_crops_dir(root),
        1024,
        should_stop,
        progress if progress is not None else (lambda counts: None),
    )


def scans(conn) -> dict[str, int]:
    rows = conn.execute(
        "SELECT status, COUNT(*) FROM face_scans WHERE model_id = ? GROUP BY status", (MODEL,)
    )
    return dict(rows.fetchall())


def runs(conn) -> list[tuple[str, int, int, int]]:
    rows = conn.execute("SELECT status, photos, faces, errors FROM face_runs ORDER BY id")
    return [tuple(r) for r in rows]


def test_a_run_finds_faces_in_every_photo_once(lib, start):
    root, conn = lib
    progress: list[db.FaceCounts] = []

    result = run(root, conn, start(), progress=progress.append)

    # Two files share person-1's content, so they are one photo, looked at once.
    assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == UNIQUE + 1
    assert result == pipeline.RunResult(photos=UNIQUE, faces=PEOPLE, errors=1, stopped=False)
    assert scans(conn) == {"ok": UNIQUE - 1, "error": 1}
    assert runs(conn) == [("done", UNIQUE, PEOPLE, 1)]
    # Progress starts from the stored counts and rises batch by batch to the totals.
    assert progress[0] == db.FaceCounts(photos=UNIQUE, done=0, errors=0, faces=0)
    assert progress[-1] == db.face_counts(conn, MODEL)
    assert progress[-1] == db.FaceCounts(photos=UNIQUE, done=UNIQUE - 1, errors=1, faces=PEOPLE)
    looked_at = [c.done + c.errors for c in progress]
    assert looked_at == sorted(looked_at) and len(progress) == 1 + -(-UNIQUE // BATCH)


def test_one_batch_is_queued_ahead(lib, start):
    root, conn = lib
    recorder = Recorder(start())

    run(root, conn, recorder)

    assert recorder.events == [
        ("send", 1),
        ("send", 2),
        ("receive", 1),
        ("send", 3),
        ("receive", 2),
        ("send", 4),
        ("receive", 3),
        ("receive", 4),
    ]


def test_crops_are_written_under_the_crops_folder(lib, start):
    root, conn = lib
    run(root, conn, start())

    hashes = conn.execute(
        "SELECT DISTINCT p.content_hash FROM faces f JOIN photos p ON p.id = f.photo_id"
    ).fetchall()
    assert len(hashes) == PEOPLE
    for (content_hash,) in hashes:
        assert (paths.face_crops_dir(root) / crop_relative_path(MODEL, content_hash, 0)).is_file()


def test_stop_saves_the_batch_in_flight_and_the_next_run_does_the_rest(lib, start):
    root, conn = lib
    progress: list[db.FaceCounts] = []

    # Stop once the first batch is saved; the second is already with the helper.
    first = run(root, conn, start(), lambda: len(progress) > 1, progress.append)

    assert first.stopped and first.photos == 2 * BATCH
    assert sum(scans(conn).values()) == 2 * BATCH
    second = run(root, conn, start())
    assert not second.stopped and second.photos == UNIQUE - 2 * BATCH
    assert sum(scans(conn).values()) == UNIQUE
    assert [r[0] for r in runs(conn)] == ["stopped", "done"]


def test_a_helper_crash_keeps_saved_batches_and_the_next_run_redoes_the_rest(lib, start):
    root, conn = lib

    # The helper answers batch 1, then dies on batch 2 while batch 3 is queued.
    with pytest.raises(client.HelperError):
        run(root, conn, start("crash-after-2"))

    assert sum(scans(conn).values()) == BATCH
    assert [r[:2] for r in runs(conn)] == [("failed", BATCH)]
    result = run(root, conn, start())
    assert result.photos == UNIQUE - BATCH
    assert db.face_counts(conn, MODEL) == db.FaceCounts(
        photos=UNIQUE, done=UNIQUE - 1, errors=1, faces=PEOPLE
    )


def test_a_reply_for_another_batch_fails_the_run(lib, start):
    root, conn = lib

    class WrongBatch(Recorder):
        def receive(self):
            reply = self.helper.receive()
            return type(reply)(reply.batch_id + 1, reply.items)

    with pytest.raises(client.HelperError, match="can't read"):
        run(root, conn, WrongBatch(start()))

    assert scans(conn) == {}
    assert runs(conn) == [("failed", 0, 0, 0)]
