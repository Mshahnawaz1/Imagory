import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from imagory_faces import models
from PIL import Image

from imagory.faces import crops, protocol
from tests.fs_snapshot import assert_unchanged, snapshot
from tests.imaging import make_image

pytest.importorskip("onnxruntime")  # the helper's own dependencies: uv run --all-packages
from imagory_faces import detect  # noqa: E402
from imagory_faces.recognition import Detection  # noqa: E402

HASH = "ab12cd34ef"


class FakeEngine:
    """One face in the middle of every image, embedding along the first axis."""

    def detect(self, image):
        w, h = image.size
        landmarks = np.array([[0.4, 0.4], [0.6, 0.4], [0.5, 0.5], [0.42, 0.6], [0.58, 0.6]]) * (
            w,
            h,
        )
        return [Detection((0.4 * w, 0.3 * h, 0.2 * w, 0.4 * h), landmarks, 0.97)]

    def embed(self, image, detection):
        return np.eye(128, dtype=np.float32)[0]


@pytest.fixture
def detector(monkeypatch):
    result = detect.Detector(threads=2)
    monkeypatch.setattr(result, "_load_engine", FakeEngine)
    return result


def request(tmp_path, *names, crops_dir=None, model_id=models.MODEL_ID):
    items = tuple(
        protocol.DetectItem(i, str(tmp_path / name), HASH + str(i)) for i, name in enumerate(names)
    )
    return protocol.Detect(1, model_id, 1024, str(crops_dir or tmp_path / "crops"), items)


def test_face_is_normalised_to_the_oriented_image_with_a_float16_embedding(tmp_path, detector):
    make_image(tmp_path / "a.jpg", size=(400, 200), orientation=6)  # upright it is 200 x 400
    (item,) = detector.run(request(tmp_path, "a.jpg")).items
    (face,) = item.faces
    assert face.box == pytest.approx((0.4, 0.3, 0.2, 0.4))
    assert face.landmarks[:2] == pytest.approx((0.4, 0.4))
    assert face.score == 0.97
    assert 0 < face.quality < face.score  # 80 px wide in a 200 px image: under the good size
    assert len(face.embedding) == 128 * 2
    assert np.frombuffer(face.embedding, "<f2")[0] == 1.0


def test_crop_is_written_where_crop_relative_path_says(tmp_path, detector):
    make_image(tmp_path / "a.jpg", size=(400, 300))
    detector.run(request(tmp_path, "a.jpg"))
    crop = tmp_path / "crops" / crops.crop_relative_path(models.MODEL_ID, HASH + "0", 0)
    with Image.open(crop) as image:
        assert image.size == (crops.CROP_SIZE, crops.CROP_SIZE)
        assert image.format == "JPEG"
    assert {p for p in (tmp_path / "crops").rglob("*") if p.is_file()} == {crop}


def test_one_unreadable_photo_is_an_error_and_the_batch_goes_on(tmp_path, detector):
    make_image(tmp_path / "a.jpg")
    (tmp_path / "broken.jpg").write_bytes(b"not a picture")
    make_image(tmp_path / "c.png")
    reply = detector.run(request(tmp_path, "a.jpg", "broken.jpg", "missing.jpg", "c.png"))
    assert [i.photo_id for i in reply.items] == [0, 1, 2, 3]
    assert [bool(i.faces) for i in reply.items] == [True, False, False, True]
    assert reply.items[1].error and reply.items[2].error
    assert reply.items[0].error is None


def test_unknown_model_and_bad_hash_are_errors_that_write_nothing(tmp_path, detector):
    make_image(tmp_path / "a.jpg")
    reply = detector.run(request(tmp_path, "a.jpg", model_id="other-model"))
    assert reply.items[0].error
    bad = protocol.Detect(
        1,
        models.MODEL_ID,
        1024,
        str(tmp_path / "crops"),
        (protocol.DetectItem(0, str(tmp_path / "a.jpg"), "../x"),),
    )
    assert detector.run(bad).items[0].error
    assert not (tmp_path / "crops").exists()


def test_photos_are_never_modified(tmp_path, detector):
    photos = tmp_path / "photos"
    make_image(photos / "a.jpg")
    before = snapshot(photos)
    detector.run(request(photos, "a.jpg", crops_dir=tmp_path / "crops"))
    assert_unchanged(photos, before)


def run_protocol(text: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(Path(models.__file__).parents[1])}
    return subprocess.run(
        [sys.executable, "-m", "imagory_faces"],
        input=text,
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
    )


def test_protocol_loop_answers_detect_with_an_error_for_an_unreadable_file(tmp_path):
    lines = [
        protocol.encode(
            protocol.Detect(
                7,
                models.MODEL_ID,
                1024,
                str(tmp_path / "c"),
                (protocol.DetectItem(3, str(tmp_path / "nothing.jpg"), HASH),),
            )
        ),
        protocol.encode(protocol.Bye()),
    ]
    result = run_protocol("".join(lines))
    reply = protocol.decode_reply(result.stdout.splitlines()[0])
    assert isinstance(reply, protocol.Detected)
    assert reply.batch_id == 7 and reply.items[0].photo_id == 3 and reply.items[0].error


# Real models. Skipped unless extensions/faces/models/ was built and sample photos are given:
#   IMAGORY_FACE_SAMPLES=<folder with obama1.jpg, obama2.jpg, biden1.jpg, solvay1927.jpg, ...>

SAMPLES = Path(os.environ.get("IMAGORY_FACE_SAMPLES", ".face-models/samples"))
needs_models = pytest.mark.skipif(
    not models.available_models() or not (SAMPLES / "obama1.jpg").is_file(),
    reason="face models or sample photos not available",
)


def real_detect(tmp_path, *names):
    folder = tmp_path / "photos"
    folder.mkdir(exist_ok=True)
    for name in names:
        shutil.copy(SAMPLES / name, folder / name)
    before = snapshot(folder)
    reply = detect.Detector(threads=2).run(request(folder, *names, crops_dir=tmp_path / "crops"))
    assert_unchanged(folder, before)
    return reply.items


def embedding(face: protocol.Face) -> np.ndarray:
    return np.frombuffer(face.embedding, "<f2").astype(np.float32)


@pytest.mark.face_model
@needs_models
def test_real_models_tell_people_apart(tmp_path):
    items = real_detect(tmp_path, "obama1.jpg", "obama2.jpg", "biden1.jpg")
    obama1, obama2, biden1 = (i.faces for i in items)
    assert len(obama1) == len(obama2) == len(biden1) == 1
    same = float(embedding(obama1[0]) @ embedding(obama2[0]))
    different = float(embedding(obama1[0]) @ embedding(biden1[0]))
    assert np.linalg.norm(embedding(obama1[0])) == pytest.approx(1.0, abs=1e-2)
    assert same > 0.363 > different  # OpenCV's SFace "same person" threshold
    assert 0.5 < obama1[0].quality <= 1.0
    assert len(list((tmp_path / "crops").rglob("*.jpg"))) == 3


@pytest.mark.face_model
@needs_models
def test_real_models_find_many_faces_in_a_group_photo(tmp_path):
    (item,) = real_detect(tmp_path, "solvay1927.jpg")
    assert len(item.faces) >= 15


@pytest.mark.face_model
@needs_models
def test_real_models_find_no_face_in_a_blank_image(tmp_path):
    blank = make_image(tmp_path / "photos" / "blank.png", size=(800, 600), color=(120, 120, 120))
    reply = detect.Detector(threads=2).run(request(blank.parent, "blank.png"))
    assert reply.items[0].faces == () and reply.items[0].error is None
