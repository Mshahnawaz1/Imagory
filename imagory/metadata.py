"""Reading image metadata: dimensions, format, EXIF date, location, camera and orientation.

Runs inside worker processes, so it must not import Qt or touch the database.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import isfinite

from PIL import Image

EXIF_IFD = 0x8769
GPS_IFD = 0x8825
TAG_MAKE, TAG_MODEL, TAG_ORIENTATION = 0x010F, 0x0110, 0x0112
TAG_EXPOSURE_TIME, TAG_F_NUMBER, TAG_ISO = 0x829A, 0x829D, 0x8827
TAG_FOCAL_LENGTH, TAG_FOCAL_LENGTH_35MM, TAG_LENS_MODEL = 0x920A, 0xA405, 0xA434
TAG_DATETIME_ORIGINAL = 0x9003
TAG_OFFSET_TIME_ORIGINAL = 0x9011
TAG_SUBSEC_TIME_ORIGINAL = 0x9291
TAG_GPS_LATITUDE_REF, TAG_GPS_LATITUDE = 1, 2
TAG_GPS_LONGITUDE_REF, TAG_GPS_LONGITUDE = 3, 4
TAG_GPS_TIMESTAMP, TAG_GPS_DATESTAMP = 7, 29

# Orientations 5-8 rotate by 90 degrees, so width and height swap when displayed.
_SWAPS_AXES = {5, 6, 7, 8}


def parse_exif_datetime(value: object, subsec: object = None) -> str | None:
    """Parse an EXIF ``YYYY:MM:DD HH:MM:SS`` value into ISO 8601 without offset, with the
    milliseconds of a ``SubSecTimeOriginal`` value (``"12"`` is 0.12 s) when usable."""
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
        return format_local(parsed.replace(microsecond=_subsec_microseconds(subsec)))
    return None


def format_local(moment: datetime) -> str:
    """A naive local time as ``taken_at_local`` text: seconds, plus milliseconds only when
    the time has a fraction, so burst shots in one second sort in shooting order."""
    return moment.isoformat(timespec="milliseconds" if moment.microsecond else "seconds")


def _subsec_microseconds(value: object) -> int:
    """SubSecTime digits as microseconds, cut to milliseconds; 0 when missing or garbage."""
    text = _text(value)
    if text is None or not (text.isascii() and text.isdigit()):
        return 0
    return int(text[:3].ljust(3, "0")) * 1000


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
class CameraInfo:
    """Camera, lens and exposure from EXIF. Field names are the ``photos`` column names."""

    camera_make: str | None = None
    camera_model: str | None = None
    lens_model: str | None = None
    f_number: float | None = None
    exposure_time: float | None = None  # seconds
    iso: int | None = None
    focal_length: float | None = None  # mm
    focal_length_35mm: int | None = None  # mm, 35 mm film equivalent


@dataclass(frozen=True)
class ExifInfo:
    taken: str | None  # DateTimeOriginal as ISO 8601 without offset (+ SubSec milliseconds)
    offset: str | None  # raw OffsetTimeOriginal text such as "+02:00"
    orientation: int  # 1-8
    latitude: float | None = None  # decimal degrees from the GPS IFD
    longitude: float | None = None
    gps_utc: datetime | None = None  # GPSDateStamp + GPSTimeStamp, naive UTC
    camera: CameraInfo = CameraInfo()


def read_exif(img: Image.Image) -> ExifInfo:
    """Read DateTimeOriginal (with SubSecTimeOriginal), OffsetTimeOriginal, orientation,
    the GPS location and UTC time, and camera details; never raises."""
    try:
        exif = img.getexif()
    except Exception:
        return ExifInfo(None, None, 1)
    orientation = exif.get(TAG_ORIENTATION, 1)
    if not isinstance(orientation, int) or not 1 <= orientation <= 8:
        orientation = 1
    try:
        ifd = exif.get_ifd(EXIF_IFD)
        taken = parse_exif_datetime(
            ifd.get(TAG_DATETIME_ORIGINAL), ifd.get(TAG_SUBSEC_TIME_ORIGINAL)
        )
        offset = _text(ifd.get(TAG_OFFSET_TIME_ORIGINAL))
    except Exception:
        ifd, taken, offset = {}, None, None
    try:
        gps = exif.get_ifd(GPS_IFD)
    except Exception:
        gps = {}
    lat, lon = _gps_location(gps)
    camera = _camera_info(exif, ifd)
    if taken is None:
        return ExifInfo(None, None, orientation, lat, lon, camera=camera)
    return ExifInfo(taken, offset, orientation, lat, lon, _gps_utc(gps), camera)


def _camera_info(exif: Image.Exif, ifd: dict) -> CameraInfo:
    iso = ifd.get(TAG_ISO)
    if isinstance(iso, tuple):  # some writers store a list of values
        iso = iso[0] if iso else None
    return CameraInfo(
        _text(exif.get(TAG_MAKE)),
        _text(exif.get(TAG_MODEL)),
        _text(ifd.get(TAG_LENS_MODEL)),
        _positive(ifd.get(TAG_F_NUMBER)),
        _positive(ifd.get(TAG_EXPOSURE_TIME)),
        _whole(iso),
        _positive(ifd.get(TAG_FOCAL_LENGTH)),
        _whole(ifd.get(TAG_FOCAL_LENGTH_35MM)),
    )


def _positive(value: object) -> float | None:
    """A rational as a float, or None when missing, zero, negative, NaN or infinite."""
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return number if isfinite(number) and number > 0 else None


def _whole(value: object) -> int | None:
    number = _positive(value)
    return round(number) if number else None


def _gps_location(gps: dict) -> tuple[float | None, float | None]:
    try:
        lat = _degrees(gps.get(TAG_GPS_LATITUDE), gps.get(TAG_GPS_LATITUDE_REF), "S")
        lon = _degrees(gps.get(TAG_GPS_LONGITUDE), gps.get(TAG_GPS_LONGITUDE_REF), "W")
    except Exception:
        return None, None
    return valid_location(lat, lon)


def _gps_utc(gps: dict) -> datetime | None:
    """GPSDateStamp (``YYYY:MM:DD``) plus GPSTimeStamp (hours, minutes, seconds), or None."""
    try:
        day = datetime.strptime(_text(gps.get(TAG_GPS_DATESTAMP)) or "", "%Y:%m:%d")
        hours, minutes, seconds = (float(part) for part in gps.get(TAG_GPS_TIMESTAMP))
        if not (0 <= hours < 24 and 0 <= minutes < 60 and 0 <= seconds < 61):
            return None  # also rejects NaN from a 0/0 rational
        return day + timedelta(hours=hours, minutes=minutes, seconds=seconds)
    except (TypeError, ValueError):
        return None


def _degrees(value: object, ref: object, negative_ref: str) -> float | None:
    """Degrees, minutes and seconds (three rationals) as signed decimal degrees."""
    if not isinstance(value, tuple) or len(value) != 3:
        return None
    deg, minutes, seconds = (float(part) for part in value)
    result = deg + minutes / 60 + seconds / 3600
    if result != result:  # NaN from a 0/0 rational
        return None
    return -result if _text(ref) == negative_ref else result


_PADDING = " \t\r\n\x00"  # EXIF strings are often NUL- or space-padded


def _text(value: object) -> str | None:
    if isinstance(value, bytes):
        value = value.decode("ascii", "ignore")
    if not isinstance(value, str):
        return None
    return value.strip(_PADDING) or None


def displayed_size(size: tuple[int, int], orientation: int) -> tuple[int, int]:
    """Width and height as shown after applying EXIF orientation."""
    width, height = size
    return (height, width) if orientation in _SWAPS_AXES else (width, height)
