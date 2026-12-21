"""The cleanup wizard shell: page flow, folder messages, cancel prompt, preview and done pages."""

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from imagory.cleanup.types import DoneResult, FolderCheck, PreviewCounts  # noqa: E402
from imagory.ui import cleanup_wizard as cw  # noqa: E402

IN = Path("/takeout")
OUT = Path("/out")
REPORT = Path("/out/.imagory/report.html")


def counts(**kw) -> PreviewCounts:
    base = dict(
        photos=10,
        other_files=2,
        json_files=3,
        duplicates=4,
        duplicate_bytes=3 * 1024**2,
        trash_skipped=1,
        unmatched_sidecars=5,
        albums=6,
        bytes_to_copy=2 * 1024**3,
        free_bytes=10 * 1024**3,
    )
    base.update(kw)
    return PreviewCounts(**base)


def done(**kw) -> DoneResult:
    base = dict(
        copied=7,
        failed=(),
        unaccounted=(),
        safe_to_delete=True,
        report_path=REPORT,
        output_path=OUT,
        input_is_source=False,
    )
    base.update(kw)
    return DoneResult(**base)


@pytest.fixture
def state():
    return {"input": (True, "Google Takeout folder"), "mode": "new", "answer": True}


@pytest.fixture
def wiz(qtbot, state):
    w = cw.CleanupWizard(
        lambda p: state["input"],
        lambda i, o: FolderCheck(state["mode"], f"msg for {o}"),
        confirm_cancel=lambda parent: state["answer"],
    )
    qtbot.addWidget(w)
    w.show()
    return w


def to_analyse(wiz):
    wiz.set_input(IN)
    wiz.input_next.click()
    wiz.set_output(OUT)
    wiz.output_next.click()


def test_page_flow(wiz, qtbot):
    assert wiz.page == cw.PAGE_INPUT
    assert not wiz.input_next.isEnabled() and not wiz.input_chosen.isVisible()
    wiz.set_input(IN)
    assert wiz.input_chosen.isVisible() and wiz.input_browse.text() == "Change folder…"
    assert wiz.page == cw.PAGE_INPUT
    wiz.input_next.click()
    assert wiz.page == cw.PAGE_OUTPUT
    wiz.set_output(OUT)
    with qtbot.waitSignal(wiz.analyse_requested) as sig:
        wiz.output_next.click()
    assert sig.args == [IN, OUT]
    assert wiz.page == cw.PAGE_ANALYSE
    wiz.set_progress("Reading", 3, 10)
    assert wiz.analyse_bar.value() == 3 and "3 of 10" in wiz.analyse_status.text()
    wiz.show_preview(counts())
    assert wiz.page == cw.PAGE_PREVIEW
    with qtbot.waitSignal(wiz.copy_requested):
        wiz.preview_start.click()
    assert wiz.page == cw.PAGE_COPY
    wiz.show_done(done())
    assert wiz.page == cw.PAGE_DONE


def test_input_warning_does_not_block(wiz, state):
    state["input"] = (False, "does not look like Takeout")
    wiz.set_input(IN)
    assert "does not look like Takeout" in wiz.input_message.text()
    assert wiz.input_next.isEnabled()


def test_refused_output_blocks_next(wiz, state):
    state["mode"] = "refused"
    wiz.set_input(IN)
    wiz.set_output(OUT)
    assert wiz.output_message.text() == f"msg for {OUT}"
    assert not wiz.output_next.isEnabled()
    state["mode"] = "add"
    wiz.set_output(OUT)
    assert wiz.output_next.isEnabled()


def test_close_asks_to_cancel(wiz, qtbot, state):
    to_analyse(wiz)
    state["answer"] = False
    with qtbot.assertNotEmitted(wiz.cancel_requested):
        wiz.close()
    assert wiz.isVisible()
    state["answer"] = True
    with qtbot.waitSignal(wiz.cancel_requested):
        wiz.close()
    assert not wiz.isVisible()


