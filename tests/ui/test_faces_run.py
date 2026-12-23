"""Face runs in the main window with the fake helper on a scanned library: Find faces from the
dialog, Pause and resume, Retry failed, Low impact, Scan during a run, cleanup exclusion, the
the group step and its people lock, Re-group, Review suggestions'
ranking, Delete all face data, and closing mid-run (offscreen Qt)."""

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from imagory import db, paths  # noqa: E402
from imagory.faces import extension, pipeline  # noqa: E402
from imagory.ui import faces_section, faces_thread  # noqa: E402
from imagory.ui import main_window as mw  # noqa: E402
from imagory.ui.faces_thread import SimilarThread  # noqa: E402
from imagory.ui.people_page import GROUPS_TAB  # noqa: E402
from tests.fake_faces_helper import FAKE_MODEL, command  # noqa: E402
from tests.fs_snapshot import assert_unchanged, snapshot  # noqa: E402
from tests.imaging import make_image  # noqa: E402

pytestmark = pytest.mark.usefixtures("qapp")

WAIT = 60_000
MODEL = FAKE_MODEL.id
PEOPLE = 6
FACES = PEOPLE + 2  # one photo of each person, and two more of person 1: one group of three
PHOTOS = FACES + 2  # and nobody and bad
THRESHOLDS = {"group": 0.42, "join": 0.45, "suggest": 0.33}
ENTRY = extension.ModelEntry(MODEL, "Fake", 128, "fast", "MIT", (), THRESHOLDS)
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

    def destructive(parent, title, text, action):
        seen["question"].append((title, text))
        return True

    monkeypatch.setattr(faces_section, "confirm_destructive", destructive)
    return seen


@pytest.fixture
def photos(tmp_path):
    src = tmp_path / "photos"
    for k in range(1, PEOPLE + 1):
        make_image(src / f"person-{k}.jpg", color=(k * 30, 10, 10))
    make_image(src / "person-1-b.jpg", color=(30, 100, 10))
    make_image(src / "person-1-c.jpg", color=(30, 150, 10))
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
    win.resize(1280, 800)
    win.source_actions.add_source(photos)
    wait_scan(win, qtbot)
    win.activity.clear_result("scan")  # these tests exercise face results separately
    before.update(snapshot(photos))
    yield win
    win.close()
    conn.close()
    assert_unchanged(photos, before)


def wait_scan(win, qtbot):
    qtbot.waitUntil(lambda: not win.scanning, timeout=WAIT)


def wait_run(win, qtbot):
    qtbot.waitUntil(lambda: not win.faces.running, timeout=WAIT)


def record_scan_starts(win) -> list[bool]:
    """For each scan that starts, whether a face run was running then. Recorded from the
    signal, because a small scan can start and end between two polls of ``waitUntil``."""
    starts: list[bool] = []

    def on_change():
        if win.scan.thread is not None and not win.scan.waiting:
            starts.append(win.faces.running)

    win.scan_state_changed.connect(on_change)
    return starts


def wait_scans(win, qtbot, starts: list[bool], n: int = 1) -> None:
    """Wait until ``n`` scans have started and none is running or waiting."""
    qtbot.waitUntil(lambda: len(starts) >= n and not win.scanning, timeout=WAIT)


def run_statuses(win, kind: str) -> list[str]:
    rows = win.conn.execute("SELECT status FROM face_runs WHERE kind = ? ORDER BY id", (kind,))
    return [r[0] for r in rows]


def source(win) -> int:
    """The id of the library's first source."""
    return db.list_sources(win.conn)[0].id


def counts(win) -> db.FaceCounts:
    return db.face_counts(win.conn, MODEL)


def setting(win, key):
    return db.get_setting(win.conn, key)


def pause_when_done(win, done: int) -> None:
    """Pause the running run from the face thread once ``done`` photos are saved, so the
    pause lands at a known point however fast the helper is."""

    def check(c):
        if c.done + c.errors >= done:
            win.faces.thread.pause()

    win.faces.thread.progressed.connect(check, Qt.ConnectionType.DirectConnection)


