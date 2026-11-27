"""Messages between the app and the faces helper: one line of UTF-8 JSON each.

Standard library only, so the helper program can bundle this same file.
"""

from __future__ import annotations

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


Request = Hello | Bye
Reply = HelloReply

_TYPE_NAMES = {Hello: "hello", Bye: "bye", HelloReply: "hello"}


def encode(message: Request | Reply) -> str:
    """Return the message as one JSON line, ending in a newline."""
    data = {"type": _TYPE_NAMES[type(message)], **asdict(message)}
    return json.dumps(data, separators=(",", ":")) + "\n"


def decode_request(line: str) -> Request:
    """Read a message the app sent (used by the helper)."""
    data = _load(line)
    try:
        match data.pop("type"):
            case "hello":
                return Hello(protocol=int(data["protocol"]))
            case "bye":
                return Bye()
    except (KeyError, TypeError, ValueError) as exc:
        raise ProtocolError(f"bad request: {line.strip()[:200]}") from exc
    raise ProtocolError(f"unknown request: {line.strip()[:200]}")


def decode_reply(line: str) -> Reply:
    """Read a message the helper sent (used by the app)."""
    data = _load(line)
    try:
        if data.pop("type") == "hello":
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


def _load(line: str) -> dict:
    try:
        data = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ProtocolError(f"not JSON: {line.strip()[:200]}") from exc
    if not isinstance(data, dict) or "type" not in data:
        raise ProtocolError(f"no message type: {line.strip()[:200]}")
    return data
