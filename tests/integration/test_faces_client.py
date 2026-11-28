import hashlib
import struct
import threading
from pathlib import Path

import pytest
from PIL import Image

from imagory.faces import client
from imagory.faces.client import HelperError
from imagory.faces.crops import CROP_SIZE, crop_relative_path
from imagory.faces.protocol import (
    Cluster,
    Clustered,
    Detect,
    Detected,
    DetectItem,
    FaceVector,
    Ranked,
    Similar,
    chunks,
)
from tests.fake_faces_helper import FAKE_MODEL, command
from tests.fake_faces_helper import _embedding as fake_embedding
from tests.fs_snapshot import assert_unchanged, snapshot


def test_hello_returns_the_helper_reply():
    reply = client.hello(command())
    assert reply.models == (FAKE_MODEL,)


@pytest.mark.parametrize(
    ("mode", "message"),
    [
        ("old", "Download the version"),
        ("silent", "stopped without answering"),
        ("garbage", "can't read"),
    ],
)
def test_hello_explains_a_broken_helper(mode, message):
    with pytest.raises(HelperError, match=message):
        client.hello(command(mode))


def test_hello_explains_a_missing_program(tmp_path):
    with pytest.raises(HelperError, match="could not start"):
        client.hello([str(tmp_path / "missing")])


def test_helper_shakes_hands_and_closes(tmp_path):
    helper = client.Helper(command(), tmp_path / "helper.log")
    assert helper.info.models == (FAKE_MODEL,)
    helper.close()
    assert helper._process.returncode == 0


def test_helper_explains_a_broken_helper_and_stops_it(tmp_path):
    with pytest.raises(HelperError, match="Download the version"):
        client.Helper(command("old"), tmp_path / "helper.log")


def test_receive_after_the_helper_stops_raises(tmp_path):
    helper = client.Helper(command(), tmp_path / "helper.log")
    helper.kill()
    with pytest.raises(HelperError, match="stopped without answering"):
        helper.receive()


def _hash(name: str) -> str:
    return hashlib.blake2b(name.encode(), digest_size=16).hexdigest()


def _item(photos: Path, photo_id: int, name: str) -> DetectItem:
    return DetectItem(photo_id, str(photos / name), _hash(name))


def _detect(batch_id: int, items: tuple[DetectItem, ...], crops: Path) -> Detect:
    return Detect(batch_id, FAKE_MODEL.id, 1024, str(crops), items)


def _make_photos(folder: Path, names: tuple[str, ...]) -> None:
    folder.mkdir()
    for name in names:
        Image.new("RGB", (300, 200), (90, 120, 150)).save(folder / name)


def _embedding(face) -> tuple[float, ...]:
    """The face's float16 little-endian embedding as floats."""
    return struct.unpack(f"<{len(face.embedding) // 2}e", face.embedding)


