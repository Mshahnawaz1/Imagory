import subprocess
import sys
import tomllib
from pathlib import Path

import numpy as np
import pytest
from imagory_faces import models

from imagory.faces import client, protocol

HELPER_FOLDER = Path(__file__).resolve().parents[1]
COMMAND = [sys.executable, "-m", "imagory_faces"]


@pytest.fixture(autouse=True)
def helper_importable(monkeypatch):
    """The helper is a separate workspace package, so the subprocess needs its folder."""
    monkeypatch.setenv("PYTHONPATH", str(HELPER_FOLDER))


def run_helper(text: str) -> subprocess.CompletedProcess:
    return subprocess.run(COMMAND, input=text, capture_output=True, text=True, timeout=30)


def test_hello_round_trip():
    reply = client.hello(COMMAND)
    assert reply.helper_version
    assert protocol.supports(reply)
    assert reply.models == models.available_models()
    assert reply.threads >= 1


def test_exits_cleanly_at_end_of_input():
    result = run_helper("")
    assert result.returncode == 0
    assert result.stdout == ""


def test_exits_on_bye_without_reading_further():
    result = run_helper(protocol.encode(protocol.Bye()) + protocol.encode(protocol.Hello(1)))
    assert result.returncode == 0
    assert result.stdout == ""


def test_unknown_message_is_logged_and_skipped():
    result = run_helper('{"type":"nonsense"}\nnot json\n' + protocol.encode(protocol.Hello(1)))
    assert result.returncode == 0
    assert protocol.decode_reply(result.stdout.splitlines()[0]).helper_version
    assert result.stderr.count("skipped message") == 2


def test_hello_version_matches_pyproject():
    project = tomllib.loads((HELPER_FOLDER / "pyproject.toml").read_text())["project"]
    assert client.hello(COMMAND).helper_version == project["version"]


def test_threads_option_overrides_the_default():
    assert client.hello(COMMAND + ["--threads", "3"]).threads == 3
    assert client.hello(COMMAND + ["--threads", "0"]).threads == 1


def ask(helper: client.Helper, header, faces) -> protocol.Reply:
    helper.send(header)
    for message in protocol.chunks(header.request_id, faces):
        helper.send(message)
    return helper.receive()


@pytest.fixture
def helper(tmp_path):
    started = client.Helper(COMMAND, tmp_path / "helper.log")
    yield started
    started.close()


def identity_faces() -> list[protocol.FaceVector]:
    """Two tight identities of five faces each (ids 1-5 and 11-15); face 1 is a reference."""
    rng = np.random.default_rng(3)
    faces = []
    for identity in range(2):
        centre = rng.standard_normal(16)
        centre /= np.linalg.norm(centre)
        for i in range(5):
            vector = centre + rng.standard_normal(16) * 0.05
            vector /= np.linalg.norm(vector)
            person = 9 if identity == 0 and i == 0 else None
            faces.append(
                protocol.FaceVector(
                    identity * 10 + i + 1, vector.astype("<f2").tobytes(), person_id=person
                )
            )
    return faces


def test_cluster_round_trip_over_the_protocol(helper):
    reply = ask(helper, protocol.Cluster(4, "m", 0.42, 0.45, True), identity_faces())
    assert reply == protocol.Clustered(
        4,
        joins=((2, 9), (3, 9), (4, 9), (5, 9)),
        groups=((11, 0), (12, 0), (13, 0), (14, 0), (15, 0)),
    )


def test_similar_round_trip_then_another_request_on_the_same_helper(helper):
    reply = ask(helper, protocol.Similar(5, "m", 0.9), identity_faces())
    assert isinstance(reply, protocol.Ranked)
    assert {face_id for face_id, _ in reply.matches} == {2, 3, 4, 5}
    again = ask(helper, protocol.Cluster(6, "m", 0.42, 0.45, False), [])
    assert again == protocol.Clustered(6, (), ())


def test_a_message_for_another_request_drops_the_request():
    result = run_helper(
        protocol.encode(protocol.Cluster(1, "m", 0.42, 0.45, True))
        + protocol.encode(protocol.FaceChunk(2, ()))
        + protocol.encode(protocol.FacesEnd(1))
        + protocol.encode(protocol.Hello(1))
    )
    assert result.returncode == 0
    assert result.stderr.count("dropped a request") == 2
    replies = result.stdout.splitlines()
    assert len(replies) == 1 and protocol.decode_reply(replies[0]).helper_version