@pytest.fixture
def dialog(qtbot, window):
    d = faces_section.FacesSection(window.library_root, window.faces, window)
    qtbot.addWidget(d)
    d.show()
    qtbot.waitUntil(lambda: not d.busy and d.counts.isVisible())
    yield d
    # The last face run schedules another asynchronous count. Its finished slot
    # reads the window connection, which the window fixture closes at teardown.
    qtbot.waitUntil(lambda: not d.busy, timeout=WAIT)


def test_find_faces_from_the_dialog_runs_to_the_end(window, dialog, qtbot):
    assert f"Faces found: 0 in 0 of {PHOTOS} photos." in dialog.counts.text()
    assert f"About {PHOTOS} photos to look at" in dialog.counts.text()
    assert dialog.find_button.text() == "Find faces" and not dialog.retry_button.isVisible()
    assert dialog.source_box.currentText().endswith(" — Not scanned")
    button_width = dialog.find_button.width()

    dialog.find_button.click()
    assert window.faces.running and dialog.find_button.text() == "Pause"
    assert dialog.find_button.width() == button_width
    assert window.activity.running("faces") and not window.activity.cancel_button.isHidden()
    assert not dialog.uninstall_button.isEnabled() and not dialog.delete_button.isEnabled()
    assert setting(window, faces_thread.ACTIVE_MODEL) == MODEL
    wait_run(window, qtbot)

    c = counts(window)
    assert (c.photos, c.done, c.errors, c.faces) == (PHOTOS, PHOTOS - 1, 1, FACES)
    qtbot.waitUntil(lambda: not dialog.busy)
    assert f"Faces found: {FACES} in {PHOTOS - 1} of {PHOTOS} photos." in dialog.counts.text()
    assert "1 photo could not be read" in dialog.counts.text()
    assert dialog.retry_button.isVisible() and dialog.find_button.text() == "Find faces"
    assert dialog.source_box.currentText().endswith(" — Scanned with errors")
    assert not window.activity.running("faces")
    # The group step followed: the three faces of person 1 are one group.
    assert window.activity.message() == "Grouping faces done: 3 faces in 1 group."
    assert window.activity.result_button.isVisible()
    assert window.activity.result_button.text() == "View face results"
    window.activity.set_collapsed(True)
    assert window.activity.result_button.isVisible()
    window.activity.result_button.click()
    assert window.pages.currentIndex() == mw.PAGE_PEOPLE
    assert window.people_page.tabs.currentIndex() == GROUPS_TAB
    assert not window.activity.result_button.isVisible()
    assert run_statuses(window, "group") == ["done"]
    assert [g.faces for g in db.list_face_groups(window.conn, MODEL)] == [3]
    assert setting(window, faces_thread.FIRST_RUN_DONE) == "1"
    log = paths.logs_dir(window.library_root) / faces_thread.HELPER_LOG
    assert log.is_file()
    crops = list(paths.face_crops_dir(window.library_root).rglob("*.jpg"))
    assert len(crops) == FACES


def test_face_recognition_source_picker_opens_and_dismisses(window, dialog, qtbot):
    picker = dialog.source_box
    dialog.activateWindow()
    picker.setFocus()
    qtbot.waitUntil(picker.hasFocus)
    selected = picker.currentData()
    picker.showPopup()
    qtbot.waitUntil(picker.view().isVisible)
    assert picker.view().objectName() == "choice-popup"
    qtbot.keyClick(picker.view(), Qt.Key.Key_Escape)
    qtbot.waitUntil(picker.hasFocus)
    assert picker.currentData() == selected == source(window)


def test_pause_then_find_faces_resumes(window, qtbot):
    window.faces.start(source(window))
    pause_when_done(window, 2)
    wait_run(window, qtbot)
    paused = counts(window)
    assert 2 <= paused.done + paused.errors < PHOTOS
    assert "Finding faces paused at" in window.activity.message()
    assert setting(window, faces_thread.FIRST_RUN_DONE) is None

    assert run_statuses(window, "group") == []  # a paused run skips the group step

    window.faces.start(source(window))
    wait_run(window, qtbot)
    assert counts(window).done + counts(window).errors == PHOTOS
    assert run_statuses(window, "detect") == ["stopped", "done"]
    assert run_statuses(window, "group") == ["done"]