def _cosine(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


@pytest.fixture
def photos(tmp_path):
    folder = tmp_path / "photos"
    _make_photos(
        folder, ("person-3-a.jpg", "person-3-b.jpg", "person-7.jpg", "nobody.jpg", "plain.jpg")
    )
    return folder


@pytest.fixture
def helper(tmp_path):
    started = client.Helper(command(), tmp_path / "helper.log")
    yield started
    started.close()


def test_detect_answers_two_batches_in_order(photos, helper, tmp_path):
    crops = tmp_path / "faces"
    before = snapshot(photos)
    first = (
        _item(photos, 1, "person-3-a.jpg"),
        _item(photos, 2, "person-3-b.jpg"),
        _item(photos, 3, "person-7.jpg"),
        _item(photos, 4, "nobody.jpg"),
        DetectItem(5, str(photos / "bad-scan.jpg"), _hash("bad-scan.jpg")),
    )
    second = (_item(photos, 6, "plain.jpg"),)
    helper.send(_detect(1, first, crops))
    helper.send(_detect(2, second, crops))

    reply_1 = helper.receive()
    reply_2 = helper.receive()

    assert isinstance(reply_1, Detected) and reply_1.batch_id == 1
    assert [item.photo_id for item in reply_1.items] == [1, 2, 3, 4, 5]
    assert [len(item.faces) for item in reply_1.items] == [1, 1, 1, 0, 0]
    assert reply_1.items[4].error == "cannot read"
    assert all(item.error is None for item in reply_1.items[:4])

    assert isinstance(reply_2, Detected) and reply_2.batch_id == 2
    plain = reply_2.items[0]
    assert plain.photo_id == 6 and plain.error is None
    assert len(plain.faces) == int(_hash("plain.jpg")[0], 16) % 3

    for item, detect_item in zip(reply_1.items[:3], first[:3], strict=True):
        for index in range(len(item.faces)):
            crop = crops / crop_relative_path(FAKE_MODEL.id, detect_item.content_hash, index)
            with Image.open(crop) as image:
                assert image.size == (CROP_SIZE, CROP_SIZE)
    assert_unchanged(photos, before)


def test_same_person_is_close_and_others_are_far(photos, helper, tmp_path):
    helper.send(
        _detect(
            1,
            (
                _item(photos, 1, "person-3-a.jpg"),
                _item(photos, 2, "person-3-b.jpg"),
                _item(photos, 3, "person-7.jpg"),
            ),
            tmp_path / "faces",
        )
    )
    same_a, same_b, other = (_embedding(item.faces[0]) for item in helper.receive().items)

    assert len(same_a) == FAKE_MODEL.embedding_size
    assert _cosine(same_a, same_b) > 0.9
    assert _cosine(same_a, other) < 0.5


def test_crash_after_two_answers_one_batch_then_raises(photos, tmp_path):
    crashing = client.Helper(command("crash-after-2"), tmp_path / "helper.log")
    try:
        items = (_item(photos, 1, "person-3-a.jpg"),)
        crashing.send(_detect(1, items, tmp_path / "faces"))
        crashing.send(_detect(2, items, tmp_path / "faces"))

        assert crashing.receive().batch_id == 1
        with pytest.raises(HelperError):
            crashing.receive()
    finally:
        crashing.close()


def test_kill_from_another_thread_unblocks_receive(tmp_path):
    waiting = client.Helper(command(), tmp_path / "helper.log")
    try:
        timer = threading.Timer(0.3, waiting.kill)
        timer.start()
        with pytest.raises(HelperError):
            waiting.receive()
        timer.join()
    finally:
        waiting.close()


def _vector(face_id: int, identity: int, name: str, **fields) -> FaceVector:
    """A face of ``identity`` from the photo ``name``, as the app sends it for grouping."""
    return FaceVector(face_id, fake_embedding(identity, _hash(name)), **fields)


def _run_cluster(helper, request_id: int, faces, *, regroup: bool = True) -> Clustered:
    helper.send(Cluster(request_id, FAKE_MODEL.id, group=0.42, join=0.45, regroup=regroup))
    for message in chunks(request_id, faces):
        helper.send(message)
    return helper.receive()


def _run_similar(helper, request_id: int, faces, min_score: float) -> Ranked:
    helper.send(Similar(request_id, FAKE_MODEL.id, min_score))
    for message in chunks(request_id, faces):
        helper.send(message)
    return helper.receive()


def test_cluster_joins_confirmed_people_and_groups_the_rest(helper):
    faces = (
        _vector(1, 1, "a-1.jpg", person_id=10),
        _vector(2, 1, "a-2.jpg", person_id=10),
        _vector(3, 1, "a-3.jpg"),
        _vector(4, 1, "a-4.jpg"),
        _vector(5, 2, "b-1.jpg"),
        _vector(6, 2, "b-2.jpg"),
        _vector(7, 2, "b-3.jpg"),
        _vector(8, 3, "c-1.jpg"),
        _vector(9, 3, "c-2.jpg"),
        _vector(10, 4, "d-1.jpg"),  # alone, so it gets no label
    )

    reply = _run_cluster(helper, 1, faces)

    assert reply == Clustered(
        1,
        joins=((3, 10), (4, 10)),
        groups=((5, 0), (6, 0), (7, 0), (8, 1), (9, 1)),
    )


def test_cluster_holds_a_rejected_person(helper):
    faces = (
        _vector(1, 1, "a-1.jpg", person_id=10),
        _vector(2, 1, "a-2.jpg", person_id=10),
        _vector(3, 1, "a-3.jpg", rejected=(10,)),
    )

    reply = _run_cluster(helper, 1, faces)

    assert reply.joins == ()
    assert reply.groups == ()


def test_incremental_cluster_joins_the_group_of_a_similar_face(helper):
    faces = (
        _vector(5, 2, "b-1.jpg", group_id=4),
        _vector(6, 2, "b-2.jpg", group_id=4),
        _vector(7, 2, "b-3.jpg"),
        _vector(8, 3, "c-1.jpg"),
    )

    reply = _run_cluster(helper, 1, faces, regroup=False)

    assert reply.joins == ()
    assert reply.groups == ((7, 4),)


def test_similar_ranks_candidates_and_applies_min_score(helper):
    faces = (
        _vector(1, 1, "a-1.jpg", person_id=10),
        _vector(2, 1, "a-2.jpg", person_id=10),
        _vector(3, 2, "b-1.jpg", person_id=20),
        _vector(4, 1, "a-3.jpg"),
        _vector(5, 2, "b-2.jpg"),
        _vector(6, 3, "c-1.jpg"),
        _vector(7, 1, "same.jpg"),
        _vector(8, 1, "same.jpg"),  # the same embedding as 7, so an equal score
    )

    ranked = _run_similar(helper, 1, faces, min_score=0.5)
    ids = [face_id for face_id, _ in ranked.matches]
    scores = [score for _, score in ranked.matches]

    assert set(ids) == {4, 5, 7, 8}  # the identity-3 face scores below 0.5
    assert scores == sorted(scores, reverse=True)
    assert ids.index(7) < ids.index(8)

    with_everything = _run_similar(helper, 2, faces, min_score=-1.0)
    assert 6 in {face_id for face_id, _ in with_everything.matches}


def test_crash_on_cluster_raises_when_reading_the_reply(tmp_path):
    crashing = client.Helper(command("crash-on-cluster"), tmp_path / "helper.log")
    try:
        crashing.send(Cluster(1, FAKE_MODEL.id, group=0.42, join=0.45, regroup=True))
        for message in chunks(1, (_vector(1, 1, "a-1.jpg"),)):
            crashing.send(message)

        with pytest.raises(HelperError, match="stopped without answering"):
            crashing.receive()
    finally:
        crashing.close()
