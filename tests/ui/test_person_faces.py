"""The person's Faces section and the Review suggestions dialog."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path  # noqa: E402

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QPixmap  # noqa: E402
from PySide6.QtWidgets import QVBoxLayout, QWidget  # noqa: E402

from imagory import db  # noqa: E402
from imagory.ui.person_faces import (  # noqa: E402
    PAGE_SIZE,
    SUGGESTED_CONFIRMED,
    FacesStrip,
    ReviewSuggestionsDialog,
)
from imagory.ui.photo_grid import ThumbnailProvider  # noqa: E402

NO_MODS = Qt.KeyboardModifier.NoModifier
CTRL, SHIFT = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier


class FlatCrops(ThumbnailProvider):
    def thumbnail(self, index, item):
        pixmap = QPixmap(64, 64)
        pixmap.fill(QColor("#7A9CC6"))
        return pixmap


def crop(face_id: int) -> db.FaceCrop:
    return db.FaceCrop(face_id, face_id, "m", "ab" * 8, 0, Path("p.jpg"), (0.2, 0.2, 0.6, 0.6))


def faces(*assignments: str) -> list[db.PersonFace]:
    return [db.PersonFace(crop(i + 1), a) for i, a in enumerate(assignments)]


def click(tile, modifiers=NO_MODS):
    tile.clicked.emit(modifiers)


def make_strip(qtbot, *assignments):
    strip = FacesStrip(FlatCrops())
    strip.resize(600, 140)
    host = QWidget()  # the strip hides itself, so show it through a parent
    qtbot.addWidget(host)
    QVBoxLayout(host).addWidget(strip)
    host.show()
    strip.host = host  # keep the parent alive
    strip.set_person("Ana", faces(*assignments))
    strip.set_expanded(True)
    return strip


def test_section_starts_collapsed_with_counts_in_its_header(qtbot):
    strip = FacesStrip(FlatCrops())
    qtbot.addWidget(strip)
    strip.set_person("Ana", faces("confirmed", "auto"))
    strip.show()
    assert not strip.expanded and not strip.body.isVisible()
    assert strip.header_button.text() == "Faces  ·  2 faces"
    strip.set_suggestions(3)
    assert strip.header_button.text() == "Faces  ·  2 faces  ·  3 suggestions to review"
    strip.set_suggestions(1)
    assert strip.header_button.text().endswith("1 suggestion to review")
    strip.set_suggestions(0)
    assert strip.header_button.text().endswith("no suggestions")
    strip.header_button.click()
    assert strip.body.isVisible()
    strip.header_button.click()
    assert not strip.body.isVisible()


def test_use_as_cover_button_needs_exactly_one_face(qtbot):
    strip = make_strip(qtbot, "confirmed", "confirmed")
    assert not strip.cover_button.isEnabled()
    click(strip.tiles()[1])
    with qtbot.waitSignal(strip.coverRequested) as sig:
        strip.cover_button.click()
    assert sig.args == [2]
    click(strip.tiles()[0], CTRL)
    assert not strip.cover_button.isEnabled()


def test_strip_suggests_confirming_faces_until_there_are_enough(qtbot):
    strip = make_strip(qtbot, "confirmed", "auto")
    assert strip.hint.isVisible() and "(1 so far)" in strip.hint.text()
    strip.set_person("Ana", faces(*["confirmed"] * SUGGESTED_CONFIRMED))
    assert not strip.hint.isVisible()


def test_strip_is_hidden_without_faces(qtbot):
    strip = make_strip(qtbot)
    assert not strip.isVisible()
    strip.set_person("Ana", faces("confirmed"))
    assert strip.isVisible()
    strip.set_person("Ana", [])
    assert not strip.isVisible()


def test_click_ctrl_and_shift_select(qtbot):
    strip = make_strip(qtbot, *["confirmed"] * 5)
    tiles = strip.tiles()
    click(tiles[1])
    assert strip.selected_ids() == [2]
    click(tiles[3])  # a plain click replaces the selection
    assert strip.selected_ids() == [4]
    click(tiles[0], CTRL)
    assert strip.selected_ids() == [1, 4]
    click(tiles[4], CTRL)
    click(tiles[4], CTRL)  # Ctrl toggles off
    assert strip.selected_ids() == [1, 4]
    click(tiles[1], SHIFT)  # from the last anchor (tile 4, toggled) to tile 1
    assert strip.selected_ids() == [2, 3, 4, 5]


def test_not_button_follows_the_selection_and_emits_ids(qtbot):
    strip = make_strip(qtbot, "confirmed", "auto", "confirmed")
    assert strip.reject_button.text() == "Not Ana"
    assert not strip.reject_button.isEnabled()
    click(strip.tiles()[0])
    click(strip.tiles()[2], CTRL)
    assert strip.reject_button.isEnabled()
    with qtbot.waitSignal(strip.rejectRequested) as sig:
        strip.reject_button.click()
    assert sig.args == [[1, 3]]


def test_new_person_clears_the_selection(qtbot):
    strip = make_strip(qtbot, "confirmed", "confirmed")
    click(strip.tiles()[0])
    strip.set_person("Bo", [db.PersonFace(crop(9), "confirmed")])
    assert strip.selected_ids() == []
    assert strip.reject_button.text() == "Not Bo"
    assert not strip.reject_button.isEnabled()


def test_a_refresh_keeps_the_selected_faces_that_are_still_there(qtbot):
    strip = make_strip(qtbot, "confirmed", "confirmed", "confirmed")
    click(strip.tiles()[2])
    click(strip.tiles()[0], CTRL)
    strip.set_person("Ana", faces("confirmed", "confirmed"))  # face 3 is gone
    assert strip.selected_ids() == [1]
    assert strip.reject_button.isEnabled()
    click(strip.tiles()[1], SHIFT)  # the anchor survived too
    assert strip.selected_ids() == [1, 2]


def test_use_as_cover_from_the_context_menu(qtbot):
    strip = make_strip(qtbot, "confirmed", "auto")
    menu = strip.context_menu(strip.tiles()[1])
    assert [a.text() for a in menu.actions()] == ["Use as cover"]
    with qtbot.waitSignal(strip.coverRequested) as sig:
        menu.actions()[0].trigger()
    assert sig.args == [2]


def test_review_button_emits(qtbot):
    strip = make_strip(qtbot, "confirmed")
    with qtbot.waitSignal(strip.reviewRequested):
        strip.review_button.click()


def test_auto_faces_are_marked_with_a_tooltip(qtbot):
    strip = make_strip(qtbot, "confirmed", "auto")
    confirmed, auto = strip.tiles()
    assert auto.toolTip() == "Found by face recognition"
    assert confirmed.toolTip() == ""
    assert auto.grab().toImage() != confirmed.grab().toImage()  # the dashed ring


def test_disabled_strip_locks_buttons_and_menu(qtbot):
    strip = make_strip(qtbot, "confirmed")
    click(strip.tiles()[0])
    strip.set_actions_enabled(False)
    assert not strip.reject_button.isEnabled()
    assert not strip.review_button.isEnabled()
    assert not strip.context_menu(strip.tiles()[0]).actions()[0].isEnabled()
    strip.set_actions_enabled(True)
    assert strip.reject_button.isEnabled()
    assert strip.review_button.isEnabled()


def test_keyboard_selects_a_crop(qtbot):
    strip = make_strip(qtbot, "confirmed", "confirmed")
    qtbot.keyClick(strip.tiles()[1], Qt.Key.Key_Space)
    assert strip.selected_ids() == [2]


# --- Review suggestions ---


def suggestion(face_id):
    return db.FaceSuggestion(crop(face_id), (face_id,))


def make_dialog(qtbot, count):
    dialog = ReviewSuggestionsDialog("Ana", FlatCrops())
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.set_candidates([suggestion(i + 1) for i in range(count)])
    return dialog


def test_clicking_a_face_cycles_yes_no_unset(qtbot):
    dialog = make_dialog(qtbot, 3)
    tile = dialog.tiles()[0]
    states = []
    for _ in range(4):
        click(tile)
        states.append(tile.answer)
    assert states == [True, False, None, True]
    assert "Yes" in tile.toolTip()


def test_keyboard_cycles_a_face(qtbot):
    dialog = make_dialog(qtbot, 2)
    qtbot.keyClick(dialog.tiles()[1], Qt.Key.Key_Return)
    assert dialog.tiles()[1].answer is True


def test_states_look_different(qtbot):
    dialog = make_dialog(qtbot, 3)
    yes, no, unset = dialog.tiles()
    click(yes)
    click(no)
    click(no)
    images = [t.grab().toImage() for t in (yes, no, unset)]
    assert images[0] != images[1] != images[2] != images[0]


def test_done_emits_the_page_answers_and_closes_after_the_last_page(qtbot):
    dialog = make_dialog(qtbot, 3)
    tiles = dialog.tiles()
    click(tiles[0])
    click(tiles[1])
    click(tiles[1])
    with qtbot.waitSignal(dialog.answered) as sig:
        dialog.done_button.click()
    assert sig.args == [[suggestion(1)], [suggestion(2)]]  # the third face was skipped
    assert not dialog.isVisible()
    assert dialog.result() == dialog.DialogCode.Accepted


def test_candidates_come_in_pages_of_fifty(qtbot):
    dialog = make_dialog(qtbot, PAGE_SIZE + 5)
    assert len(dialog.tiles()) == PAGE_SIZE
    assert dialog.page_label.text() == "Page 1 of 2"
    click(dialog.tiles()[0])
    with qtbot.waitSignal(dialog.answered) as sig:
        dialog.done_button.click()
    assert sig.args == [[suggestion(1)], []]
    assert dialog.isVisible()
    assert [t.crop.face_id for t in dialog.tiles()] == list(range(PAGE_SIZE + 1, PAGE_SIZE + 6))
    assert dialog.page_label.text() == "Page 2 of 2"
    with qtbot.waitSignal(dialog.answered) as sig:
        dialog.done_button.click()
    assert sig.args == [[], []]
    assert not dialog.isVisible()


def test_empty_state_names_the_person(qtbot):
    dialog = make_dialog(qtbot, 0)
    assert dialog.empty.isVisible()
    assert dialog.empty.text() == "No more suggestions for Ana."
    assert not dialog.done_button.isVisible()
    assert not dialog.scroll.isVisible()


def test_busy_line_replaces_the_empty_state_while_ranking(qtbot):
    dialog = make_dialog(qtbot, 0)
    dialog.set_busy("Looking for faces…")
    assert dialog.busy.isVisible()
    assert dialog.busy.text() == "Looking for faces…"
    assert not dialog.empty.isVisible()
    dialog.set_candidates([suggestion(1)])
    dialog.set_busy(None)
    assert not dialog.busy.isVisible()
    assert dialog.done_button.isVisible()
    assert len(dialog.tiles()) == 1


def test_review_dialog_shows_a_name_with_markup_as_text(qtbot, tmp_path):
    from imagory.ui.face_crops import FaceCrops
    from imagory.ui.person_faces import ReviewSuggestionsDialog

    dialog = ReviewSuggestionsDialog("<i>Bo</i> & Co", FaceCrops(tmp_path))
    qtbot.addWidget(dialog)
    assert "&lt;i&gt;Bo&lt;/i&gt; &amp; Co" in dialog.intro.text()


def test_only_done_is_the_default_button_of_the_review_dialog(qtbot, tmp_path):
    from PySide6.QtWidgets import QPushButton

    from imagory.ui.face_crops import FaceCrops

    dialog = ReviewSuggestionsDialog("Bo", FaceCrops(tmp_path))
    qtbot.addWidget(dialog)
    dialog.set_candidates([suggestion(1)])
    dialog.show()
    buttons = {b.text(): b for b in dialog.findChildren(QPushButton)}
    assert buttons["Done"].isDefault()
    assert not buttons["Close"].autoDefault() and not buttons["Close"].isDefault()
