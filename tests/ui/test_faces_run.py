"""Face runs in the main window with the fake helper on a scanned library: Find faces from the
dialog, Pause and resume, Retry failed, Low impact, Scan during a run, cleanup exclusion, the
automatic run after a scan, Delete all face data, and closing mid-run (offscreen Qt)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from imagory import db, paths  # noqa: E402
from imagory.faces import extension, pipeline  # noqa: E402
from imagory.ui import faces_dialog, faces_thread  # noqa: E402
from imagory.ui import main_window as mw  # noqa: E402
from tests.fake_faces_helper import FAKE_MODEL, command  # noqa: E402
from tests.fs_snapshot import assert_unchanged, snapshot  # noqa: E402
from tests.imaging import make_image  # noqa: E402

pytestmark = pytest.mark.usefixtures("qapp")

WAIT = 60_000
MODEL = FAKE_MODEL.id
PEOPLE = 6
PHOTOS = PEOPLE + 2  # the people, nobody and bad
ENTRY = extension.ModelEntry(MODEL, "Fake", 128, "fast", "MIT", (), {})
MANIFEST = extension.Manifest("imagory-faces", "0.1.0", 1, 1, "linux-x86_64", "h", (ENTRY,), {})


@pytest.fixture(autouse=True)
def fake_extension(monkeypatch, tmp_path):
    """The fake helper, installed as far as the app can tell, in small batches."""
    inst = extension.Installed(MANIFEST, tmp_path / "ext")
    monkeypatch.setattr(extension, "installed", lambda root: inst)
    monkeypatch.setattr(extension, "entry_exists", lambda i: True)
    monkeypatch.setattr(extension, "helper_command", lambda i: command("ok"))
    monkeypatch.setattr(pipeline, "BATCH_SIZE", 2)


@pytest.fixture
def boxes(monkeypatch):
    """Message boxes shown, by kind; questions are answered Yes."""
    seen: dict[str, list] = {"information": [], "warning": [], "question": []}

    def recorder(kind):
        def fake(parent, title, text, *a, **k):
            seen[kind].append((title, text))
            return QMessageBox.StandardButton.Yes

        return fake

    for kind in seen:
        monkeypatch.setattr(QMessageBox, kind, staticmethod(recorder(kind)))
    return seen


@pytest.fixture
def photos(tmp_path):
    src = tmp_path / "photos"
    for k in range(1, PEOPLE + 1):
        make_image(src / f"person-{k}.jpg", color=(k * 30, 10, 10))
    make_image(src / "nobody.jpg", color=(10, 200, 10))
    make_image(src / "bad.jpg", color=(10, 10, 200))
    return src


@pytest.fixture
def before(photos):
    """The source folder as the tests last left it; checked unchanged at the end."""
    return {}


def add_photo(photos, before, name: str, color) -> None:
    """A new photo, put there by the test (Imagory never writes into the folder)."""
    make_image(photos / name, color=color)
    before.update(snapshot(photos))


@pytest.fixture
def window(qtbot, photos, boxes, before):
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    win = mw.MainWindow(root, conn)
    qtbot.addWidget(win)
    win.show()
    win.source_actions.add_source(photos)
    wait_scan(win, qtbot)
    boxes["information"].clear()  # the scan summary
    before.update(snapshot(photos))
    yield win
    win.close()
    conn.close()
    assert_unchanged(photos, before)


def wait_scan(win, qtbot):
    qtbot.waitUntil(lambda: not win.scanning, timeout=WAIT)


def wait_run(win, qtbot):
    qtbot.waitUntil(lambda: not win.faces.running, timeout=WAIT)


def counts(win) -> db.FaceCounts:
    return db.face_counts(win.conn, MODEL)


def setting(win, key):
    return db.get_setting(win.conn, key)


def pause_when_done(win, done: int) -> None:
    """Pause the running run from the face thread once ``done`` photos are saved, so the
    pause lands at a known point however fast the helper is."""

    def check(c):
        if c.done >= done:
            win.faces.thread.pause()

    win.faces.thread.progressed.connect(check, Qt.ConnectionType.DirectConnection)


@pytest.fixture
def dialog(qtbot, window):
    d = faces_dialog.FacesDialog(window.library_root, window.faces, window)
    qtbot.addWidget(d)
    d.show()
    qtbot.waitUntil(lambda: not d.busy and d.counts.isVisible())
    return d


def test_find_faces_from_the_dialog_runs_to_the_end(window, dialog, qtbot):
    assert "Faces found: 0 in 0 of 8 photos." in dialog.counts.text()
    assert "About 8 photos to look at" in dialog.counts.text()
    assert dialog.find_button.text() == "Find faces" and not dialog.retry_button.isVisible()

    dialog.find_button.click()
    assert window.faces.running and dialog.find_button.text() == "Pause"
    assert window.faces_label.isVisible() and window.faces_pause_button.isVisible()
    assert not dialog.uninstall_button.isEnabled() and not dialog.delete_button.isEnabled()
    assert setting(window, faces_thread.ACTIVE_MODEL) == MODEL
    wait_run(window, qtbot)

    c = counts(window)
    assert (c.photos, c.done, c.errors, c.faces) == (PHOTOS, PHOTOS - 1, 1, PEOPLE)
    qtbot.waitUntil(lambda: not dialog.busy)
    assert f"Faces found: {PEOPLE} in {PHOTOS - 1} of {PHOTOS} photos." in dialog.counts.text()
    assert "1 photo could not be read" in dialog.counts.text()
    assert dialog.retry_button.isVisible() and dialog.find_button.text() == "Find faces"
    assert not window.faces_label.isVisible()
    assert "Finding faces done. Faces found: 6 in 7" in window.status_label.text()
    assert setting(window, faces_thread.FIRST_RUN_DONE) == "1"
    log = paths.logs_dir(window.library_root) / faces_thread.HELPER_LOG
    assert log.is_file()
    crops = list(paths.face_crops_dir(window.library_root).rglob("*.jpg"))
    assert len(crops) == PEOPLE


def test_pause_then_find_faces_resumes(window, qtbot):
    window.faces.start()
    pause_when_done(window, 2)
    wait_run(window, qtbot)
    paused = counts(window)
    assert 2 <= paused.done + paused.errors < PHOTOS
    assert "Finding faces paused at" in window.status_label.text()
    assert setting(window, faces_thread.FIRST_RUN_DONE) is None

    window.faces.start()
    wait_run(window, qtbot)
    assert counts(window).done + counts(window).errors == PHOTOS
    statuses = [r[0] for r in window.conn.execute("SELECT status FROM face_runs ORDER BY id")]
    assert statuses == ["stopped", "done"]


def test_pause_button_in_the_status_bar(window, qtbot):
    window.faces.start()
    window.faces_pause_button.click()
    assert not window.faces_pause_button.isEnabled()
    assert "pausing" in window.faces_label.text()
    wait_run(window, qtbot)
    assert "Finding faces paused" in window.status_label.text()


def test_retry_failed_tries_the_failed_photos_again(window, dialog, qtbot):
    window.faces.start()
    wait_run(window, qtbot)
    qtbot.waitUntil(lambda: not dialog.busy and dialog.retry_button.isVisible())
    dialog.retry_button.click()
    assert window.faces.running
    wait_run(window, qtbot)
    runs = window.conn.execute("SELECT photos, errors FROM face_runs ORDER BY id").fetchall()
    assert [tuple(r) for r in runs] == [(PHOTOS, 1), (1, 1)]  # only bad.jpg, failing again


def test_low_impact_passes_half_the_threads(window, dialog, qtbot, monkeypatch):
    monkeypatch.setattr(faces_thread.os, "cpu_count", lambda: 9)
    assert faces_thread.helper_threads(False) == 8 and faces_thread.helper_threads(True) == 4
    assert not dialog.low_impact.isChecked()
    dialog.low_impact.setChecked(True)
    assert setting(window, faces_thread.LOW_IMPACT) == "1"
    dialog.find_button.click()
    assert window.faces.thread.command[-2:] == ["--threads", "4"]
    assert not dialog.low_impact.isEnabled()
    wait_run(window, qtbot)
    assert dialog.low_impact.isEnabled()
    window.faces.start()
    assert window.faces.thread.command[-2:] == ["--threads", "4"]
    wait_run(window, qtbot)


def test_low_impact_is_remembered(window, qtbot):
    window.faces.set_low_impact(True)
    d = faces_dialog.FacesDialog(window.library_root, window.faces, window)
    qtbot.addWidget(d)
    assert d.low_impact.isChecked()


def test_scan_during_a_run_pauses_and_resumes_it(window, photos, before, qtbot):
    window.faces.start()
    add_photo(photos, before, "person-9.jpg", (1, 2, 3))
    window.scan.rescan()
    assert window.scan.waiting and window.scanning
    assert not window.rescan_action.isEnabled()
    assert "pausing for the scan" in window.faces_label.text()
    qtbot.waitUntil(lambda: window.scan.thread is not None, timeout=WAIT)
    assert not window.faces.running  # the scan runs alone
    wait_scan(window, qtbot)
    assert window.faces.running  # resumed by itself
    assert window.faces._title() == "Finding faces"
    wait_run(window, qtbot)
    assert counts(window).photos == PHOTOS + 1
    assert counts(window).done + counts(window).errors == PHOTOS + 1


def test_scan_after_the_user_paused_does_not_resume(window, qtbot):
    window.faces.start()
    window.faces.pause()
    window.scan.rescan()
    assert window.scan.waiting
    qtbot.waitUntil(lambda: window.scan.thread is not None, timeout=WAIT)
    wait_scan(window, qtbot)
    assert not window.faces.running


def test_cleanup_and_face_runs_exclude_each_other(window, qtbot, boxes):
    window.faces.start()
    assert not window.cleanup_action.isEnabled()
    window.cleanup.open_wizard()
    assert window.cleanup.wizard is None
    window.cleanup.clean_up_and_add(window.library_root, "x")
    assert window.cleanup.wizard is None and "Pause finding faces" in boxes["information"][0][1]
    wait_run(window, qtbot)
    assert window.cleanup_action.isEnabled()

    window.cleanup.thread = object()  # as if a cleanup were running
    try:
        assert "cleanup" in window.faces.blocked_reason()
        window.faces.start()
        assert not window.faces.running
    finally:
        window.cleanup.thread = None


def test_people_and_albums_stay_editable_during_a_run(window, qtbot):
    window.faces.start()
    assert not window.busy
    assert window.manage_albums_action.isEnabled()
    assert window.people_page.isEnabled()
    wait_run(window, qtbot)


def test_automatic_run_after_a_scan_once_a_first_run_finished(window, photos, before, qtbot):
    window.scan.rescan()
    wait_scan(window, qtbot)
    assert not window.faces.running  # no first run yet
    assert counts(window).done == 0

    window.faces.start()
    wait_run(window, qtbot)
    window.scan.rescan()  # nothing new: no run
    wait_scan(window, qtbot)
    assert not window.faces.running

    add_photo(photos, before, "person-8.jpg", (5, 6, 7))
    window.scan.rescan()
    wait_scan(window, qtbot)
    assert window.faces.running
    assert window.faces_label.text().startswith("Finding faces in new photos")
    wait_run(window, qtbot)
    assert counts(window).done == PHOTOS  # the 7 good ones and person-8


def test_delete_all_face_data(window, dialog, qtbot, boxes):
    window.faces.start()
    wait_run(window, qtbot)
    conn = window.conn
    with db.transaction(conn):
        ana = conn.execute("INSERT INTO people (name) VALUES ('Ana Face')").lastrowid
        face_id, photo_id = conn.execute("SELECT id, photo_id FROM faces LIMIT 1").fetchone()
        conn.execute("UPDATE faces SET person_id = ? WHERE id = ?", (ana, face_id))
        conn.execute(
            "INSERT INTO photo_people (photo_id, person_id, origin) VALUES (?, ?, 'face')",
            (photo_id, ana),
        )
    crops = paths.face_crops_dir(window.library_root)
    assert crops.is_dir()
    qtbot.waitUntil(lambda: not dialog.busy)

    dialog.delete_button.click()
    qtbot.waitUntil(lambda: "deleted" in dialog.status.text(), timeout=WAIT)
    qtbot.waitUntil(lambda: not dialog.busy)
    assert "Ana Face" in boxes["question"][-1][1]
    for table in ("faces", "face_scans", "face_runs"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM people WHERE id = ?", (ana,)).fetchone()[0] == 0
    assert not crops.exists()
    assert setting(window, faces_thread.FIRST_RUN_DONE) is None
    assert setting(window, faces_thread.ACTIVE_MODEL) is None
    assert "Faces found: 0 in 0 of 8 photos." in dialog.counts.text()


def test_delete_is_not_offered_during_a_run(window, dialog, qtbot):
    dialog.find_button.click()
    assert not dialog.delete_button.isEnabled() and not dialog.retry_button.isEnabled()
    wait_run(window, qtbot)


def test_closing_mid_run_stops_cleanly(window, qtbot, boxes):
    window.faces.start()
    thread = window.faces.thread
    window.close()
    assert thread.isFinished()
    assert boxes["warning"] == []
    assert window.conn.execute("SELECT status FROM face_runs").fetchone()[0] in (
        "failed",
        "stopped",
    )


def test_a_helper_that_fails_is_reported(window, qtbot, boxes, monkeypatch):
    monkeypatch.setattr(extension, "helper_command", lambda i: command("crash-after-1"))
    window.faces.start()
    wait_run(window, qtbot)
    assert boxes["warning"] and "stopped" in boxes["warning"][0][1]
    assert "problem" in window.status_label.text()


def test_an_automatic_run_that_fails_reports_only_in_the_status_bar(
    window, qtbot, boxes, monkeypatch
):
    monkeypatch.setattr(extension, "helper_command", lambda i: command("crash-after-1"))
    window.faces.start(auto=True)
    wait_run(window, qtbot)
    assert boxes["warning"] == []
    assert "problem" in window.status_label.text()
