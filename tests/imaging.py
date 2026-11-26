"""Generate test images in code; real photos are never committed."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from imagory.metadata import CameraInfo


def make_image(
    path: Path,
    size: tuple[int, int] = (64, 48),
    color: tuple[int, int, int] = (200, 30, 30),
    *,
    taken: str | None = None,
    orientation: int | None = None,
    fmt: str | None = None,
    gps: tuple[float, float] | None = None,
    subsec: str | None = None,
    gps_utc: str | None = None,
    camera: CameraInfo | None = None,
) -> Path:
    """Write an image; ``taken`` is an EXIF ``YYYY:MM:DD HH:MM:SS`` DateTimeOriginal,
    ``subsec`` its SubSecTimeOriginal digits, ``gps`` a (latitude, longitude) in decimal
    degrees and ``gps_utc`` a ``YYYY:MM:DD HH:MM:SS`` GPSDateStamp plus GPSTimeStamp;
    ``camera`` is written as the matching Make, Model, LensModel and exposure tags."""
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, color)
    fmt = fmt or {".png": "PNG", ".gif": "GIF", ".heic": "HEIF"}.get(path.suffix.lower(), "JPEG")
    kwargs = {}
    if taken or orientation or gps or gps_utc or camera:
        exif = Image.Exif()
        if orientation:
            exif[0x0112] = orientation
        if taken:
            exif.get_ifd(0x8769)[0x9003] = taken
        if subsec:
            exif.get_ifd(0x8769)[0x9291] = subsec
        if gps:
            ifd = exif.get_ifd(0x8825)
            ifd[1], ifd[2] = ("N" if gps[0] >= 0 else "S"), _dms(gps[0])
            ifd[3], ifd[4] = ("E" if gps[1] >= 0 else "W"), _dms(gps[1])
        if gps_utc:
            day, time = gps_utc.split()
            ifd = exif.get_ifd(0x8825)
            ifd[29], ifd[7] = day, tuple(float(part) for part in time.split(":"))
        if camera:
            _write_camera(exif, camera)
        kwargs["exif"] = exif.tobytes()
    if fmt == "HEIF":
        # pillow-heif (dev-only) can encode; the app itself decodes with pi-heif.
        from pillow_heif import register_heif_opener

        register_heif_opener()
    img.save(path, fmt, **kwargs)
    return path


def _dms(degrees: float) -> tuple[float, float, float]:
    """Decimal degrees as EXIF degrees, minutes and seconds (sign dropped)."""
    degrees = abs(degrees)
    whole, minutes = int(degrees), (degrees - int(degrees)) * 60
    return (whole, int(minutes), round((minutes - int(minutes)) * 60, 4))


def _write_camera(exif: Image.Exif, camera: CameraInfo) -> None:
    ifd0 = {0x010F: camera.camera_make, 0x0110: camera.camera_model}
    exif_ifd = {
        0xA434: camera.lens_model,
        0x829D: camera.f_number,
        0x829A: camera.exposure_time,
        0x8827: camera.iso,
        0x920A: camera.focal_length,
        0xA405: camera.focal_length_35mm,
    }
    exif.update({tag: value for tag, value in ifd0.items() if value is not None})
    exif.get_ifd(0x8769).update({tag: v for tag, v in exif_ifd.items() if v is not None})
