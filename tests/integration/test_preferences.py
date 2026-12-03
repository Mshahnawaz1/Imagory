"""Interface preferences in ui.json: location, defaults, round trip and broken files."""

import json
import logging
import sys

from imagory import paths, preferences
from imagory.preferences import Prefs


def test_location_inside_imagory_library(library):
    assert paths.ui_prefs_path() == library.resolve() / "ui.json"


def test_location_next_to_config_json(monkeypatch, tmp_path):
    monkeypatch.delenv("IMAGORY_LIBRARY")
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert paths.ui_prefs_path() == tmp_path / "xdg" / "imagory" / "ui.json"
    assert paths.ui_prefs_path().parent == paths.config_path().parent


def test_missing_file_gives_defaults_silently(caplog):
    with caplog.at_level(logging.WARNING):
        prefs = preferences.load()
    assert prefs == Prefs(
        theme="system",
        font="Source Sans 3",
        sidebar_collapsed=False,
        thumb_size=160,
        info_open=False,
        people_hint_dismissed=False,
    )
    assert caplog.records == []
    assert not paths.ui_prefs_path().exists()  # loading writes nothing


def test_round_trip(library):
    prefs = Prefs(
        theme="dark",
        font="Inter",
        sidebar_collapsed=True,
        thumb_size=240,
        info_open=True,
        people_hint_dismissed=True,
    )
    preferences.save(prefs)
    assert preferences.load() == prefs
    assert [p.name for p in library.iterdir()] == ["ui.json"]  # no temporary file left


def test_broken_file_gives_defaults_with_a_warning(caplog):
    path = paths.ui_prefs_path()
    path.parent.mkdir(parents=True)
    for content in (b"{not json", b"[1, 2]", b"\xff\xfe\x00"):
        path.write_bytes(content)
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            assert preferences.load() == Prefs()
        assert len(caplog.records) == 1


def test_wrong_types_fall_back_per_key_and_unknown_keys_are_ignored(caplog):
    path = paths.ui_prefs_path()
    path.parent.mkdir(parents=True)
    data = {
        "theme": "light",
        "font": 12,
        "sidebar_collapsed": "yes",
        "thumb_size": True,  # a bool is not a size
        "info_open": True,
        "unknown": "ignored",
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        prefs = preferences.load()
    assert prefs == Prefs(theme="light", info_open=True)
    assert {r.args[0] for r in caplog.records} == {"font", "sidebar_collapsed", "thumb_size"}
