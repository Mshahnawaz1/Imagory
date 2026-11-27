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
