import hashlib
import io
import json
import shlex
import stat
import tarfile
import zipfile

import pytest

from imagory import paths
from imagory.faces import client, extension
from imagory.faces.extension import ExtensionError
from tests.fake_faces_helper import FAKE_VERSION, command
from tests.fs_snapshot import assert_unchanged, snapshot

# The test entry is a shell script that starts the fake helper.
pytestmark = pytest.mark.skipif(
    extension.current_platform() != "linux-x86_64", reason="needs Linux x86_64"
)

ENTRY = "imagory-faces/imagory-faces"
LICENCE = "LICENSES/fake.txt"


def helper_files(mode: str = "ok", version: str = FAKE_VERSION) -> dict[str, bytes]:
    """The entry script runs the fake helper, which reports ``version``."""
    script = f"#!/bin/sh\nFAKE_FACES_VERSION={version} exec " + shlex.join(command(mode)) + "\n"
    return {ENTRY: script.encode(), LICENCE: b"MIT licence\n"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_archive(
    folder, files=None, *, kind="zip", listed=None, extra=(), version=FAKE_VERSION, **changes
):
    """Write an extension archive into ``folder``. ``listed`` is what extension.json lists
    (default: ``files``); ``extra`` adds raw zip or tar members such as links. The default
    helper reports ``version``, so the archive installs."""
    files = helper_files(version=version) if files is None else files
    manifest = {
        "id": "imagory-faces",
        "version": version,
        "protocol": {"min": 1, "max": 1},
        "platform": "linux-x86_64",
        "entry": ENTRY,
        "models": [],
        "files": {path: sha256(data) for path, data in (listed or files).items()},
    } | changes
    members = {"extension.json": json.dumps(manifest).encode(), **files}
    folder.mkdir(exist_ok=True)
    path = folder / f"Imagory-Faces-{version}.{'zip' if kind == 'zip' else 'tar.gz'}"
    if kind == "zip":
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            for name, data in members.items():
                zf.writestr(name, data)
            for info in extra:
                zf.writestr(info, b"")
    else:
        with tarfile.open(path, "w:gz") as tar:
            for name, data in members.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            for info in extra:
                tar.addfile(info)
    return path


@pytest.fixture
def downloads(tmp_path):
    return tmp_path / "downloads"


def faces_children(library) -> list[str]:
    return sorted(p.name for p in (paths.extensions_dir(library) / "faces").iterdir())


@pytest.mark.parametrize("kind", ["zip", "tar"])
def test_inspect_archive_reports_and_writes_nothing(downloads, library, kind):
    archive = make_archive(downloads, kind=kind)
    before = snapshot(downloads)
    info = extension.inspect_archive(archive)
    assert info.manifest.version == FAKE_VERSION
    assert info.archive_sha256 == sha256(archive.read_bytes())
    assert not library.exists()
    assert_unchanged(downloads, before)
    folder = extension.install(archive, library).folder
    assert info.unpacked_size == sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())


@pytest.mark.parametrize("kind", ["zip", "tar"])
def test_install_unpacks_and_starts_the_helper(downloads, library, kind):
    archive = make_archive(downloads, kind=kind)
    before = snapshot(downloads)
    inst = extension.install(archive, library)
    assert inst.folder == library / "extensions" / "faces" / FAKE_VERSION
    assert extension.installed(library) == inst
    assert extension.entry_exists(inst)
    assert extension.verify(inst) == []
    assert (inst.folder / ENTRY).stat().st_mode & stat.S_IXUSR
    assert client.hello(extension.helper_command(inst)).helper_version == FAKE_VERSION
    assert faces_children(library) == [FAKE_VERSION]
    assert sorted(p.name for p in library.iterdir()) == ["extensions"]
    assert_unchanged(downloads, before)


def test_installed_is_none_without_an_install(library):
    assert extension.installed(library) is None


def test_upgrade_replaces_the_old_version(downloads, library):
    extension.install(make_archive(downloads), library)
    inst = extension.install(make_archive(downloads, version="0.2.0"), library)
    assert extension.installed(library) == inst
    assert faces_children(library) == ["0.2.0"]


def test_reinstalling_the_same_version_repairs_it(downloads, library):
    inst = extension.install(make_archive(downloads), library)
    (inst.folder / LICENCE).write_text("changed")
    extension.install(make_archive(downloads), library)
    assert extension.verify(inst) == []
    assert faces_children(library) == [FAKE_VERSION]


def test_install_refuses_a_helper_of_another_version(downloads, library):
    old = extension.install(make_archive(downloads), library)
    before = snapshot(old.folder)
    # The archive says 0.2.0, but its helper reports FAKE_VERSION.
    mismatched = make_archive(downloads, helper_files(), version="0.2.0")
    with pytest.raises(ExtensionError, match="reports version 0.0.0-fake but the extension file"):
        extension.install(mismatched, library)
    assert extension.installed(library) == old
    assert faces_children(library) == [FAKE_VERSION]
    assert_unchanged(old.folder, before)


def test_installed_skips_an_install_for_another_platform(library):
    folder = paths.extensions_dir(library) / "faces" / FAKE_VERSION
    folder.mkdir(parents=True)
    other = {
        "id": "imagory-faces",
        "version": FAKE_VERSION,
        "protocol": {"min": 1, "max": 1},
        "platform": "windows-x64",
        "entry": ENTRY + ".exe",
        "models": [],
        "files": {ENTRY + ".exe": sha256(b"x")},
    }
    (folder / extension.MANIFEST_NAME).write_text(json.dumps(other))
    assert extension.installed(library) is None


