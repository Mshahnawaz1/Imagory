"""Offline proximity lookup for the bundled places."""

from __future__ import annotations

import json
import logging
from bisect import bisect_left, bisect_right
from functools import cache, lru_cache
from math import asin, cos, radians, sin, sqrt
from operator import itemgetter
from pathlib import Path

from imagory.metadata import valid_location

log = logging.getLogger(__name__)
PLACE_RADIUS_KM = 50.0
EARTH_RADIUS_KM = 6371.0
PLACES_PATH = Path(__file__).resolve().parents[1] / "assets" / "india-places.json"
WORLD_PLACES_PATH = PLACES_PATH.with_name("world-places.json")


@cache
def _places() -> tuple[tuple[str, float, float], ...]:
    positions = []
    for path in (PLACES_PATH, WORLD_PLACES_PATH):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            catalog = [
                (p["name"], radians(p["latitude"]), radians(p["longitude"])) for p in data["places"]
            ]
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("Could not load the bundled places from %s", path, exc_info=True)
            continue
        positions.extend(catalog)
    return tuple(sorted(positions, key=itemgetter(1)))


def nearest_place(
    latitude: float | None, longitude: float | None, radius_km: float = PLACE_RADIUS_KM
) -> tuple[str, float] | None:
    """The nearest listed place and its great-circle distance within the given radius."""
    lat, lon = valid_location(latitude, longitude)
    if lat is None or lon is None:
        return None
    lat, lon = radians(lat), radians(lon)
    # Great-circle distance cannot be shorter than the north–south separation.
    latitude_span = radius_km / EARTH_RADIUS_KM
    places = _places()
    start = bisect_left(places, lat - latitude_span, key=itemgetter(1))
    stop = bisect_right(places, lat + latitude_span, key=itemgetter(1))
    nearest = None
    for name, place_lat, place_lon in places[start:stop]:
        h = sin((place_lat - lat) / 2) ** 2
        h += cos(lat) * cos(place_lat) * sin((place_lon - lon) / 2) ** 2
        distance = 2 * EARTH_RADIUS_KM * asin(sqrt(min(1.0, h)))
        if distance <= radius_km and (nearest is None or distance < nearest[1]):
            nearest = (name, distance)
    return nearest


@lru_cache(maxsize=8192)
def place_name(latitude: float | None, longitude: float | None) -> str | None:
    """The name shown for these coordinates, shared across search words and duplicate copies."""
    match = nearest_place(latitude, longitude)
    return match[0] if match else None
