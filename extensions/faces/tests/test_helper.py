import subprocess
import sys
import tomllib
from pathlib import Path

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
