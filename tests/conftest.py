from __future__ import annotations

import time

import pytest
from pytestqt.exceptions import TimeoutError as WaitTimeout
from pytestqt.qtbot import QtBot

_wait_until = QtBot.waitUntil


def _steady_wait_until(self, callback, *, timeout=5000):
    """pytest-qt times ``waitUntil`` by the wall clock, which steps forward by seconds when WSL2
    syncs it, so a wait could give up after a few milliseconds. Only a timeout that the monotonic
    clock agrees with counts."""
    end = time.monotonic() + timeout / 1000
    while True:
        try:
            return _wait_until(self, callback, timeout=timeout)
        except WaitTimeout:
            if time.monotonic() >= end:
                raise


QtBot.waitUntil = _steady_wait_until


@pytest.fixture(autouse=True)
def library(tmp_path, monkeypatch):
    """Every test gets its own library folder and app-data folder, so neither the real library
    nor the real ``config.json`` is ever touched."""
    lib = tmp_path / "library"
    monkeypatch.setenv("IMAGORY_LIBRARY", str(lib))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    return lib
