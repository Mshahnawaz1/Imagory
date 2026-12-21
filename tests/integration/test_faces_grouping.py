"""Group steps (docs/face-recognition.md, "Clustering") with the fake helper on a scanned
library: a first step groups, a later one joins new faces, a forced re-group, a helper that
crashes applies nothing, the apply callback, and Review suggestions' ranking."""

from __future__ import annotations

import pytest

from imagory import db, paths
from imagory.faces import client, grouping, pipeline
from imagory.scanner import Scanner
from tests.db_helpers import face_links
from tests.fake_faces_helper import FAKE_MODEL, command
from tests.fs_snapshot import assert_unchanged, snapshot
from tests.imaging import make_image

MODEL = FAKE_MODEL.id
THRESHOLDS = {"group": 0.42, "join": 0.45, "suggest": 0.33}
# Identity -> photos of it: 1 and 2 make groups, 3 has one face and no group.
FIRST = {1: "abc", 2: "ab", 3: "a"}


def add_photos(src, identities: dict[int, str]) -> None:
    for k, letters in identities.items():
        for letter in letters:
            make_image(
                src / f"person-{k}-{letter}.jpg", color=(k * 40, (ord(letter) - 96) * 40, 10)
            )


@pytest.fixture
def lib(library, tmp_path):
    src = tmp_path / "photos"
    add_photos(src, FIRST)
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    source = db.create_source(conn, str(src), "photos")
    state = {"src": src, "source": source, "before": snapshot(src)}

    def scan():
        Scanner(conn, source, paths.thumbs_dir(root), root, workers=2).run()

    state["scan"] = scan
    scan()
    yield root, conn, state
    assert_unchanged(src, state["before"])
    conn.close()


@pytest.fixture
def start(tmp_path):
    """Start a fake helper in a mode; every one started is closed at the end."""
    started: list[client.Helper] = []

    def start_helper(mode: str = "ok") -> client.Helper:
        started.append(client.Helper(command(mode), tmp_path / "helper.log"))
        return started[-1]

    yield start_helper
    for helper in started:
        helper.close()


def detect_and_group(root, conn, helper, force=False, on_apply=lambda applying: None):
    """A face run as the face thread does it: detection, then a group step on the same helper."""
    pipeline.run_detection(
        conn, helper, MODEL, paths.face_crops_dir(root), 1024, lambda: False, lambda c: None
    )
    return grouping.run_grouping(conn, helper, MODEL, THRESHOLDS, force, on_apply)


def faces_of(conn, identity: int) -> list[tuple[int | None, str | None, int | None]]:
    """(person_id, assignment, group_id) of each face on the identity's photos, by file name."""
    rows = conn.execute(
        "SELECT fa.person_id, fa.assignment, fa.group_id FROM faces fa "
        "JOIN photos p ON p.id = fa.photo_id JOIN files f ON f.id = p.primary_file_id "
        "WHERE f.relative_path LIKE ? ORDER BY f.relative_path",
        (f"person-{identity}-%",),
    )
    return [tuple(r) for r in rows]


def group_runs(conn) -> list[tuple[str, int]]:
    rows = conn.execute("SELECT status, faces FROM face_runs WHERE kind = 'group' ORDER BY id")
    return [tuple(r) for r in rows]


def group_of(conn, identity: int) -> int:
    (group,) = {g for _p, _a, g in faces_of(conn, identity)}
    return group


def test_a_first_step_groups_the_faces(lib, start):
    root, conn, _ = lib

    result = detect_and_group(root, conn, start())

    assert result == grouping.GroupingResult(regrouped=True, joined=0, grouped=5, groups=2)
    one, two = group_of(conn, 1), group_of(conn, 2)
    assert None not in (one, two) and one != two
    assert faces_of(conn, 3) == [(None, None, None)]  # a group of one face gets no row
    assert [(g.id, g.faces) for g in db.list_face_groups(conn, MODEL)] == [(one, 3), (two, 2)]
    assert group_runs(conn) == [("done", 6)]


