"""Exercise the editor through its viewer and verify the exported copies."""

from pathlib import Path
from threading import Event

import pytest
from PIL import ExifTags, Image, ImageDraw
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QPushButton

from imagory import db
from imagory.image_editing import (
    Adjustments,
    Markup,
    load_edit_preview,
    render_edits,
    save_edited_copy,
)
from imagory.ui import image_editor
from imagory.ui.viewer import PhotoViewer
from tests.imaging import make_image
from tests.ui.test_viewer_browsing import NOW, record


def make_source(path: Path) -> None:
    image = Image.new("RGBA", (120, 80))
    ImageDraw.Draw(image).rectangle((0, 0, 59, 79), fill=(40, 96, 200, 255))
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 7
    exif[ExifTags.Base.Make] = "Test camera"
    exif[ExifTags.IFD.Exif] = {ExifTags.Base.DateTimeOriginal: "2023:03:04 12:34:00"}
    image.save(path, exif=exif)


@pytest.mark.parametrize(
    ("format_", "suffix"), [("JPEG", ".jpg"), ("PNG", ".png"), ("WebP", ".webp")]
)
def test_save_copy_preserves_capture_data_and_source(tmp_path, format_, suffix):
    source = tmp_path / "phone.png"
    make_source(source)
    sidecar = source.with_suffix(".png.json")
    sidecar.write_text("{}")
    originals = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in (source, sidecar)}
    preview = load_edit_preview(source, (60, 60))
    assert preview.size == (80, 120)
    edits = (Image.Transpose.ROTATE_90, (10, 10, 110, 70), Image.Transpose.FLIP_LEFT_RIGHT)
    edited_preview, size = render_edits(preview.image, preview.size, edits)
    assert size == (100, 60) and edited_preview.size == (50, 30)

    copy = tmp_path / f"phone-edited{suffix}"
    assert save_edited_copy(source, copy, format_, preview.stamp, edits, Event())
    with Image.open(copy) as image:
        assert image.format == format_.upper() and image.size == size
        exif = image.getexif()
        assert ExifTags.Base.Orientation not in exif
        assert exif[ExifTags.Base.Make] == "Test camera"
        assert (
            exif.get_ifd(ExifTags.IFD.Exif)[ExifTags.Base.DateTimeOriginal] == "2023:03:04 12:34:00"
        )
        for x in (5, 45):
            sample = edited_preview.getpixel((x, 15))
            exported = image.getpixel((x * 2, 30))
            if format_ == "JPEG":
                expected = sample[:3] if sample[3] else (255, 255, 255)
                assert all(
                    abs(actual - wanted) <= 4
                    for actual, wanted in zip(exported, expected, strict=True)
                )
            else:
                assert exported == sample
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in originals} == originals
    with pytest.raises(FileExistsError):
        save_edited_copy(source, copy, format_, preview.stamp, edits, Event())
    assert not list(tmp_path.glob(".imagory-edit-*"))


def test_export_cleans_partial_file_on_cancel_or_codec_error(tmp_path, monkeypatch):
    source = tmp_path / "photo.png"
    make_source(source)
    preview = load_edit_preview(source, (80, 120))
    destination = tmp_path / "copy.png"
    cancelled = Event()

    def interrupt(_image, temporary, **_kwargs):
        temporary.write_bytes(b"partial")
        cancelled.set()

    monkeypatch.setattr(Image.Image, "save", interrupt)
    assert not save_edited_copy(source, destination, "PNG", preview.stamp, (), cancelled)
    assert list(tmp_path.iterdir()) == [source]

    def fail(_image, temporary, **_kwargs):
        temporary.write_bytes(b"partial")
        raise OSError("encoder failed")

    monkeypatch.setattr(Image.Image, "save", fail)
    with pytest.raises(OSError, match="encoder failed"):
        save_edited_copy(source, destination, "PNG", preview.stamp, (), Event())
    assert list(tmp_path.iterdir()) == [source]


