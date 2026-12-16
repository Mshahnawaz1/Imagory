import json

from imagory.places import PLACES_PATH, nearest_place


def test_bundled_places_and_distance_limit():
    rows = json.loads(PLACES_PATH.read_text(encoding="utf-8"))["places"]
    assert len({place["name"] for place in rows}) == len(rows) == 200
    agra = next(place for place in rows if place["name"] == "Agra")
    latitude, longitude = agra["latitude"], agra["longitude"]
    assert nearest_place(latitude, longitude) == ("Agra", 0.0)
    match = nearest_place(latitude - 0.1, longitude)
    assert match is not None and match[0] == "Agra" and 10 < match[1] < 12
    assert nearest_place(latitude - 0.1, longitude, radius_km=5) is None
    assert nearest_place(0.0, 0.0) is None
    assert nearest_place(48.86, 2.35) is None
