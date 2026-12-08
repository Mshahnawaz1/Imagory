"""A stand-in for the faces helper in tests: speaks the protocol and needs no model.

Run as ``python fake_faces_helper.py [mode] [--threads N]``; hello reports N (default 1).
Modes: ``ok`` (default), ``old`` (answers with a protocol range the app doesn't speak),
``silent`` (exits without answering), ``garbage`` (answers with a line that isn't JSON),
``crash-after-<n>`` (exits with code 4 on the n-th ``detect`` without answering it),
``hang-on-hello`` and ``hang-after-2`` (stop answering at hello or the second batch),
``crash-on-cluster`` (exits with code 5 on the ``FacesEnd`` of a ``cluster`` without answering).

``cluster`` and ``similar`` follow the rules in ``protocol.py``, with cosine as the dot product of
the renormalised float16 embeddings.

``detect`` needs no model. The file name decides the faces: ``bad`` gives an error, ``nobody``
no face, ``person-<k>`` one face of identity k, anything else 0 to 2 faces from the content hash.

The helper reports ``FAKE_VERSION``, or the ``FAKE_FACES_VERSION`` environment variable when it
is set, so a test can build an archive whose helper reports another version.
"""

from __future__ import annotations

import math
import os
import random
import re
import struct
import sys
import time
from pathlib import Path

from PIL import Image

from imagory.faces import protocol
from imagory.faces.crops import CROP_QUALITY, CROP_SIZE, crop_rect, crop_relative_path

FAKE_VERSION = "0.0.0-fake"
FAKE_MODEL = protocol.ModelInfo(id="fake-model", embedding_size=128, licence="MIT")
_LANDMARK_FRACTIONS = ((0.3, 0.35), (0.7, 0.35), (0.5, 0.55), (0.35, 0.8), (0.65, 0.8))
_NOISE = 0.1  # relative size of the per-photo noise on an identity's base vector


def command(mode: str = "ok") -> list[str]:
    """The command line that starts this fake helper."""
    return [sys.executable, str(Path(__file__).resolve()), mode]


def main(mode: str, threads: int) -> int:
    if mode == "silent":
        return 3
    crash_at = _crash_after(mode)
    detects = 0
    pending: protocol.Cluster | protocol.Similar | None = None
    faces: list[protocol.FaceVector] = []
    for line in sys.stdin:
        request = protocol.decode_request(line)
        if isinstance(request, protocol.Bye):
            return 0
        if (mode == "hang-on-hello" and isinstance(request, protocol.Hello)) or (
            mode == "hang-after-2" and isinstance(request, protocol.Detect) and detects == 1
        ):
            print(f"{mode}: waiting", file=sys.stderr, flush=True)
            time.sleep(60)
            return 6
        if mode == "garbage":
            sys.stdout.write("not json\n")
        elif isinstance(request, protocol.Detect):
            detects += 1
            if detects == crash_at:
                return 4
            sys.stdout.write(protocol.encode(_detect(request)))
        elif isinstance(request, (protocol.Cluster, protocol.Similar)):
            pending, faces = request, []
        elif pending is not None and isinstance(request, protocol.FaceChunk):
            faces.extend(request.faces)
        elif pending is not None and isinstance(request, protocol.FacesEnd):
            if mode == "crash-on-cluster" and isinstance(pending, protocol.Cluster):
                return 5
            sys.stdout.write(protocol.encode(_answer(pending, faces)))
            pending = None
        else:
            sys.stdout.write(protocol.encode(_hello_reply(mode, threads)))
        sys.stdout.flush()
    return 0


def _crash_after(mode: str) -> int:
    match = re.fullmatch(r"crash-after-(\d+)", mode)
    return int(match.group(1)) if match else 0


def _hello_reply(mode: str, threads: int) -> protocol.HelloReply:
    low, high = (99, 99) if mode == "old" else (1, protocol.PROTOCOL_VERSION)
    version = os.environ.get("FAKE_FACES_VERSION", FAKE_VERSION)
    return protocol.HelloReply(version, low, high, (FAKE_MODEL,), threads=threads)


