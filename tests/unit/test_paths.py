import sys
from pathlib import Path
from types import SimpleNamespace

from imagory import paths


def test_windows_file_stamp_matches_path_and_handle(monkeypatch):
    monkeypatch.setattr(paths, "os", SimpleNamespace(name="nt"))
    shared = dict(st_dev=1, st_ino=2, st_size=64, st_mtime_ns=15, st_birthtime_ns=10)
    by_path = SimpleNamespace(**shared, st_ctime_ns=10)
    by_handle = SimpleNamespace(**shared, st_ctime_ns=20)

    assert paths.file_stamp(by_path) == paths.file_stamp(by_handle) == (1, 2, 64, 15, 10)
    by_handle.st_mtime_ns += 1
    assert paths.file_stamp(by_path) != paths.file_stamp(by_handle)


def test_env_override(library):
    assert paths.library_dir() == library.resolve()


def test_ensure_creates_subfolders(library):
    root = paths.ensure_library_dir()
    assert (root / "thumbs").is_dir()
    assert (root / "logs").is_dir()


def test_xdg_default(monkeypatch, tmp_path):
    monkeypatch.delenv("IMAGORY_LIBRARY")
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert paths.library_dir() == tmp_path / "xdg" / "imagory"


def test_windows_default(monkeypatch, tmp_path):
    monkeypatch.delenv("IMAGORY_LIBRARY")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert paths.library_dir() == tmp_path / "local" / "Imagory"


def test_resource_path_meipass(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert paths.resource_path("icons/a.png") == Path(tmp_path) / "icons/a.png"


def test_cleanup_path_helpers_exact_results(tmp_path):
    out = tmp_path / "out"
    assert paths.cleanup_dir(out) == out / ".imagory"
    assert paths.cleanup_db_path(out) == out / ".imagory" / "imagory.db"
    assert paths.cleanup_thumbs_dir(out) == out / ".imagory" / "thumbs"
    assert paths.cleanup_reports_dir(out) == out / ".imagory" / "reports"
    assert paths.metadata_json_path(out) == out / ".imagory" / "metadata.json"


def test_cleanup_path_helpers_create_nothing(tmp_path):
    out = tmp_path / "out"
    paths.cleanup_dir(out)
    paths.cleanup_db_path(out)
    paths.cleanup_thumbs_dir(out)
    paths.cleanup_reports_dir(out)
    paths.metadata_json_path(out)
    assert not out.exists()