@pytest.mark.parametrize(("mode", "saved"), [("hang-on-hello", 0), ("hang-after-2", 2)])
def test_pause_recovers_from_a_stalled_helper(window, dialog, qtbot, monkeypatch, mode, saved):
    monkeypatch.setattr(extension, "helper_command", lambda _inst: command(mode))
    monkeypatch.setattr(faces_thread, "PAUSE_GRACE_SECONDS", 0.1)
    button_width = dialog.find_button.width()
    dialog.find_button.click()
    wait_for_stalled_helper(window, qtbot, mode)

    dialog.find_button.click()
    assert dialog.find_button.text() == "Pausing…" and dialog.find_button.width() == button_width
    wait_run(window, qtbot)
    qtbot.waitUntil(dialog.find_button.isEnabled)
    assert dialog.find_button.text() == "Resume"
    assert dialog.find_button.width() == button_width
    status = f"{saved} of {PHOTOS} scanned" if saved else "Not scanned"
    assert dialog.source_box.currentText().endswith(f" — {status}")
    assert not window.activity.result_button.isVisible()
    assert "Finding faces paused" in window.activity.message()
    assert counts(window).done + counts(window).errors == saved
    assert run_statuses(window, "detect") == (["stopped"] if saved else [])
    assert run_statuses(window, "group") == []

    monkeypatch.setattr(extension, "helper_command", lambda _inst: command("ok"))
    dialog.find_button.click()
    wait_run(window, qtbot)
    assert counts(window).done + counts(window).errors == PHOTOS
    assert run_statuses(window, "group") == ["done"]


def wait_for_stalled_helper(window, qtbot, mode):
    log = paths.logs_dir(window.library_root) / faces_thread.HELPER_LOG
    qtbot.waitUntil(lambda: log.exists() and f"{mode}: waiting" in log.read_text(), timeout=WAIT)


def test_a_pause_during_the_last_batch_says_it_paused(window, dialog, qtbot):
    dialog.find_button.click()
    pause_when_done(window, PHOTOS)
    wait_run(window, qtbot)
    assert "Finding faces paused" in window.activity.message()
    assert run_statuses(window, "group") == []
    qtbot.waitUntil(dialog.find_button.isEnabled)
    dialog.find_button.click()
    wait_run(window, qtbot)
    assert run_statuses(window, "group") == ["done"]


def test_a_big_helper_log_is_moved_aside(tmp_path, monkeypatch):
    monkeypatch.setattr(faces_thread, "HELPER_LOG_MAX", 10)
    logs = paths.logs_dir(tmp_path)
    logs.mkdir(parents=True)
    (logs / faces_thread.HELPER_LOG).write_text("x" * 20)

    faces_thread._start_helper(tmp_path, command()).close()

    assert (logs / f"{faces_thread.HELPER_LOG}.1").read_text() == "x" * 20
    assert (logs / faces_thread.HELPER_LOG).stat().st_size < 20


def test_pause_from_the_activity_item(window, qtbot):
    window.faces.start(source(window))
    window.activity.cancel_button.click()  # ✕ pauses a face run
    assert not window.activity.cancel_button.isEnabled()
    assert "pausing" in window.activity.detail("faces")
    wait_run(window, qtbot)
    assert "Finding faces paused" in window.activity.message()


def test_people_shows_face_run_actions(window, qtbot):
    window.show_people_page()
    page = window.people_page
    assert page.face_action.text() == "Choose a source"
    source = window.sources[0]
    window.faces.start(source.id)
    assert page.face_action.text() == "Pause"
    page.face_action.click()
    wait_run(window, qtbot)
    assert page.face_action.text() == "Resume"
    page.face_action.click()
    wait_run(window, qtbot)
    assert page.face_action.text() == "Review groups"
    page.face_action.click()
    assert page.tabs.currentIndex() == GROUPS_TAB
    assert page._groups.intro.text() == "Name a group and press Enter to add the person to People."


