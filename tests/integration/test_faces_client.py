import hashlib
import struct
import threading
from pathlib import Path

import pytest
from PIL import Image

from imagory.faces import client
from imagory.faces.client import HelperError
from imagory.faces.crops import CROP_SIZE, crop_relative_path
from imagory.faces.protocol import Detect, Detected, DetectItem
from tests.fake_faces_helper import FAKE_MODEL, command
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