def test_close_when_idle_does_not_ask(wiz, qtbot, state):
    state["answer"] = False
    with qtbot.assertNotEmitted(wiz.cancel_requested):
        wiz.close()
    assert not wiz.isVisible()


def test_cancel_button_and_error(wiz, qtbot):
    to_analyse(wiz)
    width = wiz.analyse_cancel.sizeHint().width()
    with qtbot.waitSignal(wiz.cancel_requested):
        wiz.analyse_cancel.click()
    wiz.show_error("disk <b>full</b>")
    assert "disk <b>full</b>" in wiz.analyse_status.text()
    assert not wiz.working
    assert wiz.analyse_cancel.sizeHint().width() == width
    wiz.analyse_cancel.click()
    assert wiz.page == cw.PAGE_OUTPUT


def test_preview_shows_all_fields(wiz):
    wiz.show_preview(counts())
    text = " ".join((wiz.preview_text.text(), wiz.preview_skipped.text(), wiz.preview_space.text()))
    for expected in ("10", "2", "3", "4", "3.0 MB", "5", "6", "2.0 GB", "10.0 GB"):
        assert expected in text
    assert wiz.preview_start.isEnabled()
    assert "verifies the copies" in wiz.preview_reason.text()


def test_preview_disables_copy_on_low_space(wiz):
    wiz.show_preview(counts(bytes_to_copy=2048, free_bytes=1024))
    assert not wiz.preview_start.isEnabled()
    assert "Not enough free space" in wiz.preview_reason.text()
    wiz.show_preview(counts(bytes_to_copy=1024, free_bytes=1024))
    assert wiz.preview_start.isEnabled()


def test_preview_of_a_takeout_already_cleaned_offers_only_close(wiz):
    wiz.show_preview(counts(photos=0, other_files=0, json_files=0, already_cleaned=True))
    assert "Duplicates skipped: 4" in wiz.preview_skipped.text()
    assert wiz.preview_space.isHidden()
    assert wiz.preview_reason.text() == cw.ALREADY_CLEANED_MESSAGE
    assert wiz.preview_start.isHidden() and not wiz.preview_close.isHidden()
    assert not wiz.working
    wiz.show_preview(counts())  # a later, normal preview
    assert not wiz.preview_start.isHidden() and wiz.preview_close.isHidden()
    assert "verifies the copies" in wiz.preview_reason.text()


def test_preview_and_resume_keep_folders_and_verification_visible(wiz, state):
    to_analyse(wiz)
    wiz.show_preview(counts())
    for path in (IN, OUT):
        assert str(path) in wiz.preview_paths.text()
    wiz.preview_start.click()
    wiz.show_error("The disk is full.")
    assert "Keep the original Takeout" in wiz.copy_status.text()
    assert str(OUT) in wiz.copy_paths.text()
    state["mode"] = "resume"
    wiz.show_cancelled()
    assert "resume" in wiz.output_notice.text()
    assert wiz.output_next.text() == "Analyse to resume"
    wiz.output_next.click()
    wiz.show_preview(counts())
    assert wiz.preview_start.text() == "Resume copying"
    assert "verifies the copies" in wiz.preview_reason.text()


def test_add_to_library_shows_progress_then_the_result_in_its_bar(wiz):
    wiz.show_done(done())
    assert wiz.add_bar.isHidden()
    wiz.add_to_library()
    assert not wiz.add_bar.isHidden() and not wiz.add_button.isEnabled()
    wiz.show_adding(5, 20)
    assert wiz.add_bar.value() == 5 and wiz.add_bar.format() == "Adding 5 of 20 images"
    wiz.show_add_failed("Not finished")
    assert wiz.add_bar.format() == "Not finished" and wiz.add_button.isEnabled()
    wiz.add_to_library()
    wiz.show_added("Added 3 images")
    assert wiz.add_bar.format() == "Added 3 images" and wiz.add_bar.value() == 1
    wiz.show_add_failed("")  # refused before it started
    assert wiz.add_bar.isHidden()


def test_added_message():
    assert cw.added_message(1, 0) == "Added 1 image"
    assert cw.added_message(2822, 5) == "Added 2,822 images and 5 albums"


