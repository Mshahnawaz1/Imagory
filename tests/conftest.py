from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def library(tmp_path, monkeypatch):
    """Every test gets its own library folder and app-data folder, so neither the real library
    nor the real ``config.json`` is ever touched."""
    lib = tmp_path / "library"
    monkeypatch.setenv("IMAGORY_LIBRARY", str(lib))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    return lib