def test_retry_failed_tries_the_failed_photos_again(window, dialog, qtbot):
    window.faces.start(source(window))
    wait_run(window, qtbot)
    qtbot.waitUntil(lambda: not dialog.busy and dialog.retry_button.isVisible())
    dialog.retry_button.click()
    assert window.faces.running
    wait_run(window, qtbot)
    runs = window.conn.execute(
        "SELECT photos, errors FROM face_runs WHERE kind = 'detect' ORDER BY id"
    ).fetchall()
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
    window.faces.start(source(window))
    assert window.faces.thread.command[-2:] == ["--threads", "4"]
    wait_run(window, qtbot)


def test_low_impact_is_remembered(window, qtbot):
    window.faces.set_low_impact(True)
    d = faces_section.FacesSection(window.library_root, window.faces, window)
    qtbot.addWidget(d)
    assert d.low_impact.isChecked()


def test_scan_during_a_run_pauses_and_resumes_it(window, photos, before, qtbot):
    starts = record_scan_starts(window)
    window.faces.start(source(window))
    add_photo(photos, before, "person-9.jpg", (1, 2, 3))
    window.scan.rescan()
    assert window.scan.waiting and window.scanning
    assert not window.rescan_action.isEnabled()
    assert "pausing for the scan" in window.activity.detail("faces")
    wait_scans(window, qtbot, starts)
    assert starts == [False]  # the scan ran alone
    wait_run(window, qtbot)
    # Resumed by itself (a second run), for the same source.
    assert len(run_statuses(window, "detect")) == 2
    assert counts(window).photos == PHOTOS + 1
    assert counts(window).done + counts(window).errors == PHOTOS + 1


def test_scan_after_the_user_paused_does_not_resume(window, qtbot):
    starts = record_scan_starts(window)
    window.faces.start(source(window))
    window.faces.pause()
    window.scan.rescan()
    assert window.scan.waiting
    wait_scans(window, qtbot, starts)
    assert starts == [False]
    assert not window.faces.running
    assert run_statuses(window, "detect") == ["stopped"]


def test_cleanup_and_face_runs_exclude_each_other(window, qtbot, boxes):
    window.faces.start(source(window))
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
        window.faces.start(source(window))
        assert not window.faces.running
    finally:
        window.cleanup.thread = None


def test_people_and_albums_stay_editable_during_a_run(window, qtbot):
    window.faces.start(source(window))
    assert not window.busy and not window.people_locked
    assert window.albums.new_button.isEnabled()
    assert window.people_page.isEnabled()
    wait_run(window, qtbot)


def test_no_run_follows_a_scan(window, photos, before, qtbot):
    window.faces.start(source(window))
    wait_run(window, qtbot)
    add_photo(photos, before, "person-8.jpg", (5, 6, 7))
    window.scan.rescan()
    wait_scan(window, qtbot)
    assert not window.faces.running
    assert counts(window).done == PHOTOS - 1  # person-8 waits for the next Find faces


def test_delete_all_face_data(window, dialog, qtbot, boxes):
    window.faces.start(source(window))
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
    assert f"Faces found: 0 in 0 of {PHOTOS} photos." in dialog.counts.text()


def test_delete_is_not_offered_during_a_run(window, dialog, qtbot):
    dialog.find_button.click()
    assert not dialog.delete_button.isEnabled() and not dialog.retry_button.isEnabled()
    wait_run(window, qtbot)


def test_closing_mid_run_stops_cleanly(window, qtbot, boxes, monkeypatch):
    monkeypatch.setattr(extension, "helper_command", lambda _inst: command("hang-after-2"))
    window.faces.start(source(window))
    thread = window.faces.thread
    wait_for_stalled_helper(window, qtbot, "hang-after-2")
    window.close()
    assert thread.isFinished()
    assert boxes["warning"] == []
    assert run_statuses(window, "detect") == ["stopped"]


