"""Build the helper and pack it into the extension archive for the current platform.

Run from the repository root:  uv run python extensions/faces/package.py
Writes extensions/faces/dist/Imagory-Faces-<version>-<platform>.zip (Windows) or .tar.gz (Linux).
Must run on the target OS: PyInstaller does not cross-compile.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import shutil
import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path

from imagory_faces import models

from imagory.faces.protocol import PROTOCOL_VERSION

HELPER = Path(__file__).resolve().parent
DIST = HELPER / "dist"
WORK = HELPER / "build"
REPO = HELPER.parent.parent
THRESHOLDS = {"group": 0.55, "join": 0.50, "suggest": 0.36}  # SFace cosine; tuned on real photos
# Distributions whose licence files go into LICENSES/ (docs/archive/face-spike-licences.md).
BUNDLED = ("onnxruntime", "numpy", "pillow", "pi-heif")


def current_platform() -> str:
    machine = platform.machine().lower()
    if sys.platform == "win32" and machine in ("amd64", "x86_64"):
        return "windows-x64"
    if sys.platform.startswith("linux") and machine in ("amd64", "x86_64"):
        return "linux-x86_64"
    raise SystemExit(f"Unsupported platform: {sys.platform} {machine}")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_helper(stage: Path) -> None:
    import PyInstaller.__main__  # here, so tests can import this module without PyInstaller

    PyInstaller.__main__.run(
        [
            str(HELPER / "imagory-faces.spec"),
            "--noconfirm",
            "--distpath",
            str(stage),
            "--workpath",
            str(WORK),
        ]
    )


def replace_links_with_copies(stage: Path) -> None:
    """PyInstaller on Linux links duplicate libraries; the app refuses archives with links."""
    for path in sorted(stage.rglob("*")):
        if path.is_symlink():
            target = path.resolve()
            path.unlink()
            shutil.copyfile(target, path)
            shutil.copymode(target, path)


def copy_models(stage: Path) -> None:
    if not (HELPER / "models").is_dir():
        raise SystemExit("No models/ folder: run extensions/faces/build_models.py first")
    shutil.copytree(HELPER / "models", stage / "models")


def licence_files(name: str) -> list[tuple[str, Path]]:
    """The distribution's licence and notice files: top-level ones, not those of vendored code."""
    dist = importlib.metadata.distribution(name)
    top_level = (dist.read_text("top_level.txt") or name).split()[0]
    found = []
    for file in dist.files or ():
        is_notice = any(word in file.name.upper() for word in ("LICEN", "NOTICE", "COPYING"))
        if is_notice and file.parent.name in ("licenses", top_level):
            found.append((f"{name}-{file.name}", Path(str(dist.locate_file(file)))))
    return found


def write_licences(stage: Path) -> None:
    """LICENSES/: one file per bundled component, plus an index (THIRD_PARTY_LICENSES.txt)."""
    folder = stage / "LICENSES"
    folder.mkdir()
    index = ["Components bundled in the Imagory faces extension", ""]
    sources = {
        "imagory-LICENSE.txt": REPO / "LICENSE",
        "yunet-MIT.txt": HELPER / "licences" / "yunet-MIT.txt",
        "sface-Apache-2.0.txt": HELPER / "licences" / "sface-Apache-2.0.txt",
    }
    python_licence = next(  # the layout differs between Linux and Windows
        p
        for p in (
            Path(sys.base_prefix) / "lib/python3.12/LICENSE.txt",
            Path(sys.base_prefix) / "LICENSE.txt",
        )
        if p.is_file()
    )
    sources["python-LICENSE.txt"] = python_licence
    for name in BUNDLED:
        sources.update(licence_files(name))
        index.append(f"{name} {importlib.metadata.version(name)}")
    index += [
        f"{models.MODEL_NAME} models: {models.LICENCE}",
        "Python (PSF licence), PyInstaller bootloader (GPL-2.0 with the bootloader exception)",
        "",
        "YuNet and SFace come from https://github.com/opencv/opencv_zoo. The training data of the",
        "SFace weights is not documented by the zoo. The pi-heif wheel bundles libheif and",
        "libde265 (LGPL-3.0) as separate shared libraries; see pi-heif-LICENSES_bundled.txt.",
    ]
    for name, source in sources.items():
        shutil.copyfile(source, folder / name)
    (folder / "THIRD_PARTY_LICENSES.txt").write_text("\n".join(index) + "\n", encoding="utf-8")


def write_manifest(stage: Path, version: str, target: str) -> None:
    files = {
        path.relative_to(stage).as_posix(): sha256(path)
        for path in sorted(stage.rglob("*"))
        if path.is_file()
    }
    entry = "imagory-faces/imagory-faces" + (".exe" if target == "windows-x64" else "")
    manifest = {
        "id": "imagory-faces",
        "version": version,
        "protocol": {"min": PROTOCOL_VERSION, "max": PROTOCOL_VERSION},
        "platform": target,
        "entry": entry,
        "models": [
            {
                "id": models.MODEL_ID,
                "name": models.MODEL_NAME,
                "embedding_size": models.EMBEDDING_SIZE,
                "speed": "fast",
                "licence": models.LICENCE,
                "files": [models.YUNET_FILE, models.SFACE_FILE],
                "thresholds": THRESHOLDS,
            }
        ],
        "files": files,
    }
    (stage / "extension.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def write_archive(stage: Path, folder: Path, name: str, target: str) -> Path:
    members = sorted(p for p in stage.rglob("*") if p.is_file())
    if target == "windows-x64":
        archive = folder / f"{name}.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in members:
                zf.write(path, path.relative_to(stage).as_posix())
    else:
        archive = folder / f"{name}.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            for path in members:
                tf.add(path, path.relative_to(stage).as_posix(), recursive=False)
    return archive


def main() -> None:
    version = tomllib.loads((HELPER / "pyproject.toml").read_text())["project"]["version"]
    target = current_platform()
    name = f"Imagory-Faces-{version}-{target}"
    stage = DIST / name
    shutil.rmtree(stage, ignore_errors=True)
    build_helper(stage)
    replace_links_with_copies(stage)
    copy_models(stage)
    write_licences(stage)
    write_manifest(stage, version, target)
    archive = write_archive(stage, DIST, name, target)
    print(f"{archive} ({archive.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
