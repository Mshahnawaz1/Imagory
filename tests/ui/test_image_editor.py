"""Exercise the editor through its viewer and verify the exported copies."""

from pathlib import Path
from threading import Event

import pytest
from PIL import ExifTags, Image, ImageDraw
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtWidgets import QFileDialog

from imagory import db
from imagory.image_editing import load_edit_preview, render_edits, save_edited_copy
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
    source = tmp_path / "phone.png"
    make_source(source)
    frames = [Image.new("RGB", (20, 20), colour) for colour in ("red", "blue")]
    frames[0].save(tmp_path / "motion.gif", save_all=True, append_images=frames[1:])
    conn = db.open_database(tmp_path / "test.db")
    folder = db.create_source(conn, str(tmp_path), "Phone")
    db.insert_file(conn, folder.id, record("phone.png", format="PNG"), NOW)
    db.insert_file(conn, folder.id, record("motion.gif", "h2", format="GIF"), NOW)
    photos = db.grid_photos(conn)
    row = next(i for i, photo in enumerate(photos) if photo.relative_path == source.name)
    viewer = PhotoViewer()
    qtbot.addWidget(viewer)
    viewer.show()
    viewer.show_photo(photos, {folder.id: folder}, row)
    qtbot.waitUntil(viewer.edit_button.isVisible)
    viewer.edit_button.click()
    editor = viewer._editor
    assert editor is not None
    qtbot.waitUntil(editor.crop_button.isEnabled)
    assert editor.size == (80, 120)
    editor.transforms[1].click()
    assert editor.size == (120, 80)
    editor.crop_button.click()
    for label, ratio in (
        ("Original", 80 / 120),
        ("1:1", 1),
        ("4:3", 4 / 3),
        ("3:2", 3 / 2),
        ("4:5", 4 / 5),
        ("16:9", 16 / 9),
    ):
        editor.ratios.setCurrentText(label)
        assert editor.crop.rect.width() / editor.crop.rect.height() == pytest.approx(ratio)
        editor.ratios.setCurrentText("Free")
        editor.end_crop()
        editor.crop_button.click()
    editor.ratios.setCurrentText("1:1")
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

    destination = tmp_path / "phone-edited.png"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *_args, **_kwargs: (str(destination), "PNG")
    )
    editor.save_button.click()
    qtbot.waitUntil(lambda: editor.status.text() == "Copy saved.")
    with Image.open(destination) as image:
        assert image.size == (72, 72)
    viewer._go(1 - row)
    qtbot.waitUntil(lambda: not viewer.canvas._image.isNull())
    assert viewer._editor is None and viewer.edit_button.isHidden()
    viewer._go(row)
    qtbot.waitUntil(viewer.edit_button.isVisible)
    viewer.edit_button.click()
    qtbot.waitUntil(lambda: viewer._editor is not None and viewer._editor.crop_button.isEnabled())
    assert viewer._editor.edits == ()
    viewer.close()
    conn.close()
