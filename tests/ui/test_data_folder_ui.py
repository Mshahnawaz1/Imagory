"""First-run and missing-folder dialogs and the startup flow (offscreen Qt)."""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from imagory import app as app_module  # noqa: E402
from imagory import data_folder, paths  # noqa: E402
from imagory.ui import data_folder_dialog as dlg  # noqa: E402

pytestmark = pytest.mark.usefixtures("qapp")


@pytest.fixture
def no_env(monkeypatch, tmp_path):
    monkeypatch.delenv("IMAGORY_LIBRARY")
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    return tmp_path


def test_first_run_dialog_default_and_validation(qtbot, tmp_path):
    d = dlg.FirstRunDialog(suggestion=tmp_path / "Imagory")
    qtbot.addWidget(d)
    assert d.folder == tmp_path / "Imagory" and d.continue_button.isEnabled()
    d.set_choice(Path(tmp_path.anchor))
    assert d.folder is None and not d.continue_button.isEnabled()
    (tmp_path / "pics").mkdir()
    (tmp_path / "pics" / "a.jpg").write_bytes(b"x")
    d.set_choice(tmp_path / "pics")
    assert d.folder == tmp_path / "pics" / "Imagory"
    assert "subfolder" in d.message.text()


def test_first_run_dialog_adopts_existing_library(qtbot, tmp_path):
    (tmp_path / "imagory.db").write_bytes(b"")
    d = dlg.FirstRunDialog(suggestion=tmp_path)
    qtbot.addWidget(d)
    assert d.folder == tmp_path and "existing Imagory library" in d.message.text()


def test_first_run_dialog_tones_a_refused_folder(qtbot, tmp_path):
    d = dlg.FirstRunDialog(suggestion=tmp_path / "Imagory")
    qtbot.addWidget(d)
    assert d.message.property("tone") != "error"
    d.set_choice(Path(tmp_path.anchor))
    assert d.message.property("tone") == "error"


def test_missing_folder_dialog_enter_retries(qtbot, tmp_path):
    d = dlg.MissingFolderDialog(tmp_path / "gone")
    qtbot.addWidget(d)
    d.show()
    assert d.focusWidget().text() == "Retry"
    QTest.keyClick(d.focusWidget(), Qt.Key.Key_Return)
    assert d.choice == "retry"


def test_startup_first_run_saves_choice(no_env, monkeypatch):
    chosen = no_env / "mine"

    def fake_exec(self):
        self.set_choice(chosen)
        return 1

    monkeypatch.setattr(dlg.FirstRunDialog, "exec", fake_exec)
    assert app_module.ensure_data_folder() is True
    assert paths.read_configured_folder() == chosen
    assert (chosen / "thumbs").is_dir()
    # next launch: ready, no dialog
    monkeypatch.setattr(dlg.FirstRunDialog, "exec", lambda self: pytest.fail("asked again"))
    assert app_module.ensure_data_folder() is True


def test_startup_quit_on_first_run_writes_nothing(no_env, monkeypatch):
    monkeypatch.setattr(dlg.FirstRunDialog, "exec", lambda self: 0)
    assert app_module.ensure_data_folder() is False
    assert not paths.config_path().exists()


def test_startup_missing_folder_flow(no_env, monkeypatch):
    gone = no_env / "unplugged"
    paths.write_configured_folder(gone)
    answers = iter(["retry", "choose"])

    def missing_exec(self):
        self.choice = next(answers)

    new = no_env / "new"
    monkeypatch.setattr(dlg.MissingFolderDialog, "exec", missing_exec)

    def first_exec(self):
        self.set_choice(new)
        return 1

    monkeypatch.setattr(dlg.FirstRunDialog, "exec", first_exec)
    assert app_module.ensure_data_folder() is True
    assert not gone.exists()
    assert paths.read_configured_folder() == new


def test_startup_missing_folder_quit_keeps_pointer(no_env, monkeypatch):
    gone = no_env / "unplugged"
    paths.write_configured_folder(gone)
    monkeypatch.setattr(dlg.MissingFolderDialog, "exec", lambda self: None)  # choice stays quit
    assert app_module.ensure_data_folder() is False
    assert paths.read_configured_folder() == gone and not gone.exists()


def test_env_override_never_asks(library, monkeypatch):
    monkeypatch.setattr(dlg.FirstRunDialog, "exec", lambda self: pytest.fail("asked"))
    assert app_module.ensure_data_folder() is True
    assert data_folder.resolve_startup().folder == library.resolve()