def _detect(request: protocol.Detect) -> protocol.Detected:
    items = tuple(_detect_item(request, item) for item in request.items)
    return protocol.Detected(request.batch_id, items)


def _detect_item(request: protocol.Detect, item: protocol.DetectItem) -> protocol.DetectedItem:
    name = Path(item.path).name
    if "bad" in name:
        return protocol.DetectedItem(item.photo_id, (), error="cannot read")
    try:
        with Image.open(item.path) as opened:
            image = opened.convert("RGB")
    except OSError:
        return protocol.DetectedItem(item.photo_id, (), error="cannot read")
    faces = []
    for index, identity in enumerate(_identities(name, item.content_hash)):
        box = _box(index)
        faces.append(_face(identity, box, item.content_hash))
        crop_path = Path(request.crops_dir) / crop_relative_path(
            request.model_id, item.content_hash, index
        )
        _write_crop(image, box, crop_path)
    return protocol.DetectedItem(item.photo_id, tuple(faces))


def _identities(name: str, content_hash: str) -> list[int]:
    if "nobody" in name:
        return []
    match = re.search(r"person-(\d+)", name)
    if match:
        return [int(match.group(1))]
    count = int(content_hash[0], 16) % 3
    return [int(content_hash[i + 1], 16) for i in range(count)]


def _box(index: int) -> tuple[float, float, float, float]:
    return (0.1 + 0.3 * index, 0.2, 0.2, 0.2)


def _face(
    identity: int, box: tuple[float, float, float, float], content_hash: str
) -> protocol.Face:
    x, y, w, h = box
    landmarks = tuple(v for fx, fy in _LANDMARK_FRACTIONS for v in (x + fx * w, y + fy * h))
    return protocol.Face(
        box=box,
        landmarks=landmarks,
        score=0.99,
        quality=0.8,
        embedding=_embedding(identity, content_hash),
    )


def _embedding(identity: int, content_hash: str) -> bytes:
    """A unit vector near identity k's base vector; the same identity gives cosine > 0.9."""
    base = random.Random(identity)
    noise = random.Random(content_hash)
    values = [
        base.gauss(0, 1) + _NOISE * noise.gauss(0, 1) for _ in range(FAKE_MODEL.embedding_size)
    ]
    norm = math.sqrt(sum(v * v for v in values))
    return struct.pack(f"<{FAKE_MODEL.embedding_size}e", *(v / norm for v in values))


def _answer(
    request: protocol.Cluster | protocol.Similar, faces: list[protocol.FaceVector]
) -> protocol.Clustered | protocol.Ranked:
    vectors = {face.face_id: _unit(face.embedding) for face in faces}
    references = _references(faces, vectors)
    if isinstance(request, protocol.Cluster):
        return _cluster(request, faces, vectors, references)
    return _similar(request, faces, vectors, references)


def _unit(embedding: bytes) -> tuple[float, ...]:
    """A face's embedding as floats, renormalised so that a dot product is a cosine."""
    values = struct.unpack(f"<{len(embedding) // 2}e", embedding)
    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return tuple(v / norm for v in values)


