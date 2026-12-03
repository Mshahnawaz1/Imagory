"""Face boxes in the viewer: F toggles them, they paint at fit and zoomed, a click on a box
emits faceClicked, and the window's box menu (Name this face…, Not <name>, Hide this face)
with the fake helper (offscreen Qt)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtWidgets import QInputDialog, QMessageBox  # noqa: E402

from imagory import db  # noqa: E402
from imagory.ui.viewer import face_rect, image_rect  # noqa: E402
from tests.ui import test_face_groups_wiring as wiring  # noqa: E402
from tests.ui import test_viewer_browsing as browsing  # noqa: E402

# The fixtures of the face page tests: the fake extension, a scanned library, a face run.
fake_extension, boxes, before, window = (
    wiring.fake_extension,
    wiring.boxes,
    wiring.before,
    wiring.window,
)
photos, faced = wiring.photos, wiring.faced
conn, make_viewer = browsing.conn, browsing.make_viewer

pytestmark = pytest.mark.usefixtures("qapp")

ANA = db.PhotoFace(1, (0.1, 0.2, 0.3, 0.4), 7, "Ana", "confirmed")
AUTO = db.PhotoFace(2, (0.6, 0.2, 0.2, 0.2), 7, "Ana", "auto")
UNNAMED = db.PhotoFace(3, (0.6, 0.6, 0.2, 0.2), None, None, None)


# --- the viewer widget ---------------------------------------------------------------------


def test_photo_shown_is_emitted_for_each_photo_and_clears_the_boxes(qtbot, conn, tmp_path):
    viewer, _ = make_viewer(qtbot, conn, tmp_path)
    shown = []
    viewer.photoShown.connect(shown.append)
    viewer.set_faces([ANA])
    qtbot.keyClick(viewer, Qt.Key.Key_Right)
    assert shown == [viewer.current_photo_id()]
    assert viewer.canvas._faces == []


def test_f_toggles_the_boxes_across_photos_and_they_start_off(qtbot, conn, tmp_path):
    viewer, _ = make_viewer(qtbot, conn, tmp_path)
    viewer.set_faces([ANA, AUTO, UNNAMED])
    assert not viewer.canvas.faces_visible and viewer.canvas.face_rects() == []
    qtbot.keyClick(viewer, Qt.Key.Key_F)
    assert len(viewer.canvas.face_rects()) == 3
    qtbot.keyClick(viewer, Qt.Key.Key_Right)
    assert viewer.canvas.faces_visible  # the choice stays across photos
    viewer.show_photo(viewer.photos, viewer._sources, 0)
    assert not viewer.canvas.faces_visible  # opening the viewer again starts with boxes off


def test_the_faces_button_shows_only_with_faces_and_follows_f(qtbot, conn, tmp_path):
    viewer, _ = make_viewer(qtbot, conn, tmp_path)
    assert viewer.faces_button.isHidden()  # no faces, no button
    viewer.set_faces([ANA])
    assert not viewer.faces_button.isHidden() and not viewer.faces_button.isChecked()
    viewer.faces_button.click()
    assert viewer.canvas.faces_visible
    qtbot.keyClick(viewer, Qt.Key.Key_F)
    assert not viewer.canvas.faces_visible and not viewer.faces_button.isChecked()
    viewer.set_faces([])
    assert viewer.faces_button.isHidden()


def test_boxes_paint_and_follow_zoom_and_pan(qtbot, conn, tmp_path):
    viewer, _ = make_viewer(qtbot, conn, tmp_path)
    canvas = viewer.canvas
    viewer.set_faces([ANA, AUTO, UNNAMED])
    qtbot.keyClick(viewer, Qt.Key.Key_F)
    canvas.grab()  # paints boxes and names at fit without error
    fitted = canvas.face_rects()[0][1]
    canvas.zoom_by(8, fitted.center())  # larger than the canvas, so it can pan
    zoomed = canvas.face_rects()[0][1]
    assert zoomed.width() == pytest.approx(fitted.width() * 8)
    scale = canvas._fit_scale() * canvas.zoom
    image = image_rect((80, 60), (canvas.width(), canvas.height()), scale, canvas.offset.toTuple())
    assert zoomed.getRect() == pytest.approx(face_rect(ANA.box, image))
    canvas.grab()
    canvas.pan_by(QPoint(-30, 0).toPointF())
    assert canvas.face_rects()[0][1].left() != pytest.approx(zoomed.left())
    canvas.grab()


def test_a_click_on_a_box_emits_face_clicked_but_a_drag_does_not(qtbot, conn, tmp_path):
    viewer, _ = make_viewer(qtbot, conn, tmp_path)
    canvas = viewer.canvas
    clicked = []
    viewer.faceClicked.connect(lambda face_id, pos: clicked.append(face_id))
    viewer.set_faces([ANA, UNNAMED])
    box = canvas.rect().center()
    qtbot.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=box)  # boxes off: nothing to hit
    qtbot.keyClick(viewer, Qt.Key.Key_F)
    box = canvas.face_rects()[0][1].center().toPoint()
    qtbot.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=box)
    qtbot.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))  # off every box
    canvas.zoom_by(8, box.toPointF())
    qtbot.mousePress(canvas, Qt.MouseButton.LeftButton, pos=box)
    qtbot.mouseMove(canvas, box + QPoint(40, 0))
    qtbot.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=box + QPoint(40, 0))
    assert clicked == [ANA.face_id]


# --- the window: faces passed in and the box menu ------------------------------------------


def open_photo(window, qtbot, name: str) -> list[db.PhotoFace]:
    """Open the viewer on the photo with that file name and return the faces it was given."""
    qtbot.waitUntil(lambda: window.grid_source.complete)
    index = next(i for i, p in enumerate(window.photos) if p.relative_path == name)
    window.open_viewer(index)
    return window.viewer.canvas._faces


def menu_texts(window, face_id: int) -> list[tuple[str, bool]]:
    menu = window.face_groups.face_menu(face_id)
    return [(a.text(), a.isEnabled()) for a in menu.actions()]


def trigger(window, face_id: int, text: str) -> None:
    menu = window.face_groups.face_menu(face_id)
    next(a for a in menu.actions() if a.text() == text).trigger()


def test_the_viewer_gets_the_photos_faces(faced, qtbot):
    window = faced
    assert [f.name for f in open_photo(window, qtbot, "person-1.jpg")] == [None]
    qtbot.keyClick(window.viewer, Qt.Key.Key_Right)
    assert window.viewer.canvas._faces == db.photo_faces(
        window.conn, window.viewer.current_photo_id(), wiring.MODEL
    )
    assert open_photo(window, qtbot, "nobody.jpg") == []


def test_name_not_and_hide_from_the_box_menu(faced, qtbot, boxes, monkeypatch):
    window = faced
    (face,) = open_photo(window, qtbot, "person-1.jpg")
    assert menu_texts(window, face.face_id) == [("Name this face…", True), ("Hide this face", True)]
    monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda *a, **k: ("Ana", True)))

    trigger(window, face.face_id, "Name this face…")
    (named,) = window.viewer.canvas._faces
    assert (named.name, named.assignment) == ("Ana", "confirmed")
    assert boxes["question"] == []  # a new name needs no confirmation
    assert window.statusBar().currentMessage() == "Named 1 face “Ana”."
    assert menu_texts(window, face.face_id)[1] == ("Not Ana", True)

    trigger(window, face.face_id, "Not Ana")
    assert window.viewer.canvas._faces[0].person_id is None
    assert window.conn.execute("SELECT COUNT(*) FROM face_rejections").fetchone()[0] == 1

    trigger(window, face.face_id, "Hide this face")
    assert window.viewer.canvas._faces == []
    assert db.photo_faces(window.conn, window.viewer.current_photo_id(), wiring.MODEL) == []
    assert window.pages.currentWidget() is window.viewer  # the viewer stays open


def test_naming_a_face_with_an_existing_name_asks_first(faced, qtbot, monkeypatch):
    window = faced
    wiring.tag(window.conn, "nobody.jpg", "Ana")
    ana = wiring.person(window, "Ana").id
    (face,) = open_photo(window, qtbot, "person-1.jpg")
    monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda *a, **k: ("ana", True)))
    answers = iter([QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: next(answers)))

    window.face_groups.name_face(face)
    assert db.person_faces(window.conn, ana, wiring.MODEL) == []  # cancelled
    window.face_groups.name_face(face)

    assert [f.crop.face_id for f in db.person_faces(window.conn, ana, wiring.MODEL)] == [
        face.face_id
    ]
    assert window.viewer.canvas._faces[0].name == "Ana"
    assert window.statusBar().currentMessage() == "Named 1 face “Ana”."


def test_the_box_menu_is_off_while_results_are_applied(faced, qtbot, monkeypatch):
    window = faced
    (face,) = open_photo(window, qtbot, "person-1.jpg")
    monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda *a, **k: ("Bo", True)))
    window.faces._on_applying(True)

    assert menu_texts(window, face.face_id) == [
        ("Name this face…", False),
        ("Hide this face", False),
    ]
    window.face_groups.name_face(face)
    window.face_groups.hide_face(face)
    assert window.viewer.canvas._faces == [face]
    assert wiring.person_names(window) == []

    window.faces._on_applying(False)
    assert all(enabled for _text, enabled in menu_texts(window, face.face_id))


def test_a_gone_face_gives_an_empty_menu(faced, qtbot):
    window = faced
    open_photo(window, qtbot, "person-1.jpg")
    assert window.face_groups.face_menu(999_999).isEmpty()


def test_the_canvas_is_the_dark_viewer_stage_in_the_light_theme(qtbot, qapp, conn, tmp_path):
    from PySide6.QtGui import QColor, QImage

    from imagory.ui.theme import LIGHT_MODE, VIEWER_BACKGROUND, apply_theme, current_mode

    before = current_mode(qapp)
    apply_theme(qapp, LIGHT_MODE)  # the app stylesheet used to repaint the canvas in paper
    try:
        viewer, _ = make_viewer(qtbot, conn, tmp_path)
        viewer.canvas.set_image(QImage(), "No photo")
        corner = viewer.canvas.grab().toImage().pixelColor(1, 1)
        assert corner.name() == QColor(VIEWER_BACKGROUND).name()
    finally:
        apply_theme(qapp, before)