def test_edit_heic_and_reject_a_changed_source(tmp_path):
    source = make_image(tmp_path / "phone.heic", (64, 32))
    preview = load_edit_preview(source, (64, 32))
    destination = tmp_path / "copy.png"
    assert save_edited_copy(
        source, destination, "PNG", preview.stamp, (Image.Transpose.ROTATE_90,), Event()
    )
    with Image.open(destination) as image:
        assert image.size == (32, 64)
    make_image(source, (120, 40))
    with pytest.raises(OSError, match="source photo changed"):
        save_edited_copy(source, tmp_path / "other.png", "PNG", preview.stamp, (), Event())
    assert not (tmp_path / "other.png").exists()


@pytest.mark.parametrize("kind", ["Solid block", "Pixelate", "Text", "Arrow"])
def test_adjustment_and_markup_preserve_the_frame(kind):
    source = Image.new("RGBA", (80, 60), (100, 150, 200, 255))
    ImageDraw.Draw(source).line((5, 0, 72, 59), fill="white", width=3)
    adjusted, size = render_edits(source, source.size, (Adjustments(angle=13, grayscale=True),))
    assert size == source.size and adjusted.size == size
    assert all(
        pixel[0] == pixel[1] == pixel[2] and pixel[3] == 255
        for pixel in adjusted.get_flattened_data()
    )
    edited, _ = render_edits(
        adjusted, size, (Markup(kind, (15, 10, 70, 50), (200, 5, 40), "Note"),)
    )
    assert edited.tobytes() != adjusted.tobytes()
    assert edited.crop((0, 0, 15, 60)).tobytes() == adjusted.crop((0, 0, 15, 60)).tobytes()


def test_crop_maps_drag_from_zoomed_canvas_to_image():
    crop = image_editor.CropSelection((400, 200))
    crop.set_ratio(1)
    assert crop.bounds() == (110, 10, 290, 190)
    image = QRectF(-120, -60, 800, 400)
    assert crop.press(QPointF(100, -40), image)
    assert crop.release(QPointF(160, 20), image)
    assert crop.bounds() == (140, 40, 290, 190)
    assert crop.press(QPointF(300, 100), image)
    assert crop.release(QPointF(900, 1000), image)
    assert crop.bounds() == (250, 50, 400, 200)
    assert crop.press(QPointF(380, 40), image)
    assert crop.release(QPointF(680, 340), image)
    assert crop.bounds() is None


