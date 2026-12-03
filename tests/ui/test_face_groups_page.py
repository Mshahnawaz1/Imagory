"""The Unnamed groups page (face recognition phase 4)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtWidgets import QInputDialog, QLabel  # noqa: E402

from imagory.db import FaceCrop, FaceGroup  # noqa: E402
from imagory.ui.face_crops import FaceCrops  # noqa: E402
from imagory.ui.face_groups_page import FaceGroupsPage  # noqa: E402


def group(gid: int, faces: int, hidden: bool = False) -> FaceGroup:
    crop = FaceCrop(gid, gid, "m", f"{gid:032x}", 0, Path("none.jpg"), (0.1, 0.1, 0.5, 0.5))
    return FaceGroup(gid, faces, faces, crop, hidden)


@pytest.fixture
def page(qtbot, tmp_path):
    crops = FaceCrops(tmp_path / "library")
    page = FaceGroupsPage(crops)
    qtbot.addWidget(page)
    page.resize(900, 700)
    page.show()
    return page


def fill(page):
    """Groups 1 and 2 (5 and 3 faces, 1 suggested as Ana), 3 (2 faces), 4 (hidden)."""
    page.set_groups(
        [
            (group(1, 5), (7, "Ana")),
            (group(2, 3), None),
            (group(3, 2), None),
            (group(4, 4, hidden=True), (8, "Bo")),
        ]
    )


def tile(page, gid):
    return next(t for t in page.tiles() if t.group.id == gid)


def click(tile, modifier=Qt.KeyboardModifier.NoModifier, qtbot=None):
    qtbot.mouseClick(tile, Qt.MouseButton.LeftButton, modifier, QPoint(tile.width() // 2, 4))


def test_empty_state(page):
    page.set_groups([])
    assert page.empty.isVisible()
    assert not page.other.isVisible() and not page.hidden.isVisible()
    fill(page)
    assert not page.empty.isVisible()


def test_sections_and_counts(page, qtbot):
    fill(page)
    assert [t.group.id for t in page.main.tiles] == [1, 2]
    assert [t.group.id for t in page.other.flow.tiles] == [3]
    assert [t.group.id for t in page.hidden.flow.tiles] == [4]
    assert "Other faces" in page.other.toggle.text() and page.other.toggle.text().endswith("1")
    assert "Hidden groups" in page.hidden.toggle.text() and page.hidden.toggle.text().endswith("1")
    assert not page.other.flow.isVisible() and not page.hidden.flow.isVisible()
    qtbot.mouseClick(page.other.toggle, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(page.hidden.toggle, Qt.MouseButton.LeftButton)
    assert page.other.flow.isVisible() and page.hidden.flow.isVisible()
    assert "5 faces" in {label.text() for label in tile(page, 1).findChildren(QLabel)}


def test_enter_in_the_name_box_emits_the_name(page, qtbot):
    fill(page)
    box = tile(page, 2).name_box
    with qtbot.assertNotEmitted(page.nameEntered):
        qtbot.keyClick(box, Qt.Key.Key_Return)  # empty
        box.setText("   ")
        qtbot.keyClick(box, Qt.Key.Key_Return)
    box.setText(" Cy ")
    with qtbot.waitSignal(page.nameEntered) as signal:
        qtbot.keyClick(box, Qt.Key.Key_Return)
    assert signal.args == [[2], "Cy"]


def test_completer_offers_people_names(page):
    fill(page)
    page.set_people_names(["Ana", "Bo"])
    completer = tile(page, 1).name_box.completer()
    completer.setCompletionPrefix("an")
    assert completer.completionCount() == 1


def test_suggestion_chip_answers(page, qtbot):
    fill(page)
    first, plain = tile(page, 1), tile(page, 2)
    assert first.chip.isVisible() and not plain.chip.isVisible()
    assert plain.height() == first.height()
    with qtbot.waitSignal(page.suggestionAnswered) as yes:
        qtbot.mouseClick(first.yes, Qt.MouseButton.LeftButton)
    with qtbot.waitSignal(page.suggestionAnswered) as no:
        qtbot.mouseClick(first.no, Qt.MouseButton.LeftButton)
    assert yes.args == [1, 7, True]
    assert no.args == [1, 7, False]


def test_hide_and_unhide_from_the_menu(page, qtbot):
    fill(page)
    with qtbot.waitSignal(page.hideRequested) as hide:
        tile(page, 2).hide_action.trigger()
    assert hide.args == [[2]]
    assert tile(page, 4).hide_action.text() == "Unhide"
    assert not tile(page, 4).name_box.isVisible() and not tile(page, 4).chip.isVisible()
    with qtbot.waitSignal(page.unhideRequested) as unhide:
        tile(page, 4).hide_action.trigger()
    assert unhide.args == [4]


def test_selection_and_name_these(page, qtbot, monkeypatch):
    fill(page)
    click(tile(page, 1), qtbot=qtbot)
    assert not page.name_these.isVisible()
    click(tile(page, 3), Qt.KeyboardModifier.ControlModifier, qtbot)
    assert page.selected_ids() == [1, 3]
    assert page.name_these.isVisible()
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Dee", True))
    with qtbot.waitSignal(page.nameEntered) as named:
        qtbot.mouseClick(page.name_these, Qt.MouseButton.LeftButton)
    assert named.args == [[1, 3], "Dee"]
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("", False))
    with qtbot.assertNotEmitted(page.nameEntered):
        qtbot.mouseClick(page.name_these, Qt.MouseButton.LeftButton)


def test_shift_click_selects_a_range_and_ctrl_click_toggles(page, qtbot):
    fill(page)
    click(tile(page, 1), qtbot=qtbot)
    click(tile(page, 3), Qt.KeyboardModifier.ShiftModifier, qtbot)
    assert page.selected_ids() == [1, 2, 3]
    click(tile(page, 2), Qt.KeyboardModifier.ControlModifier, qtbot)
    assert page.selected_ids() == [1, 3]
    click(tile(page, 2), qtbot=qtbot)
    assert page.selected_ids() == [2]
    assert not page.name_these.isVisible()


def test_hidden_groups_are_never_selected(page, qtbot):
    fill(page)
    click(tile(page, 1), qtbot=qtbot)
    click(tile(page, 4), Qt.KeyboardModifier.ShiftModifier, qtbot)
    assert page.selected_ids() == [1, 2, 3]
    click(tile(page, 4), Qt.KeyboardModifier.ControlModifier, qtbot)
    assert page.selected_ids() == [1, 2, 3]


def test_hide_in_a_selected_tile_hides_the_selection(page, qtbot):
    fill(page)
    click(tile(page, 1), qtbot=qtbot)
    click(tile(page, 2), Qt.KeyboardModifier.ControlModifier, qtbot)
    with qtbot.waitSignal(page.hideRequested) as hide:
        tile(page, 2).hide_action.trigger()
    assert hide.args == [[1, 2]]
    with qtbot.waitSignal(page.hideRequested) as other:
        tile(page, 3).hide_action.trigger()  # not selected: only itself
    assert other.args == [[3]]


def test_set_groups_clears_the_selection(page, qtbot):
    fill(page)
    click(tile(page, 1), qtbot=qtbot)
    click(tile(page, 2), Qt.KeyboardModifier.ControlModifier, qtbot)
    fill(page)
    assert page.selected_ids() == []
    assert not page.name_these.isVisible()


def test_actions_disabled(page, qtbot):
    fill(page)
    click(tile(page, 1), qtbot=qtbot)
    click(tile(page, 2), Qt.KeyboardModifier.ControlModifier, qtbot)
    page.set_actions_enabled(False)
    for t in page.tiles():
        assert not t.name_box.isEnabled() and not t.menu_button.isEnabled()
    assert not tile(page, 1).yes.isEnabled() and not tile(page, 1).no.isEnabled()
    assert not page.name_these.isEnabled()
    page.set_groups([(group(9, 4), None)])  # new tiles start disabled too
    assert not tile(page, 9).name_box.isEnabled()
    page.set_actions_enabled(True)
    assert tile(page, 9).name_box.isEnabled()


def test_tile_repaints_when_a_crop_is_ready(page, qtbot, tmp_path):
    photo = tmp_path / "a.jpg"
    Image.new("RGB", (200, 200), "teal").save(photo)
    crop = FaceCrop(1, 1, "m", "ab" * 16, 0, photo, (0.2, 0.2, 0.5, 0.5))
    page.set_groups([(FaceGroup(1, 4, 4, crop, False), None)])
    assert page.crops.thumbnail(0, crop) is None
    with qtbot.waitSignal(page.crops.ready, timeout=5000):
        pass
    assert page.crops.thumbnail(0, crop) is not None
