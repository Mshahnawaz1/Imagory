"""Render still-photo edits and export a new file without changing the source."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event

from PIL import ExifTags, Image, ImageOps

from imagory.thumbs import fit_within, register_heif

FORMATS = {"JPEG": (".jpg", ".jpeg"), "PNG": (".png",), "WebP": (".webp",)}

type Size = tuple[int, int]
type Bounds = tuple[int, int, int, int]
type Edit = Image.Transpose | Bounds
type Edits = tuple[Edit, ...]
type Stamp = tuple[int, int, int, int, int]


@dataclass(frozen=True)
class EditPreview:
    image: Image.Image
    size: Size
    stamp: Stamp


def image_stamp(info: os.stat_result) -> Stamp:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def load_edit_preview(path: Path, limit: Size) -> EditPreview:
    register_heif()
    with path.open("rb") as stream, Image.open(stream) as image:
        if getattr(image, "is_animated", False):
            raise ValueError("Only still photos can be edited.")
        stamp = image_stamp(os.fstat(stream.fileno()))
        size = image.size
        orientation = image.getexif().get(ExifTags.Base.Orientation)
        if orientation in (5, 6, 7, 8):
            size = size[::-1]
        if image.format == "JPEG":
            decode_limit = limit[::-1] if orientation in (5, 6, 7, 8) else limit
            image.draft("RGB", fit_within(image.size, *decode_limit))
        ImageOps.exif_transpose(image, in_place=True)
        image.thumbnail(limit, Image.Resampling.LANCZOS, reducing_gap=3.0)
        preview = image.convert("RGBA")
        if image_stamp(path.stat()) != stamp:
            raise OSError("The source photo changed while it was opening.")
        return EditPreview(preview, size, stamp)


def render_edits(image: Image.Image, size: Size, edits: Edits) -> tuple[Image.Image, Size]:
    """Replay full-size pixel edits on either the original or its reduced preview."""
    for edit in edits:
        if isinstance(edit, Image.Transpose):
            image = image.transpose(edit)
            if edit in (Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_270):
                size = size[::-1]
        else:
            left, top, right, bottom = edit
            if size == image.size:
                image = image.crop(edit)
            else:
                x_scale, y_scale = image.width / size[0], image.height / size[1]
                image = image.resize(
                    (
                        max(1, round((right - left) * x_scale)),
                        max(1, round((bottom - top) * y_scale)),
                    ),
                    Image.Resampling.BILINEAR,
                    box=(
                        left * x_scale,
                        top * y_scale,
                        min(image.width, right * x_scale),
                        min(image.height, bottom * y_scale),
                    ),
                )
            size = right - left, bottom - top
    return image, size


def on_white(image: Image.Image) -> Image.Image:
    rgba = image if image.mode == "RGBA" else image.convert("RGBA")
    background = Image.new("RGB", rgba.size, "white")
    background.paste(rgba, mask=rgba.getchannel("A"))
    return background


def _capture_exif(image: Image.Image) -> Image.Exif:
    old = image.getexif()
    exif = Image.Exif()
    base = ExifTags.Base
    for tag in (base.Make, base.Model, base.DateTime, base.Artist, base.Copyright):
        if tag in old:
            exif[tag] = old[tag]
    capture = old.get_ifd(ExifTags.IFD.Exif)
    tags = (
        base.DateTimeOriginal,
        base.DateTimeDigitized,
        base.OffsetTime,
        base.OffsetTimeOriginal,
        base.OffsetTimeDigitized,
        base.SubsecTime,
        base.SubsecTimeOriginal,
        base.SubsecTimeDigitized,
        base.ExposureTime,
        base.FNumber,
        base.ISOSpeedRatings,
        base.FocalLength,
        base.LensMake,
        base.LensModel,
    )
    if selected := {tag: capture[tag] for tag in tags if tag in capture}:
        exif[ExifTags.IFD.Exif] = selected
    if gps := old.get_ifd(ExifTags.IFD.GPSInfo):
        exif[ExifTags.IFD.GPSInfo] = gps
    return exif


def save_edited_copy(
    source: Path, destination: Path, format_: str, stamp: Stamp, edits: Edits, cancelled: Event
) -> bool:
    """Write a complete copy and publish it without replacing any existing path."""
    if cancelled.is_set():
        return False
    if destination.suffix.lower() not in FORMATS[format_]:
        raise ValueError(f"Use a {', '.join(FORMATS[format_])} extension for {format_}.")
    if os.path.lexists(destination):
        raise FileExistsError("A file already exists at that destination. Choose a new name.")
    register_heif()
    with source.open("rb") as stream, Image.open(stream) as image:
        if image_stamp(os.fstat(stream.fileno())) != stamp:
            raise OSError("The source photo changed. Reopen it before exporting.")
        ImageOps.exif_transpose(image, in_place=True)
        exif = _capture_exif(image)
        profile = image.info.get("icc_profile")
        options = {"exif": exif.tobytes()} if exif else {}
        if isinstance(profile, bytes) and profile[16:20] == b"RGB ":
            options["icc_profile"] = profile
        # Convert palette or keyed transparency before geometric operations.
        mode = "RGBA" if image.has_transparency_data else "RGB"
        if image.mode != mode:
            converted = image.convert(mode)
            image.close()
            image = converted
        result, _ = render_edits(image, image.size, edits)
        if image is not result:
            image.close()
    if format_ == "JPEG":
        if result.mode == "RGBA":
            result = on_white(result)
        options["quality"] = 92
    elif format_ == "WebP":
        options["lossless"] = True
    if cancelled.is_set():
        return False
    with NamedTemporaryFile(dir=destination.parent, prefix=".imagory-edit-", delete=False) as temp:
        partial = Path(temp.name)
    try:
        result.save(partial, format=format_.upper(), **options)
        if image_stamp(source.stat()) != stamp:
            raise OSError("The source photo changed. Reopen it before exporting.")
        if cancelled.is_set():
            return False
        try:
            if os.name == "nt":
                os.rename(partial, destination)  # Windows rename fails if the target exists.
            else:
                os.link(partial, destination)
        except FileExistsError as exc:
            raise FileExistsError(
                "A file already exists at that destination. Choose a new name."
            ) from exc
    finally:
        partial.unlink(missing_ok=True)
    return True
