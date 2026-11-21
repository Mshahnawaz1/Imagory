import json
import sys
from pathlib import Path

from imagory import data_folder, paths, sources
from imagory.cleanup import checks


def _fake_config(monkeypatch, tmp_path):
    monkeypatch.delenv("IMAGORY_LIBRARY")
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    return tmp_path / "xdg" / "imagory" / "config.json"


def test_first_run_without_config(monkeypatch, tmp_path):
    _fake_config(monkeypatch, tmp_path)
    assert data_folder.resolve_startup() == data_folder.Startup("first_run")


def test_env_override_is_ready_and_ignores_config(library):
    paths.write_configured_folder(library.parent / "elsewhere")
    state = data_folder.resolve_startup()
    assert state == data_folder.Startup("ready", library.resolve())


def test_set_data_folder_writes_pointer_and_creates_folders(monkeypatch, tmp_path):
    config = _fake_config(monkeypatch, tmp_path)
    root = data_folder.set_data_folder(tmp_path / "mine")
    assert json.loads(config.read_text())["data_folder"] == str(root)
    assert (root / "thumbs").is_dir() and (root / "logs").is_dir()
    assert data_folder.resolve_startup() == data_folder.Startup("ready", root)
    assert paths.library_dir() == root
    assert [p.name for p in config.parent.iterdir()] == ["config.json"]  # no data in app data


def test_missing_folder_is_reported_not_created(monkeypatch, tmp_path):
    config = _fake_config(monkeypatch, tmp_path)
    paths.write_configured_folder(tmp_path / "unplugged")
    assert data_folder.resolve_startup() == data_folder.Startup("missing", tmp_path / "unplugged")
    assert not (tmp_path / "unplugged").exists()
    assert config.exists()


def test_corrupt_config_counts_as_first_run(monkeypatch, tmp_path):
    config = _fake_config(monkeypatch, tmp_path)
    config.parent.mkdir(parents=True)
    config.write_text("{not json")
    assert data_folder.resolve_startup().state == "first_run"


def test_resolve_choice(tmp_path):
    new, empty, library, other = (tmp_path / n for n in ("new", "empty", "lib", "other"))
    empty.mkdir()
    library.mkdir()
    (library / "imagory.db").write_bytes(b"")
    other.mkdir()
    (other / "holiday.jpg").write_bytes(b"x")
    assert data_folder.resolve_choice(new) == new
    assert data_folder.resolve_choice(empty) == empty
    assert data_folder.resolve_choice(library) == library
    assert data_folder.resolve_choice(other) == other / "Imagory"


def test_check_refuses_root_overlap_and_file(tmp_path):
    photos = tmp_path / "photos"
    photos.mkdir()
    f = tmp_path / "f.txt"
    f.write_text("x")
    assert data_folder.check_data_folder(Path(tmp_path.anchor)).error
    assert data_folder.check_data_folder(photos / "Imagory", [photos]).error
    assert data_folder.check_data_folder(tmp_path, [photos]).error  # contains a source
    assert data_folder.check_data_folder(f).error
    assert data_folder.check_data_folder(tmp_path / "ok", [photos]) == sources.FolderCheck()


def test_check_warns_for_cloud_folder(tmp_path):
    check = data_folder.check_data_folder(tmp_path / "Dropbox" / "Imagory")
    assert check.error is None and "cloud" in check.warning


def test_source_check_exempts_only_cleanup_outputs(tmp_path):
    lib = tmp_path / "lib"
    out = paths.cleanup_outputs_dir(lib) / "takeout"
    assert sources.check_folder(out, [], lib).error
    assert sources.check_folder(out, [], lib, cleanup_output=True).error is None
    assert sources.check_folder(paths.cleanup_outputs_dir(lib), [], lib, cleanup_output=True).error
    assert sources.check_folder(lib / "thumbs", [], lib, cleanup_output=True).error


def test_cleanup_folder_check_allows_output_under_data_folder(tmp_path):
    lib, inp = tmp_path / "lib", tmp_path / "Takeout"
    inp.mkdir()
    ok = checks.check_folders_for([], lib, inp, paths.cleanup_outputs_dir(lib) / "t")
    assert ok.mode == "new"
    for bad in (lib, lib / "thumbs", paths.cleanup_outputs_dir(lib)):
        assert checks.check_folders_for([], lib, inp, bad).mode == "refused"
    inside = lib / "Takeout"
    inside.mkdir(parents=True)
    assert checks.check_folders_for([], lib, inside, tmp_path / "o").mode == "refused"


def test_suggest_output_names(tmp_path):
    lib, inp = tmp_path / "lib", tmp_path / "Takeout"
    inp.mkdir()
    first = checks.suggest_output(lib, inp)
    assert first == paths.cleanup_outputs_dir(lib) / "Takeout"
    first.mkdir(parents=True)
    (first / "other.txt").write_text("x")
    assert checks.suggest_output(lib, inp) == paths.cleanup_outputs_dir(lib) / "Takeout-2"
    assert not (paths.cleanup_outputs_dir(lib) / "Takeout-2").exists()
