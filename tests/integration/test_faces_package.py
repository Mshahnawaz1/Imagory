"""The real packaging path, minus PyInstaller: extensions/faces/package.py writes the manifest and
archive, and the app inspects, installs, checks and removes it."""

import importlib.util
import os
import shlex
import sys
from pathlib import Path

import pytest

from imagory.faces import client, extension

pytestmark = pytest.mark.skipif(
    extension.current_platform() != "linux-x86_64", reason="needs Linux x86_64"
)

HELPER = Path(__file__).resolve().parents[2] / "extensions" / "faces"


def load_package_script():
    spec = importlib.util.spec_from_file_location("faces_package", HELPER / "package.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def archive(tmp_path):
    """An archive of the non-frozen helper: the entry script runs ``python -m imagory_faces``."""
    package = load_package_script()
    stage = tmp_path / "stage"
    entry = stage / "imagory-faces" / "imagory-faces"
    entry.parent.mkdir(parents=True)
    pythonpath = os.pathsep.join([str(HELPER), str(Path(__file__).resolve().parents[2])])
    entry.write_text(
        f"#!/bin/sh\nPYTHONPATH={shlex.quote(pythonpath)} exec {shlex.quote(sys.executable)}"
        " -m imagory_faces\n"
    )
    (stage / "LICENSES").mkdir()
    (stage / "LICENSES" / "helper.txt").write_text("MIT licence\n")
    package.write_manifest(stage, "0.1.0", "linux-x86_64")
    return package.write_archive(
        stage, tmp_path, "Imagory-Faces-0.1.0-linux-x86_64", "linux-x86_64"
    )


def test_packaged_helper_installs_answers_verifies_and_uninstalls(archive, library):
    info = extension.inspect_archive(archive)
    assert info.manifest.entry == "imagory-faces/imagory-faces"
    assert set(info.manifest.files) == {"imagory-faces/imagory-faces", "LICENSES/helper.txt"}

    inst = extension.install(archive, library)

    assert extension.installed(library) == inst
    assert extension.entry_exists(inst)
    hello = client.hello(extension.helper_command(inst))
    assert hello.protocol_min <= 1 <= hello.protocol_max
    assert extension.verify(inst) == []

    extension.uninstall(library)
    assert extension.installed(library) is None
