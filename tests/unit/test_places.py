import json

from imagory.places import PLACES_PATH, WORLD_PLACES_PATH, nearest_place


def test_bundled_places_and_distance_limit():
    india = json.loads(PLACES_PATH.read_text(encoding="utf-8"))["places"]
    world = json.loads(WORLD_PLACES_PATH.read_text(encoding="utf-8"))["places"]
    assert len(india) == len(world) == 1000
    rows = india + world
    assert len({place["name"].casefold() for place in rows}) == 2000
    for place in rows:
        assert nearest_place(place["latitude"], place["longitude"]) == (place["name"], 0.0)
    agra = next(place for place in india if place["name"] == "Agra")
    latitude, longitude = agra["latitude"], agra["longitude"]
    assert nearest_place(latitude, longitude) == ("Agra", 0.0)
    match = nearest_place(latitude - 0.1, longitude)
    assert match is not None and match[0] == "Agra" and 10 < match[1] < 12
    assert nearest_place(latitude - 0.1, longitude, radius_km=5) is None
    assert nearest_place(0.0, 0.0) is None
    assert nearest_place(0.0, -140.0) is None


def test_matches_added_tourist_destinations():
    for latitude, longitude, name in (
        (15.335, 76.46, "Hampi"),
        (20.551, 75.695, "Ajanta Caves"),
        (26.583, 93.417, "Kaziranga National Park"),
        (27.175, 78.042, "Taj Mahal"),
        (32.257, 77.175, "Manali"),
        (25.912, 93.722, "Dimapur"),
        (35.690, 139.692, "Tokyo"),
        (48.8584, 2.2945, "Eiffel Tower"),
        (-13.163, -72.545, "Machu Picchu"),
        (-25.345, 131.036, "Uluru"),
        (51.176, -115.570, "Banff"),
        (-20.460, -66.825, "Uyuni"),
    ):
        match = nearest_place(latitude, longitude)
        assert match is not None and match[0] == name and match[1] < 1