def _cosine(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _references(
    faces: list[protocol.FaceVector], vectors: dict[int, tuple[float, ...]]
) -> dict[int, list[tuple[float, ...]]]:
    """The vectors of the confirmed faces, by person."""
    references: dict[int, list[tuple[float, ...]]] = {}
    for face in faces:
        if face.person_id is not None:
            references.setdefault(face.person_id, []).append(vectors[face.face_id])
    return references


def _best_person(
    vector: tuple[float, ...],
    references: dict[int, list[tuple[float, ...]]],
    rejected: tuple[int, ...] = (),
) -> tuple[int, float] | None:
    """The person whose references the vector matches best, with the score.

    The score is the mean of the 3 best cosines with a person's references (all of them if
    there are fewer). Ties go to the lower person id.
    """
    best: tuple[int, float] | None = None
    for person_id in sorted(references):
        if person_id in rejected:
            continue
        cosines = sorted((_cosine(vector, ref) for ref in references[person_id]), reverse=True)
        top = cosines[:3]
        score = sum(top) / len(top)
        if best is None or score > best[1]:
            best = (person_id, score)
    return best


def _cluster(
    request: protocol.Cluster,
    faces: list[protocol.FaceVector],
    vectors: dict[int, tuple[float, ...]],
    references: dict[int, list[tuple[float, ...]]],
) -> protocol.Clustered:
    joins: list[tuple[int, int]] = []
    unjoined: list[protocol.FaceVector] = []
    for face in faces:
        if face.person_id is not None:
            continue
        best = _best_person(vectors[face.face_id], references, face.rejected)
        if best is not None and best[1] >= request.join:
            joins.append((face.face_id, best[0]))
        else:
            unjoined.append(face)
    if request.regroup:
        groups = _regroup(unjoined, vectors, request.group)
    else:
        groups = _attach(unjoined, vectors, request.group)
    return protocol.Clustered(request.request_id, tuple(sorted(joins)), tuple(sorted(groups)))


def _regroup(
    faces: list[protocol.FaceVector], vectors: dict[int, tuple[float, ...]], group: float
) -> list[tuple[int, int]]:
    """Label each connected component of two or more faces, linked by cosine >= ``group``."""
    ids = sorted(face.face_id for face in faces)
    seen: set[int] = set()
    components: list[list[int]] = []
    for start in ids:  # components come out ordered by their smallest face id
        if start in seen:
            continue
        seen.add(start)
        members, stack = [], [start]
        while stack:
            current = stack.pop()
            members.append(current)
            for other in ids:
                if other not in seen and _cosine(vectors[current], vectors[other]) >= group:
                    seen.add(other)
                    stack.append(other)
        if len(members) > 1:
            components.append(members)
    return [(face_id, label) for label, members in enumerate(components) for face_id in members]


def _attach(
    faces: list[protocol.FaceVector], vectors: dict[int, tuple[float, ...]], group: float
) -> list[tuple[int, int]]:
    """Give each face with no group the group of its most similar grouped face, if close enough."""
    grouped = sorted((f for f in faces if f.group_id is not None), key=lambda f: f.face_id)
    placed: list[tuple[int, int]] = []
    for face in faces:
        if face.group_id is not None or not grouped:
            continue
        vector = vectors[face.face_id]
        nearest = max(grouped, key=lambda f: _cosine(vector, vectors[f.face_id]))
        if _cosine(vector, vectors[nearest.face_id]) >= group:
            placed.append((face.face_id, nearest.group_id))
    return placed


def _similar(
    request: protocol.Similar,
    faces: list[protocol.FaceVector],
    vectors: dict[int, tuple[float, ...]],
    references: dict[int, list[tuple[float, ...]]],
) -> protocol.Ranked:
    matches: list[tuple[int, float]] = []
    for face in faces:
        if face.person_id is not None or not references:
            continue
        best = _best_person(vectors[face.face_id], references)
        if best is not None and best[1] >= request.min_score:
            matches.append((face.face_id, best[1]))
    matches.sort(key=lambda match: (-match[1], match[0]))
    return protocol.Ranked(request.request_id, tuple(matches))


def _write_crop(image: Image.Image, box: tuple[float, float, float, float], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    crop = image.crop(crop_rect(box, image.width, image.height))
    crop.resize((CROP_SIZE, CROP_SIZE)).save(path, "JPEG", quality=CROP_QUALITY)


if __name__ == "__main__":
    args = sys.argv[1:]
    threads = int(args[args.index("--threads") + 1]) if "--threads" in args else 1
    sys.exit(main(args[0] if args else "ok", threads))
