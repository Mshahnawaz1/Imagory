"""Messages between the app and the faces helper: one line of UTF-8 JSON each.

Standard library only, so the helper program can bundle this same file.
"""

from __future__ import annotations

import base64
import json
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


Request = Hello | Detect | Bye
Reply = HelloReply | Detected

_TYPE_NAMES = {
    Hello: "hello",
    Detect: "detect",
    Bye: "bye",
    HelloReply: "hello",
    Detected: "detected",
}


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
