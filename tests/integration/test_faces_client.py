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


def test_helper_shakes_hands_and_closes(tmp_path):
    helper = client.Helper(command(), tmp_path / "helper.log")
    assert helper.info.models == (FAKE_MODEL,)
    helper.close()
    assert helper._process.returncode == 0


def test_helper_explains_a_broken_helper_and_stops_it(tmp_path):
    with pytest.raises(HelperError, match="Download the version"):
        client.Helper(command("old"), tmp_path / "helper.log")


def test_receive_after_the_helper_stops_raises(tmp_path):
    helper = client.Helper(command(), tmp_path / "helper.log")
    helper.kill()
    with pytest.raises(HelperError, match="stopped without answering"):
        helper.receive()
