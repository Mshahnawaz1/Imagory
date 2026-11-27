import json

import pytest

from imagory.faces import protocol
from imagory.faces.protocol import Bye, Hello, HelloReply, ModelInfo, ProtocolError

REPLY = HelloReply("1.2.3", 1, 2, (ModelInfo("m", 128, "MIT"),), threads=4)


def test_messages_round_trip_as_single_lines():
    for message, decode in (
        (Hello(1), protocol.decode_request),
        (Bye(), protocol.decode_request),
        (REPLY, protocol.decode_reply),
    ):
        line = protocol.encode(message)
        assert line.endswith("\n") and line.count("\n") == 1
        assert decode(line) == message


@pytest.mark.parametrize(
    "line",
    [
        "",
        "not json",
        "[1]",
        '{"no": "type"}',
        '{"type": "nope"}',
        '{"type": "hello"}',
        '{"type": "hello", "protocol": "x"}',
    ],
)
def test_bad_requests_raise_protocol_error(line):
    with pytest.raises(ProtocolError):
        protocol.decode_request(line)


def test_bad_reply_raises_protocol_error():
    with pytest.raises(ProtocolError):
        protocol.decode_reply('{"type": "hello", "helper_version": "1"}')


def test_supports_checks_the_range():
    assert protocol.supports(REPLY, 1) and protocol.supports(REPLY, 2)
    assert not protocol.supports(REPLY, 3)


DETECT = protocol.Detect(
    batch_id=7,
    model_id="m",
    max_edge=1024,
    crops_dir="/data/thumbs/faces",
    items=(protocol.DetectItem(1, "/photos/a b.jpg", "ab" * 16),),
)
FACE = protocol.Face(
    box=(0.1, 0.2, 0.3, 0.4),
    landmarks=tuple(i / 10 for i in range(10)),
    score=0.9,
    quality=0.5,
    embedding=bytes(range(256)),
)
DETECTED = protocol.Detected(
    batch_id=7,
    items=(protocol.DetectedItem(1, (FACE,)), protocol.DetectedItem(2, (), error="unreadable")),
)


def test_detect_messages_round_trip():
    assert protocol.decode_request(protocol.encode(DETECT)) == DETECT
    assert protocol.decode_reply(protocol.encode(DETECTED)) == DETECTED


@pytest.mark.parametrize(
    "change",
    [{"box": [0.1, 0.2, 0.3]}, {"landmarks": [0.0] * 9}, {"embedding": "not base64!"}],
)
def test_bad_face_raises_protocol_error(change):
    data = json.loads(protocol.encode(DETECTED))
    data["items"][0]["faces"][0].update(change)
    with pytest.raises(ProtocolError):
        protocol.decode_reply(json.dumps(data))
