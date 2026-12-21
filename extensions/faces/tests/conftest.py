import socket
from importlib.util import find_spec

import pytest

# These import NumPy at the top; it is only there after uv run --all-packages.
if find_spec("numpy") is None:
    collect_ignore = [
        "test_cluster.py",
        "test_detect.py",
        "test_helper.py",
        "test_images_and_alignment.py",
    ]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """The helper never uses the network; fail loudly if a test process tries."""

    def refuse(*args, **kwargs):
        raise AssertionError("network access is not allowed")

    monkeypatch.setattr(socket, "socket", refuse)
