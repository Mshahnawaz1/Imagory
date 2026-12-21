"""Answering a ``detect`` request: decode photos, find faces, embed them, write their crops."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from imagory.faces import crops, protocol
from imagory_faces import images, models
from imagory_faces.recognition import Detection, FaceEngine

log = logging.getLogger("imagory_faces")

# A face this many pixels or more on its shorter side (in the decoded image) is "big enough";
# smaller ones lose quality in proportion. SFace is trained on 112 px aligned faces.
GOOD_FACE_PIXELS = 80
# More decoding threads decode further ahead and hold more full-size buffers: with 7 threads the
# helper peaked at 750 MB, with 3 at 470 MB, and it was no slower.
MAX_DECODE_THREADS = 3


def face_quality(detection: Detection) -> float:
    """0..1: the detector's confidence, scaled down for faces under ``GOOD_FACE_PIXELS``."""
    shorter_side = min(detection.box[2], detection.box[3])
    return detection.score * min(1.0, shorter_side / GOOD_FACE_PIXELS)


def to_face(detection: Detection, embedding: np.ndarray, size: tuple[int, int]) -> protocol.Face:
    """The protocol's face: box and landmarks as fractions of the image, a float16 embedding."""
    width, height = size
    x, y, w, h = detection.box
    left, top = min(max(x / width, 0.0), 1.0), min(max(y / height, 0.0), 1.0)
    box = (left, top, min(w / width, 1.0 - left), min(h / height, 1.0 - top))
    landmarks = tuple((detection.landmarks / (width, height)).reshape(-1).tolist())
    return protocol.Face(
        box=box,
        landmarks=landmarks,
        score=detection.score,
        quality=face_quality(detection),
        embedding=embedding.astype("<f2").tobytes(),
    )


def write_crop(image: Image.Image, box: tuple, destination: Path) -> None:
    """Save the face's square crop, resized to ``crops.CROP_SIZE``."""
    rect = crops.crop_rect(box, *image.size)
    crop = image.crop(rect).resize((crops.CROP_SIZE, crops.CROP_SIZE), Image.LANCZOS)
    destination.parent.mkdir(parents=True, exist_ok=True)
    crop.save(destination, "JPEG", quality=crops.CROP_QUALITY)


class Detector:
    """Runs ``detect`` batches. A few threads decode photos (Pillow releases the GIL) while this
    thread runs the models, which use ``threads`` threads of their own."""

    def __init__(self, threads: int, root: Path | None = None) -> None:
        self._threads = threads
        self._root = root or models.archive_root()
        self._pool = ThreadPoolExecutor(max_workers=min(threads, MAX_DECODE_THREADS))
        self._engine: FaceEngine | None = None

    def run(self, request: protocol.Detect) -> protocol.Detected:
        """One result per item, in order. A photo that fails gives an item with ``error``."""
        if request.model_id != models.MODEL_ID:
            message = f"unknown model {request.model_id}"
            items = tuple(protocol.DetectedItem(i.photo_id, (), message) for i in request.items)
            return protocol.Detected(request.batch_id, items)
        pending = [
            self._pool.submit(images.decode, Path(item.path), request.max_edge)
            for item in request.items
        ]
        results = []
        for item, decoding in zip(request.items, pending, strict=True):
            try:
                faces = self._find_faces(decoding.result(), item, request)
                results.append(protocol.DetectedItem(item.photo_id, faces))
            except Exception as exc:  # one bad photo must not stop the batch
                log.warning("photo %s failed: %s: %s", item.photo_id, type(exc).__name__, exc)
                results.append(
                    protocol.DetectedItem(item.photo_id, (), f"{type(exc).__name__}: {exc}")
                )
        return protocol.Detected(request.batch_id, tuple(results))

    def _find_faces(
        self, image: Image.Image, item: protocol.DetectItem, request: protocol.Detect
    ) -> tuple[protocol.Face, ...]:
        if not item.content_hash.isalnum():
            raise ValueError("bad content hash")
        engine = self._load_engine()
        faces = []
        for index, detection in enumerate(engine.detect(image)):
            face = to_face(detection, engine.embed(image, detection), image.size)
            relative = crops.crop_relative_path(request.model_id, item.content_hash, index)
            write_crop(image, face.box, Path(request.crops_dir) / relative)
            faces.append(face)
        return tuple(faces)

    def _load_engine(self) -> FaceEngine:
        if self._engine is None:
            self._engine = FaceEngine(
                self._root / models.YUNET_FILE, self._root / models.SFACE_FILE, self._threads
            )
        return self._engine
