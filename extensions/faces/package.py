"""Build the helper and pack it into the extension archive for the current platform.

Run from the repository root:  uv run python extensions/faces/package.py
Writes extensions/faces/dist/Imagory-Faces-<version>-<platform>.zip (Windows) or .tar.gz (Linux).
Must run on the target OS: PyInstaller does not cross-compile.
"""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path

from imagory.faces.protocol import PROTOCOL_VERSION

HELPER = Path(__file__).resolve().parent
DIST = HELPER / "dist"
WORK = HELPER / "build"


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


def copy_optional(name: str, stage: Path) -> None:
    """Copy models/ or LICENSES/ next to the helper when they exist."""
    if (HELPER / name).is_dir():
        shutil.copytree(HELPER / name, stage / name)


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
        "models": [],  # the model files and their entries arrive with the runtime decision
        "files": files,
    }
    (stage / "extension.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def write_archive(stage: Path, folder: Path, name: str, target: str) -> Path:
    members = sorted(p for p in stage.rglob("*") if p.is_file() or p.is_symlink())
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
    copy_optional("models", stage)
    copy_optional("LICENSES", stage)
    write_manifest(stage, version, target)
    archive = write_archive(stage, DIST, name, target)
    print(f"{archive} ({archive.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