def test_a_helper_that_fails_is_reported(window, qtbot, boxes, monkeypatch):
    monkeypatch.setattr(extension, "helper_command", lambda i: command("crash-after-1"))
    window.faces.start(source(window))
    wait_run(window, qtbot)
    assert boxes["warning"] and "stopped" in boxes["warning"][0][1]
    assert "problem" in window.activity.message()


def test_people_edits_are_locked_only_while_results_are_applied(window, qtbot):
    seen = []
    window.faces.start(source(window))
    assert not window.people_locked  # detection leaves people editable
    # Connected after the controller, so this sees the state the controller has just set.
    window.faces.thread.applying.connect(
        lambda on: seen.append(
            (on, window.people_locked, window.people.reset_all_action.isEnabled())
        )
    )
    wait_run(window, qtbot)
    assert seen == [(True, True, False), (False, False, True)]
    assert not window.people_locked


def test_the_lock_disables_the_person_menus_and_header(window, qtbot):
    person = db.find_or_create_person(window.conn, "Ana")
    photo = window.conn.execute("SELECT id FROM photos LIMIT 1").fetchone()[0]
    db.add_photos_to_person(window.conn, person, [photo])
    window.refresh_sidebar()
    window.show_person(person)
    assert window.header.breadcrumb.isVisible()

    window.faces._on_applying(True)  # as the face thread signals it
    try:
        assert window.people_locked
        assert not any(a.isEnabled() for a in window.people.person_menu(person).actions())
        assert not window.people.reset_all_action.isEnabled()
        assert not window.people.rename_action.isEnabled()
    finally:
        window.faces._on_applying(False)
    assert all(a.isEnabled() for a in window.people.person_menu(person).actions())
    assert window.people.reset_all_action.isEnabled()
    assert window.people.rename_action.isEnabled()


def test_re_group_from_the_dialog(window, dialog, qtbot):
    assert not dialog.regroup_button.isVisible()  # no first run yet
    window.faces.start(source(window))
    wait_run(window, qtbot)
    qtbot.waitUntil(lambda: not dialog.busy and dialog.regroup_button.isVisible())
    assert dialog.regroup_button.isEnabled() and dialog.regroup_note.isVisible()
    (group,) = db.list_face_groups(window.conn, MODEL)

    dialog.regroup_button.click()
    assert window.faces.running and not dialog.regroup_button.isEnabled()
    assert window.faces.grouping and window.activity.detail("faces") == "Grouping faces…"
    assert window.activity.percent.isHidden()
    wait_run(window, qtbot)
    # Nothing grew, so only the button makes this a full re-group; the group keeps its id.
    assert run_statuses(window, "group") == ["done", "done"]
    assert run_statuses(window, "detect") == ["done"]
    assert [g.id for g in db.list_face_groups(window.conn, MODEL)] == [group.id]


def test_re_group_after_merging_local_faces_into_takeout(window, dialog, qtbot, tmp_path):
    takeout_dir = tmp_path / "Takeout"
    image = takeout_dir / "person-1-takeout.jpg"
    make_image(image, color=(10, 20, 30))
    image.with_suffix(".jpg.json").write_text(
        json.dumps({"title": image.name, "people": [{"name": "Ana Takeout"}]}), encoding="utf-8"
    )
    before = snapshot(takeout_dir)
    local_id = source(window)
    takeout = window.source_actions.add_source(takeout_dir, source_type="takeout")
    wait_scan(window, qtbot)
    window.faces.start(local_id)
    wait_run(window, qtbot)

    conn = window.conn
    (ana,) = db.list_people(conn)
    assert ana.name == "Ana Takeout"
    local_person = db.find_or_create_person(conn, "Ana Local")
    (group,) = db.list_face_groups(conn, MODEL)
    db.confirm_faces(conn, local_person, [group.cover.face_id])
    db.merge_people(conn, local_person, ana.id)

    qtbot.waitUntil(lambda: not dialog.busy)
    dialog.source_box.setCurrentIndex(dialog.source_box.findData(takeout.id))
    qtbot.waitUntil(dialog.regroup_button.isEnabled)
    dialog.regroup_button.click()
    wait_run(window, qtbot)

    assert run_statuses(window, "group") == ["done", "done"]
    assert run_statuses(window, "detect") == ["done"]
    assert db.face_counts(conn, MODEL, takeout.id) == db.FaceCounts(1, 0, 0, 0)
    assignments = [face.assignment for face in db.person_faces(conn, ana.id, MODEL)]
    assert sorted(assignments) == ["auto", "auto", "confirmed"]
    assert_unchanged(takeout_dir, before)


