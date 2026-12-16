"""Offline proximity lookup for the bundled Indian cities and towns."""

from __future__ import annotations

import json
import logging
from functools import cache
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

from imagory.metadata import valid_location

log = logging.getLogger(__name__)
PLACE_RADIUS_KM = 50.0
EARTH_RADIUS_KM = 6371.0
PLACES_PATH = Path(__file__).resolve().parents[1] / "assets" / "india-places.json"


@cache
def _places() -> tuple[tuple[str, float, float], ...]:
    try:
        data = json.loads(PLACES_PATH.read_text(encoding="utf-8"))
        return tuple(
            (p["name"], radians(p["latitude"]), radians(p["longitude"])) for p in data["places"]
        )
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("Could not load the bundled places", exc_info=True)
        return ()


def nearest_place(
    latitude: float | None, longitude: float | None, radius_km: float = PLACE_RADIUS_KM
) -> tuple[str, float] | None:
    """The nearest listed place and its great-circle distance within the given radius."""
    lat, lon = valid_location(latitude, longitude)
    if lat is None or lon is None:
        return None
    lat, lon = radians(lat), radians(lon)
    nearest = None
    for name, place_lat, place_lon in _places():
        h = sin((place_lat - lat) / 2) ** 2
        h += cos(lat) * cos(place_lat) * sin((place_lon - lon) / 2) ** 2
        distance = 2 * EARTH_RADIUS_KM * asin(sqrt(min(1.0, h)))
        if distance <= radius_km and (nearest is None or distance < nearest[1]):
            nearest = (name, distance)
    return nearest
