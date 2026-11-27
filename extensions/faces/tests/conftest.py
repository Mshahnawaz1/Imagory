import socket

import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """The helper never uses the network; fail loudly if a test process tries."""

    def refuse(*args, **kwargs):
        raise AssertionError("network access is not allowed")

    monkeypatch.setattr(socket, "socket", refuse)