def test_a_later_run_joins_new_faces(window, photos, before, qtbot):
    starts = record_scan_starts(window)
    window.faces.start(source(window))
    wait_run(window, qtbot)
    (group,) = db.list_face_groups(window.conn, MODEL)
    ana = db.find_or_create_person(window.conn, "Ana")
    db.name_group(window.conn, group.id, ana)

    add_photo(photos, before, "person-1-d.jpg", (30, 200, 10))
    window.scan.rescan()
    wait_scans(window, qtbot, starts)
    window.faces.start(source(window))
    wait_run(window, qtbot)
    # 6 unassigned faces after 8 at the first step: an incremental step.
    assert run_statuses(window, "group") == ["done", "joined"]
    assignments = window.conn.execute(
        "SELECT assignment, COUNT(*) FROM faces WHERE person_id = ? GROUP BY assignment", (ana,)
    )
    assert dict(assignments.fetchall()) == {"confirmed": 3, "auto": 1}
    assert "1 recognised as people you named" in window.activity.message()


def test_a_group_step_that_fails_applies_nothing_and_is_reported(window, qtbot, boxes, monkeypatch):
    monkeypatch.setattr(extension, "helper_command", lambda i: command("crash-on-cluster"))
    window.faces.start(source(window))
    wait_run(window, qtbot)
    assert boxes["warning"] and boxes["warning"][0][0] == "Grouping faces stopped"
    assert window.activity.message().startswith("Grouping faces stopped with a problem")
    assert run_statuses(window, "detect") == ["done"]
    assert run_statuses(window, "group") == ["failed"]
    assert db.list_face_groups(window.conn, MODEL) == []
    assert not window.people_locked


def run_similar(window, qtbot, cmd, person_id):
    """Run a SimilarThread to the end; returns what it emitted (ranked lists, failures)."""
    thread = SimilarThread(
        window.library_root, cmd, MODEL, person_id, THRESHOLDS["suggest"], window
    )
    ranked, failed = [], []
    thread.ranked.connect(ranked.append)
    thread.failed.connect(failed.append)
    with qtbot.waitSignal(thread.finished, timeout=WAIT):
        thread.start()
    qtbot.waitUntil(lambda: bool(ranked or failed))
    return ranked, failed


def test_similar_thread_returns_one_preview_for_a_group(window, qtbot):
    window.faces.start(source(window))
    wait_run(window, qtbot)
    conn = window.conn
    ana = db.find_or_create_person(conn, "Ana")
    (group,) = db.list_face_groups(conn, MODEL)
    rows = conn.execute("SELECT id FROM faces WHERE group_id = ? ORDER BY id", (group.id,))
    ones = [r[0] for r in rows]
    db.confirm_faces(conn, ana, ones[:1])

    ranked, failed = run_similar(window, qtbot, command("ok"), ana)

    assert failed == []
    ((match,),) = ranked
    assert match.group_id == group.id
    assert match.crop.face_id in ones[1:]
    assert match.face_ids == tuple(ones[1:])
    assert run_statuses(window, "group") == ["done"]  # it wrote nothing


def test_similar_thread_reports_a_helper_failure(window, qtbot):
    window.faces.start(source(window))
    wait_run(window, qtbot)
    ana = db.find_or_create_person(window.conn, "Ana")
    (group,) = db.list_face_groups(window.conn, MODEL)
    db.confirm_faces(window.conn, ana, [group.cover.face_id])

    ranked, failed = run_similar(window, qtbot, command("silent"), ana)
    assert ranked == [] and "stopped without answering" in failed[0]
