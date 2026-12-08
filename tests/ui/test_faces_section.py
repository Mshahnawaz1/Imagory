"""The Face recognition section of Settings: each state and flow, extension functions faked."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from imagory import db, paths  # noqa: E402
from imagory.faces import extension  # noqa: E402
from imagory.ui import faces_section, faces_thread  # noqa: E402
from imagory.ui import main_window as mw  # noqa: E402

pytestmark = pytest.mark.usefixtures("qapp")

YES, NO = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
MODEL = extension.ModelEntry("m", "YuNet + SFace", 128, "fast", "MIT, Apache-2.0", (), {})
MANIFEST = extension.Manifest("imagory-faces", "0.1.0", 1, 1, "linux-x86_64", "h/h", (MODEL,), {})
INFO = extension.ArchiveInfo(MANIFEST, "ab" * 32, 85_000_000)


class FakeExtension:
    """What the fake extension functions see and record."""

    def __init__(self, folder):
        self.installed = None
        self.entry_exists = True
        self.changed: list[str] = []
        self.inspect_error: str | None = None
        self.install_error: str | None = None
        self.calls: list[str] = []
        self.answer = YES
        self.asked: list[str] = []
        self.target = extension.Installed(MANIFEST, folder / "0.1.0")

    def inspect_archive(self, archive):
        if self.inspect_error:
            raise extension.ExtensionError(self.inspect_error)
        return INFO

    def install(self, archive, root):
        if self.install_error:
            raise extension.ExtensionError(self.install_error)
        self.calls.append("install")
        self.installed = self.target
        return self.target

    def uninstall(self, root):
        self.calls.append("uninstall")
        self.installed = None


@pytest.fixture
def fake(monkeypatch, tmp_path):
    f = FakeExtension(tmp_path)
    monkeypatch.setattr(extension, "current_platform", lambda: "linux-x86_64")
    monkeypatch.setattr(extension, "installed", lambda root: f.installed)
    monkeypatch.setattr(extension, "entry_exists", lambda inst: f.entry_exists)
    monkeypatch.setattr(extension, "verify", lambda inst: f.changed)
    monkeypatch.setattr(extension, "inspect_archive", f.inspect_archive)
    monkeypatch.setattr(extension, "install", f.install)
    monkeypatch.setattr(extension, "uninstall", f.uninstall)

    def question(parent, title, text):
        f.asked.append(text)
        return f.answer

    monkeypatch.setattr(QMessageBox, "question", question)

    def destructive(parent, title, text, action):
        f.asked.append(f"{title}\n\n{text}")
        return f.answer == YES

    monkeypatch.setattr(faces_section, "confirm_destructive", destructive)
    monkeypatch.setattr(
        faces_section.QFileDialog, "getOpenFileName", lambda *a, **k: (str(tmp_path / "x.zip"), "")
    )
    return f


@pytest.fixture
def window(qtbot):
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    win = mw.MainWindow(root, conn)
    qtbot.addWidget(win)
    yield win
    win.close()
    conn.close()


@pytest.fixture
def dialog(qtbot, window, fake):
    for label in ("Phone", "Camera"):
        db.create_source(window.conn, f"/x/{label}", label, "plain")
    d = faces_section.FacesSection(window.library_root, window.faces)
    qtbot.addWidget(d)
    d.show()
    return d


def idle(qtbot, d):
    qtbot.waitUntil(lambda: not d.busy)


def test_not_installed_explains_and_offers_install(dialog):
    assert "this computer only" in dialog.intro.text() and "90 MB" in dialog.intro.text()
    assert dialog.download_button.isVisible() and dialog.install_button.isVisible()
    assert not dialog.verify_button.isVisible() and not dialog.uninstall_button.isVisible()


def test_unsupported_platform_cannot_install(dialog, monkeypatch):
    monkeypatch.setattr(extension, "current_platform", lambda: None)
    dialog.refresh()
    assert faces_section.UNSUPPORTED in dialog.details.text()
    assert not dialog.install_button.isEnabled()


def test_download_page_opens_only_the_release_url(dialog, monkeypatch):
    opened = []
    monkeypatch.setattr(faces_section.QDesktopServices, "openUrl", opened.append)
    dialog.download_button.click()
    assert [u.toString() for u in opened] == [extension.DOWNLOAD_PAGE]


def test_install_confirms_with_details_then_installs(qtbot, dialog, fake):
    dialog.install_button.click()
    qtbot.waitUntil(lambda: fake.calls == ["install"])
    idle(qtbot, dialog)
    for part in ("0.1.0", "YuNet + SFace", "MIT, Apache-2.0", "81.1 MB", "ab" * 32, "official"):
        assert part in fake.asked[0]
    assert dialog.verify_button.isVisible()
    assert "Installed: version 0.1.0" in dialog.details.text()
    assert dialog.status.text() == "Face recognition extension installed."


def test_declined_confirmation_installs_nothing(qtbot, dialog, fake):
    fake.answer = NO
    dialog.install_button.click()
    qtbot.waitUntil(lambda: bool(fake.asked))
    idle(qtbot, dialog)
    assert fake.calls == [] and dialog.install_button.isVisible()


def test_inspect_error_is_shown_as_is(qtbot, dialog, fake):
    fake.inspect_error = "This archive is for Windows."
    dialog.install_button.click()
    qtbot.waitUntil(lambda: dialog.error.text() != "")
    assert dialog.error.text() == "This archive is for Windows."
    assert dialog.error.isVisible() and not dialog.status.isVisible()
    assert fake.asked == []


def test_install_error_is_shown_and_state_stays(qtbot, dialog, fake):
    fake.install_error = "The helper did not start."
    dialog.install_button.click()
    qtbot.waitUntil(lambda: dialog.error.text() != "")
    idle(qtbot, dialog)
    assert dialog.error.text() == "The helper did not start."
    assert dialog.install_button.isVisible() and not dialog.uninstall_button.isVisible()


def test_busy_disables_buttons(qtbot, dialog):
    dialog._start(lambda: None, "Working…", lambda _result: None)
    assert dialog.busy and not dialog.install_button.isEnabled()
    dialog.wait_for_job()
    idle(qtbot, dialog)
    assert dialog.install_button.isEnabled()


def test_verify_ok_then_changed_files(qtbot, dialog, fake):
    fake.installed = fake.target
    dialog.refresh()
    assert not dialog.download_button.isVisible() and dialog.uninstall_button.isVisible()
    dialog.verify_button.click()
    idle(qtbot, dialog)
    assert "Verified" in dialog.status.text()
    fake.changed = ["h/h", "LICENSES/a.txt"]
    dialog.verify_button.click()
    idle(qtbot, dialog)
    assert "h/h\nLICENSES/a.txt" in dialog.error.text()


def test_entry_missing_offers_install_again(dialog, fake):
    fake.installed, fake.entry_exists = fake.target, False
    dialog.refresh()
    assert "missing" in dialog.details.text()
    assert dialog.install_button.isVisible() and "again" in dialog.install_button.text()
    assert not dialog.verify_button.isVisible() and dialog.uninstall_button.isVisible()


def test_uninstall_confirms_and_says_data_stays(qtbot, dialog, fake):
    fake.installed = fake.target
    dialog.refresh()
    dialog.uninstall_button.click()
    qtbot.waitUntil(lambda: fake.calls == ["uninstall"])
    idle(qtbot, dialog)
    assert "Face data and names stay" in fake.asked[0]
    assert dialog.install_button.isVisible() and not dialog.uninstall_button.isVisible()


def test_declined_uninstall_changes_nothing(dialog, fake):
    fake.installed, fake.answer = fake.target, NO
    dialog.refresh()
    dialog.uninstall_button.click()
    assert fake.calls == [] and not dialog.busy


def test_settings_card_holds_the_section(window, fake):
    page = window.settings_page
    assert window.faces.section.parentWidget() is page.faces_card
    assert window.faces.section.library_root == window.library_root
    assert window.faces.section.faces is window.faces


def test_activity_summary_goes_to_the_face_recognition_card(window, fake):
    window.faces.show_section()
    assert window.pages.currentIndex() == mw.PAGE_SETTINGS


def test_re_group_is_offered_once_a_first_run_is_done(qtbot, dialog, fake, window):
    fake.installed = fake.target
    dialog.refresh()
    idle(qtbot, dialog)
    assert dialog.find_button.isVisible()
    assert not dialog.regroup_button.isVisible() and not dialog.regroup_note.isVisible()

    db.set_setting(window.conn, faces_thread.FIRST_RUN_DONE, "1")
    dialog.refresh()
    assert dialog.regroup_button.isVisible() and dialog.regroup_button.isEnabled()
    assert dialog.regroup_note.text() == faces_section.REGROUP_NOTE

    window.cleanup.thread = object()  # as if a cleanup were running
    try:
        dialog.refresh()
        assert not dialog.regroup_button.isEnabled()
    finally:
        window.cleanup.thread = None

    fake.installed = None  # uninstalled: nothing to re-group with
    dialog.refresh()
    assert not dialog.regroup_button.isVisible()


def test_re_group_starts_a_run_that_re_groups(qtbot, dialog, fake, window, monkeypatch):
    fake.installed = fake.target
    db.set_setting(window.conn, faces_thread.FIRST_RUN_DONE, "1")
    dialog.refresh()
    idle(qtbot, dialog)
    started = []
    monkeypatch.setattr(window.faces, "start", lambda *a, **kw: started.append((a, kw)))
    dialog.regroup_button.click()
    assert started == [((), {"regroup": True})]


def test_find_faces_runs_on_the_picked_source(qtbot, dialog, fake, window, monkeypatch):
    fake.installed = fake.target
    dialog.refresh()
    dialog._load_counts()
    idle(qtbot, dialog)
    assert [dialog.source_box.itemText(i) for i in range(dialog.source_box.count())] == [
        "Phone — No photos to scan",
        "Camera — No photos to scan",
    ]
    started = []
    monkeypatch.setattr(window.faces, "start", lambda *a, **kw: started.append(a))
    dialog.source_box.setCurrentIndex(1)
    idle(qtbot, dialog)
    dialog.find_button.click()
    camera = dialog.source_box.itemData(1)
    assert started == [(camera,)] and dialog.source_id == camera
    dialog.refresh()  # the pick survives a refresh
    assert dialog.source_id == camera


def test_no_button_looks_highlighted_by_default(dialog):
    from PySide6.QtWidgets import QPushButton

    assert not any(b.autoDefault() or b.isDefault() for b in dialog.findChildren(QPushButton))
