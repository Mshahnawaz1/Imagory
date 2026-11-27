import pytest

from imagory.faces import client
from imagory.faces.client import HelperError
from tests.fake_faces_helper import FAKE_MODEL, command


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
