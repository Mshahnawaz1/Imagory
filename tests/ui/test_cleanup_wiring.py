"""Takeout cleanup in the main window: actions, the wizard through a full run, Add to library,
plain Add source of an output, and the swap offer (offscreen Qt)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from imagory import db, paths, sources  # noqa: E402
from imagory.ui import cleanup_wizard as cw  # noqa: E402
from imagory.ui import main_window as mw  # noqa: E402
from imagory.ui.dialogs import ResultPanel  # noqa: E402
from imagory.ui.main_window import cleanup as cleanup_controller  # noqa: E402
from tests.fs_snapshot import assert_unchanged, snapshot  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "make_fake_library.py"
ALBUM_TITLE = "Lisbon trip 2004"
WAIT = 120_000


@pytest.fixture(scope="module")
def takeout(tmp_path_factory):
    """A small fake Takeout with the cleanup cases (read only for every test)."""
    base = tmp_path_factory.mktemp("fake")
    subprocess.run(
        [sys.executable, str(SCRIPT), str(base), "--takeout", "--cleanup", "--count", "12"]
        + ["--duplicates", "0.2", "--seed", "3"],
        check=True,
        capture_output=True,
    )
    return base / "Takeout"


@pytest.fixture
def dialogs(monkeypatch):
    """Record message boxes; ``answers['question']`` is what the user clicks."""
    seen: dict[str, list] = {"information": [], "warning": [], "question": []}
    answers = {"question": QMessageBox.StandardButton.Yes}

    def recorder(kind):
        def fake(parent, title, text, *a, **k):
            seen[kind].append((title, text))
            return answers.get(kind)

        return fake

    for kind in seen:
        monkeypatch.setattr(QMessageBox, kind, staticmethod(recorder(kind)))

    def destructive(parent, title, text, action):
        seen["question"].append((title, text))
        return answers["question"] == QMessageBox.StandardButton.Yes

    monkeypatch.setattr(cleanup_controller, "confirm_destructive", destructive)
    return seen, answers


@pytest.fixture
def window(qtbot, tmp_path, dialogs):
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    win = mw.MainWindow(root, conn)
    qtbot.addWidget(win)
    win.resize(900, 700)
    win.show()
    win.cleanup.options = {"workers": 2}
    yield win
    if win.cleanup.wizard is not None:
        win.cleanup.wizard.close()
    win.close()
    conn.close()


def run_wizard(win, qtbot, inp: Path, out: Path):
    """Drive the wizard from the input page to the done page."""
    win.cleanup.open_wizard()
    wiz = win.cleanup.wizard
    wiz.set_input(inp)
    wiz.set_output(out)
    wiz.output_next.click()
    qtbot.waitUntil(lambda: wiz.page == cw.PAGE_PREVIEW, timeout=WAIT)
    wiz.preview_start.click()
    qtbot.waitUntil(lambda: wiz.page == cw.PAGE_DONE or wiz._failed, timeout=WAIT)
    assert wiz.page == cw.PAGE_DONE, wiz.copy_status.text()
    qtbot.waitUntil(lambda: not win.cleaning, timeout=WAIT)
    return wiz


def wait_scan(win, qtbot):
    qtbot.waitUntil(lambda: not win.scanning, timeout=WAIT)
    qtbot.waitUntil(lambda: win.grid_source.complete, timeout=WAIT)


def test_actions_follow_scan_and_cleanup(window, takeout, qtbot, tmp_path):
    win = window
    assert win.cleanup_action.isEnabled()
    row = win.sidebar.rows["cleanup"]  # the sidebar's "Clean up Takeout" (was File, toolbar)
    assert row.isEnabled()

    before = snapshot(takeout)
    win.source_actions.add_source(takeout)  # a scan: cleanup is disabled until it ends
    assert win.scanning
    assert not win.cleanup_action.isEnabled() and not row.isEnabled()
    wait_scan(win, qtbot)
    assert win.cleanup_action.isEnabled()
    assert win.add_action.isEnabled()

    # During a cleanup: scanning, Add source, sources and album actions are disabled.
    win.cleanup.open_wizard()
    wiz = win.cleanup.wizard
    wiz.set_input(takeout)
    wiz.set_output(tmp_path / "out")
    wiz.output_next.click()
    assert win.cleaning
    assert not win.add_action.isEnabled()
    assert not win.rescan_action.isEnabled()
    assert not win.albums.new_button.isEnabled()
    win.scan.rescan()
    assert not win.scanning
    qtbot.waitUntil(lambda: wiz.page == cw.PAGE_PREVIEW, timeout=WAIT)
    qtbot.waitUntil(lambda: not win.cleaning, timeout=WAIT)
    assert win.add_action.isEnabled()
    assert win.rescan_action.isEnabled()
    assert_unchanged(takeout, before)


def test_second_wizard_raises_the_first(window, qtbot):
    window.cleanup.open_wizard()
    first = window.cleanup.wizard
    assert first is not None and first.isVisible()
    window.cleanup.open_wizard()
    assert window.cleanup.wizard is first


def test_minimized_wizard_keeps_working_and_can_be_restored(window, takeout, qtbot, tmp_path):
    cleanup = window.cleanup
    cleanup.open_wizard()
    wizard = cleanup.wizard
    assert wizard.windowHandle().transientParent() is None
    assert cleanup.compact_bar.isHidden()
    wizard.set_input(takeout)
    wizard.set_output(tmp_path / "out")
    wizard.output_next.click()
    assert window.cleaning

    wizard.showMinimized()
    assert wizard.isMinimized() and not window.isMinimized()
    assert cleanup.compact_bar.isVisible()
    assert cleanup.compact_status.text() == "Analysing Takeout"
    assert cleanup.compact_progress.isVisible() and cleanup.compact_progress.maximum() == 0
    wizard.set_progress("Analysing", 3, 12)
    assert (cleanup.compact_progress.value(), cleanup.compact_progress.maximum()) == (3, 12)
    qtbot.waitUntil(lambda: not window.cleaning, timeout=WAIT)
    assert wizard.page == cw.PAGE_PREVIEW and wizard.isMinimized()
    assert cleanup.compact_status.text() == "Takeout preview ready"
    assert cleanup.compact_progress.isHidden()

    cleanup.compact_restore.click()
    assert cleanup.wizard is wizard and not wizard.isMinimized()
    assert cleanup.compact_bar.isHidden()
    assert wizard.page == cw.PAGE_PREVIEW

    wizard.showMinimized()
    wizard.close()
    qtbot.waitUntil(lambda: cleanup.wizard is None)
    assert cleanup.compact_bar.isHidden()


def test_closing_main_window_dismisses_a_minimized_wizard(window, qtbot):
    window.cleanup.open_wizard()
    window.cleanup.wizard.showMinimized()
    window.close()
    qtbot.waitUntil(lambda: window.cleanup.wizard is None)


def test_full_run_and_add_to_library(window, takeout, qtbot, tmp_path, dialogs):
    win = window
    out = tmp_path / "out"
    before = snapshot(takeout)
    wiz = run_wizard(win, qtbot, takeout, out)
    assert wiz.done_summary.text().startswith("All ")  # copied and verified
    assert paths.cleanup_db_path(out).is_file()
    assert win.cleanup._run_id is not None
    assert not wiz.swap_button.isVisible()  # the input isn't a library source
    assert wiz.add_button.isEnabled() and not win.scanning  # waits for the user

    wiz.add_button.click()
    assert win.scanning
    wiz.showMinimized()
    wait_scan(win, qtbot)
    assert wiz.isMinimized() and wiz.add_bar.format().startswith("Added ")
    assert win.cleanup.compact_status.text() == wiz.add_bar.format()
    cleaned = [s for s in win.sources if s.type == "cleaned"]
    assert len(cleaned) == 1
    assert len(win.photos) > 0
    assert db.list_people(win.conn)  # people came from the output database
    assert ALBUM_TITLE in [a.name for a in db.list_albums(win.conn)]
    assert not dialogs[0]["question"]  # no old source, so no swap offer
    assert_unchanged(takeout, before)


def test_default_output_is_inside_the_data_folder_and_can_be_added(
    window, takeout, qtbot, tmp_path, dialogs
):
    """The wizard suggests <data folder>/takeout-cleanup; Add to library accepts it,
    while the same folder added by hand through Add source is refused."""
    win = window
    before = snapshot(takeout)
    win.cleanup.open_wizard()
    wiz = win.cleanup.wizard
    wiz.set_input(takeout)
    expected = paths.cleanup_outputs_dir(win.library_root)
    assert wiz._output == expected and wiz.output_path_label.text() == str(expected)
    assert wiz.output_next.isEnabled()
    wiz.output_next.click()
    qtbot.waitUntil(lambda: wiz.page == cw.PAGE_PREVIEW, timeout=WAIT)
    wiz.preview_start.click()
    qtbot.waitUntil(lambda: wiz.page == cw.PAGE_DONE or wiz._failed, timeout=WAIT)
    qtbot.waitUntil(lambda: not win.cleaning, timeout=WAIT)
    assert paths.cleanup_db_path(expected).is_file()
    assert not win.source_actions.check_folder(expected)  # by hand: refused
    assert dialogs[0]["warning"]
    wiz.add_button.click()
    assert not wiz.add_bar.isHidden() and wiz.add_bar.format().startswith("Adding")
    wait_scan(win, qtbot)
    assert [s.root_path for s in win.sources if s.type == "cleaned"] == [str(expected)]
    # The wizard reports the result itself, instead of the scan summary box.
    photos = db.source_stats(win.conn)[win.sources[0].id].photos
    albums = len(db.list_albums(win.conn))
    assert albums and wiz.add_bar.format() == cw.added_message(photos, albums)
    assert not wiz.add_bar.isHidden() and not wiz.add_button.isEnabled()
    assert not [t for t, _ in dialogs[0]["information"] if t.startswith("Scan")]
    assert_unchanged(takeout, before)


def test_add_result_opens_a_summary_when_the_wizard_was_closed(window, takeout, qtbot):
    win = window
    win.cleanup.open_wizard()
    wiz = win.cleanup.wizard
    wiz.set_input(takeout)
    wiz.output_next.click()
    qtbot.waitUntil(lambda: wiz.page == cw.PAGE_PREVIEW, timeout=WAIT)
    wiz.preview_start.click()
    qtbot.waitUntil(lambda: wiz.page == cw.PAGE_DONE, timeout=WAIT)
    qtbot.waitUntil(lambda: not win.cleaning, timeout=WAIT)
    wiz.add_button.click()
    wiz.close()
    qtbot.waitUntil(lambda: win.cleanup.wizard is None, timeout=WAIT)
    wait_scan(win, qtbot)
    dialog = QApplication.activeModalWidget()
    assert dialog is not None and dialog.windowTitle() == "Takeout added to library"
    panel = dialog.findChild(ResultPanel)
    assert panel.details.text().startswith("Added ")
    dialog.close()


def test_wizard_keeps_a_browsed_output_when_the_input_changes(window, takeout, tmp_path):
    win = window
    win.cleanup.open_wizard()
    wiz = win.cleanup.wizard
    wiz.set_output(tmp_path / "elsewhere")
    wiz.set_input(takeout)
    assert wiz._output == tmp_path / "elsewhere"


def test_add_source_clean_up_first_adds_the_output(window, takeout, qtbot, tmp_path, dialogs):
    """Add source's "Clean up first": the wizard opens on the output page with the Takeout
    as input, and the finished output is added as a cleaned source with its albums."""
    from PySide6.QtWidgets import QDialog

    from imagory.ui import sources_page

    win = window
    out = tmp_path / "out"
    before = snapshot(takeout)
    win.source_actions._pick_folder = lambda *a, **k: takeout
    seen = []

    def accept(dialog):
        seen.append((dialog.source_type, dialog.clean_up_first, dialog.ok_button.text()))
        dialog.label_edit.setText("Family Takeout")
        return QDialog.DialogCode.Accepted

    monkey = pytest.MonkeyPatch()
    monkey.setattr(sources_page.AddSourceDialog, "exec", accept)
    try:
        win.source_actions.add_source_interactive()
    finally:
        monkey.undo()
    assert seen == [("takeout", True, "Continue to cleanup")]
    assert not win.sources  # the Takeout itself is not added
    wiz = win.cleanup.wizard
    assert wiz is not None and wiz.page == cw.PAGE_OUTPUT
    assert wiz.input_path_label.text() == str(takeout)

    wiz.set_output(out)
    wiz.output_next.click()
    qtbot.waitUntil(lambda: wiz.page == cw.PAGE_PREVIEW, timeout=WAIT)
    wiz.preview_start.click()
    qtbot.waitUntil(lambda: wiz.page == cw.PAGE_DONE or wiz._failed, timeout=WAIT)
    assert wiz.page == cw.PAGE_DONE, wiz.copy_status.text()
    qtbot.waitUntil(lambda: bool(win.sources), timeout=WAIT)  # added without a click
    assert not wiz.add_button.isEnabled()
    wait_scan(win, qtbot)
    assert [(s.type, s.label) for s in win.sources] == [("cleaned", "Family Takeout")]
    assert ALBUM_TITLE in [a.name for a in db.list_albums(win.conn)]
    assert len(win.photos) > 0
    assert not dialogs[0]["warning"]
    assert_unchanged(takeout, before)


def test_add_source_as_is_scans_the_takeout(window, takeout, qtbot):
    from PySide6.QtWidgets import QDialog

    from imagory.ui import sources_page

    win = window
    win.source_actions._pick_folder = lambda *a, **k: takeout

    def accept(dialog):
        dialog.as_is_radio.setChecked(True)
        assert dialog.ok_button.text() == "Add and scan"
        return QDialog.DialogCode.Accepted

    monkey = pytest.MonkeyPatch()
    monkey.setattr(sources_page.AddSourceDialog, "exec", accept)
    try:
        win.source_actions.add_source_interactive()
    finally:
        monkey.undo()
    assert win.cleanup.wizard is None
    wait_scan(win, qtbot)
    assert [s.type for s in win.sources] == ["takeout"]


def test_plain_add_source_of_output_imports_albums(window, takeout, qtbot, tmp_path):
    win = window
    out = tmp_path / "out"
    before = snapshot(takeout)
    wiz = run_wizard(win, qtbot, takeout, out)
    wiz.close()
    assert win.cleanup.wizard is None or not win.cleanup.wizard.isVisible()

    assert sources.detect_source_type(out).type == "cleaned"
    source = win.source_actions.add_source(out)  # the Add source path, type detected
    assert source is not None and source.type == "cleaned"
    wait_scan(win, qtbot)
    assert ALBUM_TITLE in [a.name for a in db.list_albums(win.conn)]
    assert len(win.photos) > 0
    assert_unchanged(takeout, before)


def test_add_source_of_a_non_output_cleaned_is_refused(window, tmp_path, dialogs):
    plain = tmp_path / "plain"
    plain.mkdir()
    assert window.cleanup.add_cleaned_output(plain, None, None) is None
    assert dialogs[0]["warning"]
    assert window.sources == []


def test_swap_refused_before_scan_then_works(window, takeout, qtbot, tmp_path, dialogs):
    win = window
    seen, answers = dialogs
    out = tmp_path / "out"
    before = snapshot(takeout)
    win.source_actions.add_source(takeout)
    wait_scan(win, qtbot)
    old = sources.source_for_folder(win.conn, takeout)
    assert old is not None and old.type != "cleaned"

    wiz = run_wizard(win, qtbot, takeout, out)
    assert wiz._done.input_is_source
    answers["question"] = QMessageBox.StandardButton.No  # decline the automatic offer
    wiz.add_button.click()
    assert wiz.swap_button.isVisible()
    assert win.scanning

    wiz.swap_button.click()  # too early: the scan is still running
    assert any("Wait" in text for _, text in seen["information"])
    assert sources.source_for_folder(win.conn, takeout) is not None

    wait_scan(win, qtbot)
    assert len(seen["question"]) == 1  # the offer after the scan, declined
    assert "no longer be listed" in seen["question"][0][1] or "Replace" in seen["question"][0][0]
    assert sources.source_for_folder(win.conn, takeout) is not None

    answers["question"] = QMessageBox.StandardButton.Yes
    wiz.swap_button.click()
    assert sources.source_for_folder(win.conn, takeout) is None
    assert [s.type for s in win.sources] == ["cleaned"]
    assert len(win.photos) > 0
    assert ALBUM_TITLE in [a.name for a in db.list_albums(win.conn)]
    assert_unchanged(takeout, before)


def test_cancel_returns_to_output_page(window, takeout, qtbot, tmp_path):
    win = window
    before = snapshot(takeout)
    win.cleanup.open_wizard()
    wiz = win.cleanup.wizard
    wiz.set_input(takeout)
    wiz.set_output(tmp_path / "out")
    wiz.output_next.click()
    wiz.cancel_requested.emit()
    qtbot.waitUntil(lambda: not win.cleaning, timeout=WAIT)
    # Either the cancel won the race or the analysis had already finished.
    assert wiz.page in (cw.PAGE_OUTPUT, cw.PAGE_PREVIEW)
    assert_unchanged(takeout, before)


def test_cancel_clears_a_queued_job(window, takeout, qtbot, tmp_path):
    win = window
    win.cleanup.open_wizard()
    wiz = win.cleanup.wizard
    win.cleanup._queued = ("copy", takeout, tmp_path / "out", wiz)
    wiz.cancel_requested.emit()
    assert win.cleanup._queued is None


def test_result_of_a_closed_wizards_job_skips_the_new_wizard(window, takeout, qtbot, tmp_path):
    win = window
    before = snapshot(takeout)
    win.cleanup.open_wizard()
    first = win.cleanup.wizard
    first.set_input(takeout)
    first.set_output(tmp_path / "out")
    first.output_next.click()
    assert win.cleaning
    first.close()  # the dialog answers yes: the window goes, the job is cancelled
    qtbot.waitUntil(lambda: win.cleanup.wizard is None, timeout=WAIT)
    win.cleanup.open_wizard()
    second = win.cleanup.wizard
    assert second is not first
    qtbot.waitUntil(lambda: not win.cleaning, timeout=WAIT)
    assert second.page == cw.PAGE_INPUT  # nothing from the first job reached it
    assert win.cleanup._run_id is None
    assert_unchanged(takeout, before)


def test_albums_arrive_after_a_cancelled_scan_and_a_rescan(window, takeout, qtbot, tmp_path):
    win = window
    before = snapshot(takeout)
    wiz = run_wizard(win, qtbot, takeout, tmp_path / "out")
    wiz.add_button.click()
    win.scan.cancel()
    wait_scan(win, qtbot)
    win.scan.rescan()
    if win.scanning:
        wait_scan(win, qtbot)
    assert ALBUM_TITLE in [a.name for a in db.list_albums(win.conn)]
    assert_unchanged(takeout, before)


def test_refused_add_hides_the_swap_button(window, takeout, qtbot, tmp_path, dialogs):
    win = window
    before = snapshot(takeout)
    wiz = run_wizard(win, qtbot, takeout, tmp_path / "out")
    wiz.swap_button.show()
    wiz.swap_label.show()
    win.source_actions.add_source(takeout)  # a scan is running, so Add to library is refused
    assert win.scanning
    wiz.add_button.click()
    assert wiz.add_button.isEnabled()
    assert not wiz.swap_button.isVisible()
    assert win.cleanup._swap_context is None
    assert not [s for s in win.sources if s.type == "cleaned"]
    wait_scan(win, qtbot)
    assert_unchanged(takeout, before)