def test_viewer_edit_workflow(qtbot, tmp_path, monkeypatch):
    source_root = tmp_path / "source"
    source_root.mkdir()
    source = source_root / "phone.png"
    make_source(source)
    frames = [Image.new("RGB", (20, 20), colour) for colour in ("red", "blue")]
    frames[0].save(source_root / "motion.gif", save_all=True, append_images=frames[1:])
    conn = db.open_database(tmp_path / "test.db")
    folder = db.create_source(conn, str(source_root), "Phone")
    db.insert_file(conn, folder.id, record("phone.png", format="PNG"), NOW)
    db.insert_file(conn, folder.id, record("motion.gif", "h2", format="GIF"), NOW)
    photos = db.grid_photos(conn)
    row = next(i for i, photo in enumerate(photos) if photo.relative_path == source.name)
    viewer = PhotoViewer()
    qtbot.addWidget(viewer)
    viewer.show()
    viewer.show_photo(photos, {folder.id: folder}, row)
    qtbot.waitUntil(viewer.edit_button.isVisible)
    qtbot.keyClick(viewer, Qt.Key.Key_E)
    editor = viewer._editor
    assert editor is not None
    qtbot.waitUntil(editor.ratio_buttons["Free"].isEnabled)
    assert editor.size == (80, 120)
    assert editor.tools.geometry().left() >= viewer.stage.geometry().right()
    assert viewer.bar.geometry().top() >= viewer.canvas.geometry().bottom()
    assert not viewer.edit_button.icon().isNull()
    assert all(
        not button.icon().isNull() and button.toolTip() == button.accessibleName()
        for button in editor.transforms
    )
    assert all(not editor.tabs.tabIcon(index).isNull() for index in range(editor.tabs.count()))
    editor.transforms[1].click()
    assert editor.size == (120, 80)
    editor.ratio_buttons["Free"].click()
    for label, ratio in (
        ("Original", 80 / 120),
        ("1:1", 1),
        ("4:3", 4 / 3),
        ("3:4", 3 / 4),
        ("2:3", 2 / 3),
        ("3:2", 3 / 2),
        ("4:5", 4 / 5),
        ("16:9", 16 / 9),
        ("9:16", 9 / 16),
    ):
        editor.ratio_buttons[label].click()
        assert editor.crop.rect.width() / editor.crop.rect.height() == pytest.approx(ratio)
        editor.ratio_buttons["Free"].click()
        editor.end_crop()
        editor.ratio_buttons["Free"].click()
    editor.ratio_buttons["1:1"].click()
    editor.apply_button.click()
    assert editor.size == (72, 72) and editor.history.count() == 2

    editor.before_button.click()
    assert viewer.canvas._image.width() == 80 and editor.history.index() == 2
    editor.before_button.click()
    assert viewer.canvas._image.width() == 72
    qtbot.keyClick(viewer, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert editor.size == (120, 80)
    editor.redo_button.click()
    assert editor.size == (72, 72)
    editor.reset_button.click()
    assert not editor.edits and editor.size == (80, 120)
    editor.undo_button.click()
    editor.transforms[3].click()
    assert not editor.redo_button.isEnabled()

    monkeypatch.setattr(image_editor, "confirm_destructive", lambda *_args: False)
    viewer._go(1 - row)
    assert viewer.row == row and viewer._editor is editor
    assert not viewer.close()

    destination = tmp_path / "exports" / "phone-edited.png"
    destination.parent.mkdir()
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *_args, **_kwargs: (str(destination), "PNG")
    )
    assert [action.text() for action in editor.save_menu.actions()] == [
        "Save",
        "Save as copy",
        "Copy image",
    ]
    editor.save_copy_action.trigger()
    qtbot.waitUntil(lambda: editor.status.text().startswith("Copy saved · phone-edited.png"))
    assert "add its folder as a source" in editor.status.text()
    assert editor.reveal_button.isVisible() and editor.reveal_button.text() == "Show in folder"
    revealed = []
    monkeypatch.setattr(
        image_editor, "show_in_explorer", lambda path: revealed.append(path) or True
    )
    editor.reveal_button.click()
    assert revealed == [destination]
    with Image.open(destination) as image:
        assert image.size == (72, 72)
    original = source.read_bytes()
    first_version = destination.read_bytes()
    editor.save_action.trigger()
    assert editor.status.text().startswith("Copy already saved · phone-edited.png")
    editor.transforms[0].click()
    editor.copy_image_action.trigger()
    qtbot.waitUntil(lambda: editor.status.text() == "Image copied to clipboard.")
    assert editor.reveal_button.isHidden()
    clipboard = QApplication.clipboard().image()
    assert (clipboard.width(), clipboard.height()) == (72, 72) and clipboard.hasAlphaChannel()
    assert not editor.history.isClean()
    editor.save_action.trigger()
    qtbot.waitUntil(lambda: "Copy saved · phone-edited (2).png" in editor.status.text())
    assert (destination.parent / "phone-edited (2).png").is_file()
    assert destination.read_bytes() == first_version and source.read_bytes() == original
    # Wait for the GIF decode queued on the editor's worker, not a previous preview.
    with qtbot.waitSignal(viewer._signals.loaded, timeout=15000) as loaded:
        viewer._go(1 - row)
        assert viewer.row == 1 - row
    token, image, error, full, animated = loaded.args
    assert token == viewer._token
    assert not error and not image.isNull(), error
    assert animated and not full
    assert viewer.canvas._image.size() == image.size()
    assert viewer._editor is None and viewer.edit_button.isHidden()
    viewer._go(row)
    qtbot.waitUntil(viewer.edit_button.isVisible)
    viewer.edit_button.click()
    qtbot.waitUntil(
        lambda: viewer._editor is not None and viewer._editor.ratio_buttons["Free"].isEnabled()
    )
    assert viewer._editor.edits == ()
    viewer.close()
    conn.close()