def test_format_bytes():
    assert cw.format_bytes(5) == "5 B"
    assert cw.format_bytes(2048) == "2.0 KB"
    assert cw.format_bytes(3 * 1024**3) == "3.0 GB"


def test_done_safe_wording(wiz):
    wiz.show_done(done(copied=12))
    assert wiz.done_summary.text() == (
        "All 12 files copied and verified. You can delete the original Takeout folder if you "
        "want; Imagory never does."
    )
    assert wiz.done_summary.textFormat() == cw.Qt.TextFormat.PlainText
    assert wiz.done_result.heading.text() == "Copies verified"
    assert wiz.add_button.objectName() == "primary"


def test_done_failures_listed_plain(wiz):
    wiz.show_done(done(safe_to_delete=False, failed=("a/<b>x</b>.jpg",), unaccounted=("c.mov",)))
    assert "copied and verified" not in wiz.done_summary.text()
    details = wiz.done_details.text()
    assert "a/<b>x</b>.jpg" in details and "c.mov" in details
    assert wiz.done_details.textFormat() == cw.Qt.TextFormat.PlainText
    assert wiz.done_result.heading.text() == "Verification incomplete"
    assert wiz.open_report_button.objectName() == "primary"


def test_done_buttons_emit_paths(wiz, qtbot):
    wiz.show_done(done())
    with qtbot.waitSignal(wiz.open_folder_requested) as f:
        wiz.open_folder_button.click()
    assert f.args == [OUT]
    with qtbot.waitSignal(wiz.open_report_requested) as r:
        wiz.open_report_button.click()
    assert r.args == [REPORT]


def test_swap_offer_only_for_source_inputs(wiz, qtbot):
    wiz.show_done(done())
    with qtbot.waitSignal(wiz.add_to_library_requested):
        wiz.add_button.click()
    assert not wiz.swap_button.isVisible()
    wiz.show_done(done(input_is_source=True))
    assert not wiz.swap_button.isVisible()
    wiz.add_button.click()
    assert wiz.swap_button.isVisible()
    with qtbot.waitSignal(wiz.swap_requested):
        wiz.swap_button.click()


def step_states(wiz) -> list[str]:
    return [label.property("step") for label in wiz.steps.labels]


def test_step_indicator_follows_the_pages(wiz):
    assert [label.text() for label in wiz.steps.labels[:2]] == ["1 Input", "2 Output"]
    assert step_states(wiz) == ["current"] + ["todo"] * 5
    to_analyse(wiz)
    assert step_states(wiz) == ["done", "done", "current"] + ["todo"] * 3
    assert wiz.steps.labels[0].text() == "✓ Input"
    wiz.show_done(done())
    assert step_states(wiz) == ["done"] * 5 + ["current"]
    assert wiz.steps.accessibleName() == "Step 6 of 6: Done"
    wiz.show_cancelled()  # going back unmarks the later steps
    assert step_states(wiz) == ["done", "current"] + ["todo"] * 4


def test_problems_are_toned_and_cleared(wiz, state):
    state["input"] = (False, "does not look like Takeout")
    wiz.set_input(IN)
    assert wiz.input_message.property("tone") == "warning"
    state["mode"] = "refused"
    wiz.set_output(OUT)
    assert wiz.output_message.property("tone") == "error"
    state["mode"] = "new"
    wiz.set_output(OUT)
    assert wiz.output_message.property("tone") == ""
    wiz.output_next.click()
    wiz.show_error("disk full")
    assert wiz.analyse_status.property("tone") == "error"
    wiz.analyse_cancel.click()
    wiz.output_next.click()
    assert wiz.analyse_status.property("tone") == ""
    wiz.show_preview(counts(bytes_to_copy=2048, free_bytes=1024))
    assert wiz.preview_reason.property("tone") == "error"
    wiz.show_preview(counts())
    assert wiz.preview_reason.property("tone") == ""
    wiz.show_done(done(safe_to_delete=False))
    assert wiz.done_result.heading.property("tone") == "warning"