def test_a_later_step_joins_new_faces_to_people_and_groups(lib, start):
    root, conn, state = lib
    detect_and_group(root, conn, start())
    ana = db.find_or_create_person(conn, "Ana")
    two = group_of(conn, 2)
    db.name_group(conn, group_of(conn, 1), ana)

    add_photos(state["src"], {1: "d", 2: "c"})  # put there by the test, not by Imagory
    state["before"] = snapshot(state["src"])
    state["scan"]()
    result = detect_and_group(root, conn, start())

    # 5 unassigned faces after 6 at the last re-group: incremental.
    assert result == grouping.GroupingResult(regrouped=False, joined=1, grouped=1, groups=1)
    assert faces_of(conn, 1)[-1] == (ana, "auto", None)
    assert faces_of(conn, 1)[:3] == [(ana, "confirmed", None)] * 3
    assert faces_of(conn, 2) == [(None, None, two)] * 3
    new_photo = conn.execute(
        "SELECT p.id FROM photos p JOIN files f ON f.id = p.primary_file_id "
        "WHERE f.relative_path = 'person-1-d.jpg'"
    ).fetchone()[0]
    assert (new_photo, ana) in face_links(conn)
    assert group_runs(conn) == [("done", 6), ("joined", 4)]


def test_a_step_with_nothing_new_still_records_its_run(lib, start):
    root, conn, _ = lib
    detect_and_group(root, conn, start())

    result = detect_and_group(root, conn, start())

    assert result == grouping.GroupingResult(regrouped=False, joined=0, grouped=0, groups=0)
    assert group_runs(conn) == [("done", 6), ("joined", 6)]


def test_a_forced_re_group_groups_afresh_and_keeps_group_ids(lib, start):
    root, conn, _ = lib
    detect_and_group(root, conn, start())
    one, two = group_of(conn, 1), group_of(conn, 2)

    result = detect_and_group(root, conn, start(), force=True)

    assert result.regrouped and result.groups == 2
    assert (group_of(conn, 1), group_of(conn, 2)) == (one, two)
    assert group_runs(conn) == [("done", 6), ("done", 6)]


def test_a_helper_crash_on_cluster_applies_nothing(lib, start):
    root, conn, _ = lib
    applying = []

    with pytest.raises(client.HelperError):
        detect_and_group(root, conn, start("crash-on-cluster"), on_apply=applying.append)

    assert applying == []
    assert conn.execute("SELECT COUNT(*) FROM face_groups").fetchone()[0] == 0
    assert faces_of(conn, 1) == [(None, None, None)] * 3
    assert group_runs(conn) == [("failed", 0)]
    # The next step is a full re-group again: the failed one doesn't count.
    detect_and_group(root, conn, start())
    assert group_runs(conn) == [("failed", 0), ("done", 6)]


def test_on_apply_brackets_the_write(lib, start):
    root, conn, _ = lib
    seen = []

    def on_apply(applying: bool) -> None:
        groups = conn.execute("SELECT COUNT(*) FROM face_groups").fetchone()[0]
        seen.append((applying, groups, conn.in_transaction))

    detect_and_group(root, conn, start(), on_apply=on_apply)

    assert seen == [(True, 0, False), (False, 2, False)]


def test_missing_thresholds_fail_the_step_with_a_message(lib, start):
    root, conn, _ = lib
    helper = start()

    with pytest.raises(ValueError, match="no group threshold"):
        grouping.run_grouping(conn, helper, MODEL, {}, False, lambda applying: None)

    assert group_runs(conn) == [("failed", 0)]


def test_rank_similar_ranks_the_candidates_best_first(lib, start):
    root, conn, _ = lib
    helper = start()
    detect_and_group(root, conn, helper)
    ana = db.find_or_create_person(conn, "Ana")
    face_ids = [r[0] for r in conn.execute("SELECT id FROM faces ORDER BY id")]
    ones = [f for f in face_ids if faces_of_id(conn, f).startswith("person-1-")]
    db.confirm_faces(conn, ana, ones[:1])

    ranked = grouping.rank_similar(
        helper, MODEL, db.review_faces(conn, ana, MODEL), THRESHOLDS["suggest"]
    )

    assert sorted(f for f, _ in ranked) == ones[1:]
    scores = [s for _, s in ranked]
    assert scores == sorted(scores, reverse=True) and scores[-1] >= THRESHOLDS["suggest"]


def faces_of_id(conn, face_id: int) -> str:
    return conn.execute(
        "SELECT f.relative_path FROM faces fa JOIN photos p ON p.id = fa.photo_id "
        "JOIN files f ON f.id = p.primary_file_id WHERE fa.id = ?",
        (face_id,),
    ).fetchone()[0]