def test_adjust_markup_resize_and_confirm_unfinished_edits(qtbot, tmp_path):
    make_source(tmp_path / "phone.png")
    conn = db.open_database(tmp_path / "test.db")
    folder = db.create_source(conn, str(tmp_path), "Phone")
    db.insert_file(conn, folder.id, record("phone.png", format="PNG"), NOW)
    viewer = PhotoViewer()
    qtbot.addWidget(viewer)
    viewer.show()
    viewer.show_photo(db.grid_photos(conn), {folder.id: folder}, 0)
    qtbot.waitUntil(viewer.edit_button.isVisible)
    viewer.edit_button.click()
    editor = viewer._editor
    assert editor is not None
    qtbot.waitUntil(editor.ratio_buttons["Free"].isEnabled)
    editor.ratio_buttons["Free"].click()
    dialogs = []

    def answer(label):
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, QMessageBox)
        dialogs.append(dialog.text())
        next(
            button for button in dialog.findChildren(QPushButton) if button.text() == label
        ).click()

    QTimer.singleShot(0, lambda: answer("Cancel"))
    qtbot.keyClick(viewer, Qt.Key.Key_Escape)
    assert viewer._editor is editor and editor.crop is not None
    assert dialogs == ["Close editor and discard changes?"]
    editor.cancel_crop_button.click()

    editor.tabs.setCurrentIndex(1)
    editor._sliders["Straighten"].setValue(75)
    editor.grayscale.setChecked(True)
    qtbot.waitUntil(lambda: viewer.canvas.alignment_grid)
    assert not editor.save_button.isEnabled()
    viewer.resize(630, 520)
    qtbot.waitUntil(lambda: editor.tools.geometry().top() >= viewer.stage.geometry().bottom())
    assert editor.apply_adjustment.isVisible() and editor.cancel_adjustment.isVisible()
    editor.tools_button.click()
    assert editor.tools.isHidden() and editor.apply_adjustment.isVisible()
    editor.tools_button.click()
    assert editor._sliders["Straighten"].value() == 75
    editor.apply_adjustment.click()
    assert not viewer.canvas.alignment_grid and editor.history.count() == 1
    editor.tabs.setCurrentIndex(2)
    editor.markup_kind.setCurrentText("Solid block")
    editor.markup_select.click()
    assert editor.tabs.currentIndex() == 2 and editor.markup_apply.isEnabled()
    editor.markup_apply.click()
    assert editor.history.count() == 2 and editor.crop is None
    editor.undo_button.click()
    assert editor.history.index() == 1
    editor.redo_button.click()

    editor.tabs.setCurrentIndex(3)
    editor.resize_copy.setChecked(True)
    editor.resize_width.setValue(40)
    assert editor.resize_height.value() == 60
    assert "80 × 120 px" in editor.current_dimensions.text()
    assert "40 × 60 px" in editor.output_dimensions.text()
    editor.format.setCurrentText("JPEG")
    editor.jpeg_quality.setValue(70)
    copy = tmp_path / "output.jpg"
    editor.export(copy, "JPEG")
    qtbot.waitUntil(lambda: "Copy saved · output.jpg" in editor.status.text())
    with Image.open(copy) as image:
        assert image.size == (40, 60)
    editor.tabs.setCurrentIndex(1)
    editor._sliders["Brightness"].setValue(125)
    QTimer.singleShot(0, lambda: answer("Close editor"))
    assert viewer.close()
    assert len(dialogs) == 2
    conn.close()
