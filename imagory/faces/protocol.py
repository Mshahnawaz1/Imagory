"""Messages between the app and the faces helper: one line of UTF-8 JSON each.

Standard library only, so the helper program can bundle this same file.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass

PROTOCOL_VERSION = 1


class ProtocolError(ValueError):
    """A line that is not a valid message."""


@dataclass(frozen=True)
class ModelInfo:
    id: str
    embedding_size: int
    licence: str


@dataclass(frozen=True)
class Hello:
    """App to helper: the protocol version the app speaks."""

    protocol: int


@dataclass(frozen=True)
class HelloReply:
    """Helper to app: who it is and what it can do."""

    helper_version: str
    protocol_min: int
    protocol_max: int
    models: tuple[ModelInfo, ...]
    threads: int


@dataclass(frozen=True)
class Bye:
    """App to helper: exit now."""


@dataclass(frozen=True)
class DetectItem:
    photo_id: int
    path: str  # absolute path of the photo's primary file, opened read-only
    content_hash: str


@dataclass(frozen=True)
class Detect:
    """App to helper: find faces in a batch of photos, writing each face's crop to
    ``crops_dir / crops.crop_relative_path(model_id, content_hash, n)``, n being the face's
    index in the reply."""

    batch_id: int
    model_id: str
    max_edge: int  # longest edge of the decoded image used for detection
    crops_dir: str  # the data folder's thumbs/faces
    items: tuple[DetectItem, ...]


@dataclass(frozen=True)
class Face:
    box: tuple[float, float, float, float]  # x, y, w, h as fractions of the oriented image
    landmarks: tuple[float, ...]  # 5 points as x1, y1, ..., x5, y5, same units as box
    score: float  # detector confidence, 0..1
    quality: float  # 0..1, higher is better for grouping
    embedding: bytes  # float16 little-endian, L2-normalised; base64 in JSON


@dataclass(frozen=True)
class DetectedItem:
    photo_id: int
    faces: tuple[Face, ...]
    error: str | None = None  # set when the photo couldn't be read; faces is then empty


@dataclass(frozen=True)
class Detected:
    """Helper to app: the result for every item of one ``Detect``, in the same order."""

    batch_id: int
    items: tuple[DetectedItem, ...]


# Faces travel to the helper in chunks of this many, so no line gets huge.
CHUNK_FACES = 1000


@dataclass(frozen=True)
class FaceVector:
    """One face sent for grouping or a similarity search."""

    face_id: int
    embedding: bytes  # float16 little-endian, L2-normalised; base64 in JSON
    person_id: int | None = None  # set only on a confirmed face: a reference for that person
    group_id: int | None = None  # the face's current group, if any
    rejected: tuple[int, ...] = ()  # people the user said this face is not


@dataclass(frozen=True)
class Cluster:
    """App to helper: place the faces that follow, in ``FaceChunk`` messages ended by
    ``FacesEnd``.

    Step 1: each face without a ``person_id`` joins the person whose reference faces it
    matches best (the mean of its 3 best cosines with them, or of all if fewer), skipping
    people in ``rejected``, when that is at least ``join``. Step 2 places the faces left: with
    ``regroup`` every one of them is grouped afresh (exact kNN, k = 10, damped Chinese
    Whispers, edges at least ``group``); without it, only those with no ``group_id`` are,
    each joining the group of its most similar grouped face if that is at least ``group``.
    """

    request_id: int
    model_id: str
    group: float
    join: float
    regroup: bool


@dataclass(frozen=True)
class Similar:
    """App to helper: rank the candidate faces (no ``person_id``) that follow by how well
    they match the reference faces (with one), like step 1 of ``Cluster``."""

    request_id: int
    model_id: str
    min_score: float  # candidates scoring below this are left out


@dataclass(frozen=True)
class FaceChunk:
    request_id: int
    faces: tuple[FaceVector, ...]


@dataclass(frozen=True)
class FacesEnd:
    """App to helper: the last chunk of a ``Cluster`` or ``Similar`` has been sent."""

    request_id: int


@dataclass(frozen=True)
class Clustered:
    """Helper to app: where the faces of a ``Cluster`` went.

    ``joins`` are (face id, person id) from step 1. ``groups`` are (face id, label) from
    step 2: with ``regroup`` the labels are new numbers (0, 1, ...) and faces left alone are
    not listed; without it a label is the ``group_id`` the face joined. A face in neither
    has no person and no group.
    """

    request_id: int
    joins: tuple[tuple[int, int], ...]
    groups: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class Ranked:
    """Helper to app: (face id, score) for the candidates of a ``Similar``, best first."""

    request_id: int
    matches: tuple[tuple[int, float], ...]


Request = Hello | Detect | Cluster | Similar | FaceChunk | FacesEnd | Bye
Reply = HelloReply | Detected | Clustered | Ranked

_TYPE_NAMES = {
    Hello: "hello",
    Detect: "detect",
    Cluster: "cluster",
    Similar: "similar",
    FaceChunk: "faces",
    FacesEnd: "end",
    Bye: "bye",
    HelloReply: "hello",
    Detected: "detected",
    Clustered: "clustered",
    Ranked: "ranked",
}


def chunks(request_id: int, faces: Sequence[FaceVector]) -> Iterator[FaceChunk | FacesEnd]:
    """The messages that send ``faces`` after a ``Cluster`` or ``Similar``."""
    for start in range(0, len(faces), CHUNK_FACES):
        yield FaceChunk(request_id, tuple(faces[start : start + CHUNK_FACES]))
    yield FacesEnd(request_id)


def encode(message: Request | Reply) -> str:
    """Return the message as one JSON line, ending in a newline."""
    data = {"type": _TYPE_NAMES[type(message)], **asdict(message)}
    return json.dumps(data, separators=(",", ":"), default=_bytes_to_text) + "\n"


def decode_request(line: str) -> Request:
    """Read a message the app sent (used by the helper)."""
    data = _load(line)
    try:
        match data.pop("type"):
            case "hello":
                return Hello(protocol=int(data["protocol"]))
            case "detect":
                return Detect(
                    batch_id=int(data["batch_id"]),
                    model_id=str(data["model_id"]),
                    max_edge=int(data["max_edge"]),
                    crops_dir=str(data["crops_dir"]),
                    items=tuple(
                        DetectItem(int(i["photo_id"]), str(i["path"]), str(i["content_hash"]))
                        for i in data["items"]
                    ),
                )
            case "cluster":
                return Cluster(
                    request_id=int(data["request_id"]),
                    model_id=str(data["model_id"]),
                    group=float(data["group"]),
                    join=float(data["join"]),
                    regroup=bool(data["regroup"]),
                )
            case "similar":
                return Similar(
                    int(data["request_id"]), str(data["model_id"]), float(data["min_score"])
                )
            case "faces":
                return FaceChunk(
                    int(data["request_id"]), tuple(_face_vector(f) for f in data["faces"])
                )
            case "end":
                return FacesEnd(int(data["request_id"]))
            case "bye":
                return Bye()
    except (KeyError, TypeError, ValueError) as exc:
        raise ProtocolError(f"bad request: {line.strip()[:200]}") from exc
    raise ProtocolError(f"unknown request: {line.strip()[:200]}")


def decode_reply(line: str) -> Reply:
    """Read a message the helper sent (used by the app)."""
    data = _load(line)
    try:
        match data.pop("type"):
            case "detected":
                return Detected(
                    int(data["batch_id"]), tuple(_detected_item(i) for i in data["items"])
                )
            case "clustered":
                return Clustered(
                    int(data["request_id"]),
                    joins=tuple((int(f), int(p)) for f, p in data["joins"]),
                    groups=tuple((int(f), int(g)) for f, g in data["groups"]),
                )
            case "ranked":
                return Ranked(
                    int(data["request_id"]), tuple((int(f), float(s)) for f, s in data["matches"])
                )
            case "hello":
                return HelloReply(
                    helper_version=str(data["helper_version"]),
                    protocol_min=int(data["protocol_min"]),
                    protocol_max=int(data["protocol_max"]),
                    models=tuple(
                        ModelInfo(str(m["id"]), int(m["embedding_size"]), str(m["licence"]))
                        for m in data["models"]
                    ),
                    threads=int(data["threads"]),
                )
    except (KeyError, TypeError, ValueError) as exc:
        raise ProtocolError(f"bad reply: {line.strip()[:200]}") from exc
    raise ProtocolError(f"unknown reply: {line.strip()[:200]}")


def supports(reply: HelloReply, version: int = PROTOCOL_VERSION) -> bool:
    """Whether the helper speaks the given protocol version."""
    return reply.protocol_min <= version <= reply.protocol_max


def _detected_item(data: dict) -> DetectedItem:
    error = data.get("error")
    return DetectedItem(
        photo_id=int(data["photo_id"]),
        faces=tuple(_face(f) for f in data["faces"]),
        error=None if error is None else str(error),
    )


def _face(data: dict) -> Face:
    box = tuple(float(v) for v in data["box"])
    landmarks = tuple(float(v) for v in data["landmarks"])
    if len(box) != 4 or len(landmarks) != 10:
        raise ValueError("a face needs 4 box values and 10 landmark values")
    return Face(
        box=box,
        landmarks=landmarks,
        score=float(data["score"]),
        quality=float(data["quality"]),
        embedding=base64.b64decode(data["embedding"], validate=True),
    )


def _face_vector(data: dict) -> FaceVector:
    person_id, group_id = data.get("person_id"), data.get("group_id")
    return FaceVector(
        face_id=int(data["face_id"]),
        embedding=base64.b64decode(data["embedding"], validate=True),
        person_id=None if person_id is None else int(person_id),
        group_id=None if group_id is None else int(group_id),
        rejected=tuple(int(p) for p in data.get("rejected", ())),
    )


def _bytes_to_text(value: object) -> str:
    if isinstance(value, bytes):
        return base64.b64encode(value).decode("ascii")
    raise TypeError(f"can't encode {type(value).__name__}")


def _load(line: str) -> dict:
    try:
        data = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ProtocolError(f"not JSON: {line.strip()[:200]}") from exc
    if not isinstance(data, dict) or "type" not in data:
        raise ProtocolError(f"no message type: {line.strip()[:200]}")
    return data
