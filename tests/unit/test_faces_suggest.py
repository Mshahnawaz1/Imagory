from imagory.faces.suggest import GroupPhoto, Suggestion, suggest_person


def photos(*specs: tuple[int, int, set[int]]) -> list[GroupPhoto]:
    """(count, faces, people) repeated `count` times."""
    return [
        GroupPhoto(faces, frozenset(people)) for count, faces, people in specs for _ in range(count)
    ]


def test_clear_winner():
    got = suggest_person(photos((4, 2, {1}), (1, 2, set())), excluded=())
    assert got == Suggestion(1, 0.8, 4)


def test_share_exactly_60_percent_passes_and_just_under_fails():
    assert suggest_person(photos((3, 2, {1}), (2, 2, set())), ()) == Suggestion(1, 0.6, 3)
    assert suggest_person(photos((3, 2, {1}), (3, 2, set())), ()) is None


def test_photo_count_boundary():
    assert suggest_person(photos((3, 2, {1})), ()) == Suggestion(1, 1.0, 3)
    assert suggest_person(photos((2, 2, {1})), ()) is None


def test_lead_of_exactly_20_points_passes():
    # 4 of 5 for person 1, 3 of 5 for person 2: share 0.8, lead 0.2
    group = photos((3, 2, {1, 2}), (1, 2, {1}), (1, 2, set()))
    assert suggest_person(group, ()) == Suggestion(1, 0.8, 4)


def test_lead_just_under_20_points_fails():
    # 5 of 6 for person 1, 4 of 6 for person 2: lead 0.167
    group = photos((4, 2, {1, 2}), (1, 2, {1}), (1, 2, set()))
    assert suggest_person(group, ()) is None


def test_single_face_photos_count_double():
    # Unweighted, person 1 is on 3 of 7 photos (43%); the single-face photos make it 6 of 10.
    group = photos((3, 1, {1}), (4, 2, set()))
    assert suggest_person(group, ()) == Suggestion(1, 6 / 10, 3)
    assert suggest_person(photos((3, 2, {1}), (4, 2, set())), ()) is None


def test_single_face_weight_decides_the_lead():
    # Unweighted 4 vs 3 would be no lead; weighted 8 of 11 vs 3 of 11 is a clear one.
    group = photos((4, 1, {1}), (3, 2, {2}))
    assert suggest_person(group, ()) == Suggestion(1, 8 / 11, 4)


def test_excluded_best_person_gives_none():
    assert suggest_person(photos((4, 2, {1})), excluded={1}) is None


def test_excluded_person_is_still_a_rival():
    group = photos((5, 2, {1}), (4, 2, {2}))
    assert suggest_person(group, excluded={2}) is None
    clear = photos((5, 2, {1}), (1, 2, {2}))
    assert suggest_person(clear, excluded={2}) == Suggestion(1, 5 / 6, 5)


def test_no_photos_and_photos_without_people():
    assert suggest_person([], ()) is None
    assert suggest_person(photos((5, 1, set())), ()) is None


def test_tie_at_the_top_gives_none():
    assert suggest_person(photos((4, 2, {1, 2})), ()) is None
