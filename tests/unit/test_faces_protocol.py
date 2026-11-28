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


VECTORS = (
    protocol.FaceVector(1, bytes(range(256)), person_id=5),
    protocol.FaceVector(2, bytes(256), group_id=9, rejected=(5, 6)),
    protocol.FaceVector(3, b"\x01\x02"),
)


@pytest.mark.parametrize(
    "message",
    [
        protocol.Cluster(3, "m", group=0.42, join=0.45, regroup=True),
        protocol.Similar(4, "m", min_score=0.33),
        protocol.FaceChunk(3, VECTORS),
        protocol.FacesEnd(3),
    ],
)
def test_grouping_requests_round_trip(message):
    assert protocol.decode_request(protocol.encode(message)) == message


@pytest.mark.parametrize(
    "message",
    [
        protocol.Clustered(3, joins=((1, 5), (2, 6)), groups=((3, 0), (4, 0))),
        protocol.Clustered(3, joins=(), groups=()),
        protocol.Ranked(4, matches=((7, 0.41), (8, 0.35))),
    ],
)
def test_grouping_replies_round_trip(message):
    assert protocol.decode_reply(protocol.encode(message)) == message


def test_chunks_split_faces_and_end():
    faces = [protocol.FaceVector(i, b"\x00\x00") for i in range(protocol.CHUNK_FACES * 2 + 1)]
    messages = list(protocol.chunks(8, faces))
    assert [len(m.faces) for m in messages[:-1]] == [protocol.CHUNK_FACES] * 2 + [1]
    assert messages[-1] == protocol.FacesEnd(8)
    assert [f for m in messages[:-1] for f in m.faces] == faces
    assert list(protocol.chunks(8, [])) == [protocol.FacesEnd(8)]


@pytest.mark.parametrize(
    "line",
    [
        '{"type": "cluster", "request_id": 1, "model_id": "m", "group": 0.4}',
        '{"type": "faces", "request_id": 1, "faces": [{"face_id": 1}]}',
        '{"type": "faces", "request_id": 1, "faces": [{"face_id": 1, "embedding": "!"}]}',
        '{"type": "end"}',
    ],
)
def test_bad_grouping_requests_raise_protocol_error(line):
    with pytest.raises(ProtocolError):
        protocol.decode_request(line)


def test_bad_clustered_raises_protocol_error():
    with pytest.raises(ProtocolError):
        protocol.decode_reply(
            '{"type": "clustered", "request_id": 1, "joins": [[1]], "groups": []}'
        )