def test_failed_hello_keeps_the_old_version(downloads, library):
    old = extension.install(make_archive(downloads), library)
    before = snapshot(old.folder)
    broken = make_archive(downloads, helper_files("silent"), version="0.2.0")
    with pytest.raises(ExtensionError, match="was not installed"):
        extension.install(broken, library)
    assert extension.installed(library) == old
    assert faces_children(library) == [FAKE_VERSION]
    assert_unchanged(old.folder, before)


def tar_link(name: str, kind: bytes) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.linkname = "/etc/passwd"
    return info


def zip_symlink(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name)
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    return info


def files_with(path: str, data: bytes = b"x") -> dict[str, bytes]:
    return helper_files() | {path: data}


@pytest.mark.parametrize(
    ("build", "message"),
    [
        pytest.param(
            lambda d: make_archive(
                d,
                helper_files() | {ENTRY + ".exe": b"x"},
                platform="windows-x64",
                entry=ENTRY + ".exe",
            ),
            "is for windows-x64",
            id="wrong platform",
        ),
        pytest.param(
            lambda d: make_archive(d, protocol={"min": 2, "max": 3}),
            "speaks protocol 2 to 3",
            id="protocol",
        ),
        pytest.param(
            lambda d: make_archive(d, files_with("extra.txt"), listed=helper_files()),
            "extra.txt is not in its file list",
            id="unlisted file",
        ),
        pytest.param(
            lambda d: make_archive(d, listed=files_with("models/a.onnx")),
            "models/a.onnx is missing",
            id="missing file",
        ),
        pytest.param(
            lambda d: make_archive(d, listed=helper_files() | {LICENCE: b"other"}),
            "damaged",
            id="hash mismatch",
        ),
        pytest.param(
            lambda d: make_archive(d, files_with("../evil")), "unsafe path", id="zip-slip zip"
        ),
        pytest.param(
            lambda d: make_archive(d, files_with("../evil"), kind="tar"),
            "unsafe path",
            id="zip-slip tar",
        ),
        pytest.param(
            lambda d: make_archive(d, files_with("/tmp/evil"), kind="tar"),
            "unsafe path",
            id="absolute path",
        ),
        pytest.param(
            lambda d: make_archive(d, extra=[zip_symlink("link")]), "link or special", id="zip link"
        ),
        pytest.param(
            lambda d: make_archive(d, kind="tar", extra=[tar_link("link", tarfile.SYMTYPE)]),
            "link or special",
            id="tar symlink",
        ),
        pytest.param(
            lambda d: make_archive(d, kind="tar", extra=[tar_link("link", tarfile.LNKTYPE)]),
            "link or special",
            id="tar hard link",
        ),
        pytest.param(
            lambda d: make_archive(d, kind="tar", extra=[tar_link("dev", tarfile.CHRTYPE)]),
            "link or special",
            id="tar device",
        ),
        pytest.param(
            lambda d: make_archive(d, files_with(LICENCE.upper())),
            "twice",
            id="names differing in case",
        ),
    ],
)
def test_install_refuses_a_bad_archive(downloads, library, build, message):
    archive = build(downloads)
    before = snapshot(downloads)
    with pytest.raises(ExtensionError, match=message):
        extension.inspect_archive(archive)
    with pytest.raises(ExtensionError, match=message):
        extension.install(archive, library)
    assert faces_children(library) == []
    assert_unchanged(downloads, before)


def test_install_refuses_too_many_files(downloads, library, monkeypatch):
    monkeypatch.setattr(extension, "MAX_MEMBERS", 2)
    with pytest.raises(ExtensionError, match="more than 2 files"):
        extension.install(make_archive(downloads), library)


def test_install_refuses_an_archive_too_large_to_unpack(downloads, library, monkeypatch):
    monkeypatch.setattr(extension, "MAX_UNPACKED", 10)
    with pytest.raises(ExtensionError, match="unpack to more than"):
        extension.install(make_archive(downloads), library)


@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("faces.zip", b"not a zip", "could not be read"),
        ("faces.tar.gz", b"not a tar", "could not be read"),
        ("faces.rar", b"", ".zip or .tar.gz"),
    ],
)
def test_install_refuses_a_file_that_is_not_an_archive(downloads, library, name, data, message):
    downloads.mkdir()
    (downloads / name).write_bytes(data)
    with pytest.raises(ExtensionError, match=message):
        extension.install(downloads / name, library)


def test_install_refuses_an_archive_without_extension_json(downloads, library):
    downloads.mkdir()
    archive = downloads / "faces.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(ENTRY, b"x")
    with pytest.raises(ExtensionError, match="no extension.json"):
        extension.install(archive, library)


def test_verify_lists_changed_and_missing_files(downloads, library):
    inst = extension.install(make_archive(downloads), library)
    (inst.folder / LICENCE).write_text("changed")
    assert extension.verify(inst) == [LICENCE]
    (inst.folder / ENTRY).unlink()
    assert not extension.entry_exists(inst)
    assert extension.verify(inst) == [LICENCE, ENTRY]


def test_uninstall_removes_only_the_program(downloads, library):
    library.mkdir()
    (library / "imagory.db").write_bytes(b"db")
    (paths.thumbs_dir(library) / "ab").mkdir(parents=True)
    (paths.thumbs_dir(library) / "ab" / "x.jpg").write_bytes(b"jpg")
    paths.logs_dir(library).mkdir()
    (paths.logs_dir(library) / "imagory.log").write_text("log")
    extension.install(make_archive(downloads), library)
    before = {k: v for k, v in snapshot(library).items() if not k.startswith("extensions/")}
    extension.uninstall(library)
    after = snapshot(library)
    assert extension.installed(library) is None
    assert [k for k in after if k.startswith("extensions/")] == ["extensions/"]
    assert {k: v for k, v in after.items() if not k.startswith("extensions/")} == before
    extension.uninstall(library)  # nothing installed: no error
