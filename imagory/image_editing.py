"""Render still-photo edits and export a new file without changing the source."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event

from PIL import ExifTags, Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

from imagory.paths import resource_path
from imagory.thumbs import fit_within, register_heif

FORMATS = {"JPEG": (".jpg", ".jpeg"), "PNG": (".png",), "WebP": (".webp",)}

type Size = tuple[int, int]
type Bounds = tuple[int, int, int, int]
type Stamp = tuple[int, int, int, int, int]

ARROW_DIRECTIONS = {
    "Right": (1, 0),
    "Left": (-1, 0),
    "Up": (0, -1),
    "Down": (0, 1),
    "Up right": (1, -1),
    "Up left": (-1, -1),
    "Down right": (1, 1),
    "Down left": (-1, 1),
}


@dataclass(frozen=True)
class Adjustments:
    angle: float = 0
    brightness: int = 100
    contrast: int = 100
    saturation: int = 100
    grayscale: bool = False


@dataclass(frozen=True)
class Markup:
    kind: str
    bounds: Bounds
    color: tuple[int, int, int]
    text: str = ""
    direction: str = "Right"


type Edit = Image.Transpose | Bounds | Adjustments | Markup
type Edits = tuple[Edit, ...]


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
        elif isinstance(edit, Adjustments):
            image = _adjust(image, size, edit)
        elif isinstance(edit, Markup):
            image = _mark_up(image, size, edit)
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


def _adjust(image: Image.Image, size: Size, adjustment: Adjustments) -> Image.Image:
    if adjustment.angle:
        # Rotate about the centre and scale just enough to fill the original frame.
        width, height = image.size
        radians = math.radians(adjustment.angle)
        cosine, sine = math.cos(radians), math.sin(radians)
        ratio = size[0] / size[1]
        scale = cosine + abs(sine) * max(ratio, 1 / ratio)
        a, e = cosine / scale, cosine / scale
        b = -sine * (width / height) / ratio / scale
        d = sine * (height / width) * ratio / scale
        image = image.transform(
            image.size,
            Image.Transform.AFFINE,
            (
                a,
                b,
                (width - a * width - b * height) / 2,
                d,
                e,
                (height - d * width - e * height) / 2,
            ),
            Image.Resampling.BICUBIC,
        )
    for enhancer, amount in (
        (ImageEnhance.Brightness, adjustment.brightness),
        (ImageEnhance.Contrast, adjustment.contrast),
        (ImageEnhance.Color, 0 if adjustment.grayscale else adjustment.saturation),
    ):
        if amount != 100:
            image = enhancer(image).enhance(amount / 100)
    return image


def _mark_up(image: Image.Image, size: Size, markup: Markup) -> Image.Image:
    left, top, right, bottom = markup.bounds
    x1 = min(image.width - 1, round(left * image.width / size[0]))
    y1 = min(image.height - 1, round(top * image.height / size[1]))
    x2 = max(x1 + 1, round(right * image.width / size[0]))
    y2 = max(y1 + 1, round(bottom * image.height / size[1]))
    box = (x1, y1, x2, y2)
    width, height = x2 - x1, y2 - y1
    # Work on the selected tile so small annotations don't copy full-size intermediates twice.
    tile = image.crop(box)
    draw = ImageDraw.Draw(tile)
    color = markup.color
    if markup.kind == "Solid block":
        draw.rectangle((0, 0, width - 1, height - 1), fill=color)
    elif markup.kind == "Pixelate":
        reduced = tile.resize(
            (max(1, min(12, width // 2)), max(1, min(12, height // 2))), Image.Resampling.BOX
        )
        tile = reduced.resize(tile.size, Image.Resampling.NEAREST)
    elif markup.kind == "Text":
        font_file = resource_path("assets/fonts/source-sans-3/SourceSans3-Semibold.ttf")
        if not font_file.is_file():
            font_file = (
                Path(__file__).resolve().parents[1]
                / "assets/fonts/source-sans-3/SourceSans3-Semibold.ttf"
            )
        sample_font = ImageFont.truetype(str(font_file), 100)
        text_left, text_top, text_right, text_bottom = draw.textbbox(
            (0, 0), markup.text, font=sample_font
        )
        font_size = (
            min(width / max(1, text_right - text_left), height / max(1, text_bottom - text_top))
            * 90
        )
        font = ImageFont.truetype(str(font_file), max(1, int(font_size)))
        text_left, text_top, text_right, text_bottom = draw.textbbox((0, 0), markup.text, font=font)
        draw.text(
            ((width - text_right - text_left) / 2, (height - text_bottom - text_top) / 2),
            markup.text,
            font=font,
            fill=color,
        )
    elif markup.kind == "Arrow":
        dx, dy = ARROW_DIRECTIONS[markup.direction]
        cx, cy = (width - 1) / 2, (height - 1) / 2
        offset_x, offset_y = cx * dx * 0.82, cy * dy * 0.82
        tail = cx - offset_x, cy - offset_y
        tip = cx + offset_x, cy + offset_y
        length = math.hypot(offset_x, offset_y)
        if length:
            ux, uy = offset_x / length, offset_y / length
            head = min(length * 0.62, min(width, height) * 0.32)
            base_x, base_y = tip[0] - ux * head, tip[1] - uy * head
            spread = head * 0.55
            draw.line((tail, (base_x, base_y)), fill=color, width=max(1, round(head / 3)))
            draw.polygon(
                (
                    tip,
                    (base_x - uy * spread, base_y + ux * spread),
                    (base_x + uy * spread, base_y - ux * spread),
                ),
                fill=color,
            )
    result = image.copy()
    result.paste(tile, box)
    return result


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


def _render_source(
    source: Path, stamp: Stamp, edits: Edits, output_size: Size | None, *, keep_metadata: bool
) -> tuple[Image.Image, dict]:
    register_heif()
    with source.open("rb") as stream, Image.open(stream) as image:
        if image_stamp(os.fstat(stream.fileno())) != stamp:
            raise OSError("The source photo changed. Reopen it before exporting.")
        ImageOps.exif_transpose(image, in_place=True)
        options = {}
        if keep_metadata:
            if exif := _capture_exif(image):
                options["exif"] = exif.tobytes()
            profile = image.info.get("icc_profile")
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
    if output_size is not None and output_size != result.size:
        if min(output_size) < 1 or math.prod(output_size) > 100_000_000:
            raise ValueError("Choose output dimensions of up to 100 megapixels.")
        result = result.resize(output_size, Image.Resampling.LANCZOS, reducing_gap=3.0)
    return result, options


def render_clipboard_image(
    source: Path, stamp: Stamp, edits: Edits, output_size: Size | None
) -> Image.Image:
    """Render the edited pixels for the clipboard, preserving transparency."""
    result, _ = _render_source(source, stamp, edits, output_size, keep_metadata=False)
    if image_stamp(source.stat()) != stamp:
        raise OSError("The source photo changed. Reopen it before copying.")
    return result


def save_edited_copy(
    source: Path,
    destination: Path,
    format_: str,
    stamp: Stamp,
    edits: Edits,
    cancelled: Event,
    *,
    output_size: Size | None = None,
    jpeg_quality: int = 92,
) -> bool:
    """Write a complete copy and publish it without replacing any existing path."""
    if cancelled.is_set():
        return False
    if destination.suffix.lower() not in FORMATS[format_]:
        raise ValueError(f"Use a {', '.join(FORMATS[format_])} extension for {format_}.")
    if os.path.lexists(destination):
        raise FileExistsError("A file already exists at that destination. Choose a new name.")
    result, options = _render_source(source, stamp, edits, output_size, keep_metadata=True)
    if format_ == "JPEG":
        if result.mode == "RGBA":
            result = on_white(result)
        options["quality"] = jpeg_quality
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
