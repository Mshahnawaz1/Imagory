"""Reading image metadata: dimensions, format, EXIF date, location and orientation.

Runs inside worker processes, so it must not import Qt or touch the database.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from PIL import Image

EXIF_IFD = 0x8769
GPS_IFD = 0x8825
TAG_ORIENTATION = 0x0112
TAG_DATETIME_ORIGINAL = 0x9003
TAG_OFFSET_TIME_ORIGINAL = 0x9011
TAG_GPS_LATITUDE_REF, TAG_GPS_LATITUDE = 1, 2
TAG_GPS_LONGITUDE_REF, TAG_GPS_LONGITUDE = 3, 4

# Orientations 5-8 rotate by 90 degrees, so width and height swap when displayed.
_SWAPS_AXES = {5, 6, 7, 8}


def parse_exif_datetime(value: object) -> str | None:
    """Parse an EXIF ``YYYY:MM:DD HH:MM:SS`` value into ISO 8601 without offset."""
    if isinstance(value, bytes):
        value = value.decode("ascii", "ignore")
    if not isinstance(value, str):
        return None
    text = value.strip().rstrip("\x00").strip()
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M"):
        try:
            parsed = datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
        return parsed.isoformat(timespec="seconds")
    return None


def mtime_to_local(mtime_ns: int) -> str:
    """Convert a file modified time (ns since epoch) to local wall-clock ISO 8601."""
    return datetime.fromtimestamp(mtime_ns / 1_000_000_000).isoformat(timespec="seconds")


def valid_location(lat: float | None, lon: float | None) -> tuple[float | None, float | None]:
    """The coordinates, or ``(None, None)`` when missing, 0/0 (a common "no fix" value)
    or out of range."""
    if lat is None or lon is None or (lat == 0 and lon == 0):
        return None, None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None, None
    return lat, lon


@dataclass(frozen=True)
class ExifInfo:
    taken: str | None  # DateTimeOriginal as ISO 8601 without offset
    offset: str | None  # raw OffsetTimeOriginal text such as "+02:00"
    orientation: int  # 1-8
    latitude: float | None = None  # decimal degrees from the GPS IFD
    longitude: float | None = None


def read_exif(img: Image.Image) -> ExifInfo:
    """Read DateTimeOriginal, OffsetTimeOriginal, orientation and GPS location;
    never raises."""
    try:
        exif = img.getexif()
    except Exception:
        return ExifInfo(None, None, 1)
    orientation = exif.get(TAG_ORIENTATION, 1)
    if not isinstance(orientation, int) or not 1 <= orientation <= 8:
        orientation = 1
    try:
        ifd = exif.get_ifd(EXIF_IFD)
        taken = parse_exif_datetime(ifd.get(TAG_DATETIME_ORIGINAL))
        offset = _text(ifd.get(TAG_OFFSET_TIME_ORIGINAL))
    except Exception:
        taken, offset = None, None
    lat, lon = _gps_location(exif)
    return ExifInfo(taken, offset if taken else None, orientation, lat, lon)


def _gps_location(exif: Image.Exif) -> tuple[float | None, float | None]:
    try:
        gps = exif.get_ifd(GPS_IFD)
        lat = _degrees(gps.get(TAG_GPS_LATITUDE), gps.get(TAG_GPS_LATITUDE_REF), "S")
        lon = _degrees(gps.get(TAG_GPS_LONGITUDE), gps.get(TAG_GPS_LONGITUDE_REF), "W")
    except Exception:
        return None, None
    return valid_location(lat, lon)


def _degrees(value: object, ref: object, negative_ref: str) -> float | None:
    """Degrees, minutes and seconds (three rationals) as signed decimal degrees."""
    if not isinstance(value, tuple) or len(value) != 3:
        return None
    deg, minutes, seconds = (float(part) for part in value)
    result = deg + minutes / 60 + seconds / 3600
    if result != result:  # NaN from a 0/0 rational
        return None
    return -result if _text(ref) == negative_ref else result


def _text(value: object) -> str | None:
    if isinstance(value, bytes):
        value = value.decode("ascii", "ignore")
    if not isinstance(value, str):
        return None
    return value.strip().rstrip("\x00").strip() or None


def displayed_size(size: tuple[int, int], orientation: int) -> tuple[int, int]:
    """Width and height as shown after applying EXIF orientation."""
    width, height = size
    return (height, width) if orientation in _SWAPS_AXES else (width, height)
