"""The face recognition extension: checking its archive, installing, verifying and removing it.

It is installed in ``<data folder>/extensions/faces/<version>/``, and that folder is the only
record of what is installed (docs/face-recognition.md, "Install and integrity"). Nothing here
writes outside ``extensions/faces/``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import platform
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import zipfile
import zlib
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from imagory import paths
from imagory.faces import client
from imagory.faces.protocol import PROTOCOL_VERSION

log = logging.getLogger(__name__)

EXTENSION_ID = "imagory-faces"
DOWNLOAD_PAGE = "https://github.com/Mshahnawaz1/Imagory/releases"
MANIFEST_NAME = "extension.json"
MAX_MEMBERS = 5000
MAX_UNPACKED = 1 << 30

_PLATFORMS = ("windows-x64", "linux-x86_64")
_VERSION = re.compile(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?")
_SHA256 = re.compile(r"[0-9a-f]{64}")
# Characters Windows refuses in names; the backslash and colon would also change a path's meaning.
_BAD_NAME_CHARS = frozenset('\\:*?"<>|')
# Windows reserves these device names, with or without an extension, so "nul.onnx" is refused too.
_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{n}" for n in range(1, 10)}
    | {f"LPT{n}" for n in range(1, 10)}
)
_MANIFEST_MAX = 1 << 20
_CHUNK = 1 << 20
# Staging folders start with a dot, so they never look like a version folder.
_STAGING_PREFIX = ".staging-"
_NOT_VALID = "This is not a valid face recognition extension"


class ExtensionError(Exception):
    """Installing or checking the extension failed. The message is shown to the user as is."""


@dataclass(frozen=True)
class ModelEntry:
    id: str
    name: str
    embedding_size: int
    speed: str
    licence: str
    files: tuple[str, ...]
    thresholds: Mapping[str, float]


@dataclass(frozen=True)
class Manifest:
    """The contents of ``extension.json``."""

    id: str
    version: str
    protocol_min: int
    protocol_max: int
    platform: str
    entry: str
    models: tuple[ModelEntry, ...]
    files: Mapping[str, str]  # relative path -> SHA-256 hex


@dataclass(frozen=True)
class ArchiveInfo:
    """What the install confirmation shows."""

    manifest: Manifest
    archive_sha256: str
    unpacked_size: int


@dataclass(frozen=True)
class Installed:
    manifest: Manifest
    folder: Path  # <data folder>/extensions/faces/<version>


@dataclass(frozen=True)
class _Member:
    name: str
    size: int
    is_dir: bool


def current_platform() -> str | None:
    """This computer's platform name as archives use it, or None if there is no build for it."""
    if platform.machine().lower() not in ("x86_64", "amd64"):
        return None
    return {"win32": "windows-x64", "linux": "linux-x86_64"}.get(sys.platform)


def parse_manifest(text: str) -> Manifest:
    """Read ``extension.json``; raise ExtensionError naming the first problem."""
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise _invalid("its extension.json can't be read")
    if _field(data, "id", str) != EXTENSION_ID:
        raise ExtensionError("This file is not an Imagory face recognition extension.")
    version = _field(data, "version", str)
    if not _VERSION.fullmatch(version):
        raise _invalid(f'its version "{version}" is not a version number')
    protocol = _field(data, "protocol", dict)
    platform_name = _field(data, "platform", str)
    if platform_name not in _PLATFORMS:
        raise _invalid(f'it is for an unknown system "{platform_name}"')
    files = _parse_files(_field(data, "files", dict))
    entry = _field(data, "entry", str)
    if entry not in files:
        raise _invalid(f"its program {entry} is not in its file list")
    if platform_name == "windows-x64" and not entry.endswith(".exe"):
        raise _invalid(f"its program {entry} is not a Windows program")
    return Manifest(
        id=EXTENSION_ID,
        version=version,
        protocol_min=_field(protocol, "min", int),
        protocol_max=_field(protocol, "max", int),
        platform=platform_name,
        entry=entry,
        models=tuple(_parse_model(raw, files) for raw in _field(data, "models", list)),
        files=files,
    )


def inspect_archive(archive: Path) -> ArchiveInfo:
    """Run every check on an extension archive without writing anything."""
    return _unpack(archive, None)


def install(archive: Path, root: Path) -> Installed:
    """Check and unpack the archive, prove its helper starts, then replace any earlier install.

    On any failure the staging folder is removed and the earlier install keeps working.
    """
    base = _faces_dir(root)
    try:
        base.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=_STAGING_PREFIX, dir=base))
        try:
            manifest = _unpack(archive, staging).manifest
            trial = Installed(manifest, staging)
            if sys.platform != "win32":
                _local(staging, manifest.entry).chmod(0o755)
            try:
                reply = client.hello(helper_command(trial))
            except client.HelperError as exc:
                raise ExtensionError(f"{exc} The extension was not installed.") from exc
            if reply.helper_version != manifest.version:
                raise ExtensionError(
                    f"The face recognition program reports version {reply.helper_version} but "
                    f"the extension file says {manifest.version}. The extension was not installed."
                )
            folder = base / manifest.version
            _swap_in(staging, folder)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
    except OSError as exc:
        raise ExtensionError(f"The extension could not be installed: {exc}") from exc
    _remove_others(base, keep=folder)
    log.info("Installed face recognition %s in %s", manifest.version, folder)
    return Installed(manifest, folder)


def installed(root: Path) -> Installed | None:
    """The installed extension, or None. With several version folders (an install that stopped
    before cleaning up), the highest version wins."""
    found = []
    try:
        children = list(_faces_dir(root).iterdir())
    except OSError:
        return None
    for child in children:
        if child.name.startswith(".") or not child.is_dir():
            continue
        try:
            manifest = parse_manifest((child / MANIFEST_NAME).read_text(encoding="utf-8"))
        except (OSError, ValueError, ExtensionError) as exc:
            log.warning("Ignoring %s: %s", child, exc)
            continue
        if manifest.platform != current_platform():
            log.warning("Ignoring %s: it is for %s", child, manifest.platform)
            continue
        if manifest.version == child.name:
            found.append(Installed(manifest, child))
    return max(found, key=lambda inst: _version_key(inst.manifest.version), default=None)


def entry_exists(inst: Installed) -> bool:
    """Whether the helper program is still there (cheap; verify() checks the contents)."""
    return _local(inst.folder, inst.manifest.entry).is_file()


def helper_command(inst: Installed) -> list[str]:
    return [str(_local(inst.folder, inst.manifest.entry))]


def verify(inst: Installed) -> list[str]:
    """The listed files that are missing or don't match their SHA-256, sorted; [] if all match."""
    problems = []
    for rel, expected in inst.manifest.files.items():
        try:
            ok = _sha256_file(_local(inst.folder, rel)) == expected
        except OSError:
            ok = False
        if not ok:
            problems.append(rel)
    return sorted(problems)


def uninstall(root: Path) -> None:
    """Remove the installed program (``extensions/faces/``); nothing else in the data folder."""
    try:
        shutil.rmtree(_faces_dir(root))
    except FileNotFoundError:
        return
    except OSError as exc:
        raise ExtensionError(
            f"Imagory could not remove the face recognition program: {exc}"
        ) from exc
    log.info("Uninstalled face recognition from %s", root)


def _faces_dir(root: Path) -> Path:
    return paths.extensions_dir(root) / "faces"


def _local(folder: Path, rel: str) -> Path:
    return folder.joinpath(*rel.split("/"))


def _invalid(problem: str) -> ExtensionError:
    return ExtensionError(f"{_NOT_VALID}: {problem}.")


def _field(data: dict, key: str, kind: type) -> object:
    """``data[key]`` if it has the expected JSON type; a float field also takes an integer."""
    if key not in data:
        raise _invalid(f'"{key}" is missing from its extension.json')
    value = data[key]
    if kind is float and isinstance(value, int):
        value = float(value)
    if isinstance(value, bool) or not isinstance(value, kind):
        raise _invalid(f'"{key}" in its extension.json has the wrong type')
    return value


def _parse_files(raw: dict) -> dict[str, str]:
    seen = set()
    for path, digest in raw.items():
        _check_path(path)
        if path == MANIFEST_NAME:
            raise _invalid("its file list includes extension.json")
        if not (isinstance(digest, str) and _SHA256.fullmatch(digest)):
            raise _invalid(f"{path} has no valid SHA-256 in its file list")
        if path.casefold() in seen:
            raise _invalid(f"{path} is listed twice")
        seen.add(path.casefold())
    return dict(raw)


def _parse_model(raw: object, files: Mapping[str, str]) -> ModelEntry:
    if not isinstance(raw, dict):
        raise _invalid("a model in its extension.json has the wrong type")
    model_files = _field(raw, "files", list)
    for rel in model_files:
        if not isinstance(rel, str) or rel not in files:
            raise _invalid(f"model file {rel} is not in its file list")
    thresholds = _field(raw, "thresholds", dict)
    return ModelEntry(
        id=_field(raw, "id", str),
        name=_field(raw, "name", str),
        embedding_size=_field(raw, "embedding_size", int),
        speed=_field(raw, "speed", str),
        licence=_field(raw, "licence", str),
        files=tuple(model_files),
        thresholds={key: _field(thresholds, key, float) for key in thresholds},
    )


def _check_path(name: str) -> None:
    """Refuse a path that is absolute, climbs out with ``..``, or isn't a plain portable name."""
    for part in name.split("/"):
        if (
            part in ("", ".", "..")
            or part[-1] in ". "
            or _BAD_NAME_CHARS.intersection(part)
            or part.partition(".")[0].upper() in _RESERVED_NAMES
            or any(ord(char) < 32 for char in part)
        ):
            raise _invalid(f"it contains an unsafe path ({name})")


def _unpack(archive: Path, dest: Path | None) -> ArchiveInfo:
    """Check the archive and, when ``dest`` is given, write its files there and nowhere else."""
    with _open_archive(archive) as (members, open_member):
        raw_manifest = _read_manifest(members, open_member)
        manifest = parse_manifest(raw_manifest.decode("utf-8", errors="replace"))
        _check_fits(manifest)
        files = {m.name: m for m in members if not m.is_dir and m.name != MANIFEST_NAME}
        if unlisted := sorted(files.keys() - manifest.files.keys()):
            raise _invalid(f"{unlisted[0]} is not in its file list")
        if missing := sorted(manifest.files.keys() - files.keys()):
            raise _invalid(f"{missing[0]} is missing")
        for member in files.values():
            if _copy_member(open_member, member, dest) != manifest.files[member.name]:
                raise _invalid(f"{member.name} is damaged (its SHA-256 doesn't match)")
    if dest is not None:
        (dest / MANIFEST_NAME).write_bytes(raw_manifest)
    unpacked_size = sum(m.size for m in members if not m.is_dir)
    return ArchiveInfo(manifest, _sha256_file(archive), unpacked_size)


@contextmanager
def _open_archive(
    archive: Path,
) -> Iterator[tuple[list[_Member], Callable[[str], IO[bytes]]]]:
    """Open a ``.zip`` or ``.tar.gz``, list its members after checking them, and give a way to
    read a member. Only regular files and folders pass; links and devices are refused."""
    suffix = archive.name.lower()
    try:
        if suffix.endswith(".zip"):
            with zipfile.ZipFile(archive) as zf:
                infos = zf.infolist()
                _check_count(len(infos))
                yield _checked([_zip_member(info) for info in infos]), zf.open
        elif suffix.endswith(".tar.gz"):
            with tarfile.open(archive, "r:gz") as tar:
                infos = []
                for info in tar:
                    infos.append(info)
                    _check_count(len(infos))
                by_name = {info.name: info for info in infos}
                yield (
                    _checked([_tar_member(info) for info in infos]),
                    lambda name: tar.extractfile(by_name[name]),
                )
        else:
            raise ExtensionError("Choose the extension's .zip or .tar.gz file.")
    except (OSError, EOFError, zlib.error, zipfile.BadZipFile, tarfile.TarError) as exc:
        raise ExtensionError(f"The extension file could not be read or unpacked: {exc}") from exc


def _check_count(count: int) -> None:
    if count > MAX_MEMBERS:
        raise _invalid(f"it has more than {MAX_MEMBERS:,} files")


def _zip_member(info: zipfile.ZipInfo) -> _Member:
    if info.flag_bits & 0x1:
        raise _invalid("it is password protected")
    # Unix tools keep the file type in the high bits; many zips leave it 0, meaning a plain file.
    kind = stat.S_IFMT(info.external_attr >> 16)
    if kind not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise _invalid(f"it contains a link or special file ({info.filename})")
    return _Member(info.filename.removesuffix("/"), info.file_size, info.is_dir())


def _tar_member(info: tarfile.TarInfo) -> _Member:
    if not (info.isreg() or info.isdir()):
        raise _invalid(f"it contains a link or special file ({info.name})")
    return _Member(info.name, info.size, info.isdir())


def _checked(members: list[_Member]) -> list[_Member]:
    """The members, if their names are safe and unique and they fit in MAX_UNPACKED."""
    seen = set()
    for member in members:
        _check_path(member.name)
        if member.name.casefold() in seen:
            raise _invalid(f"{member.name} is in it twice")
        seen.add(member.name.casefold())
    if sum(m.size for m in members if not m.is_dir) > MAX_UNPACKED:
        raise _invalid(f"it would unpack to more than {MAX_UNPACKED // (1 << 20):,} MB")
    return members


def _read_manifest(members: list[_Member], open_member: Callable[[str], IO[bytes]]) -> bytes:
    for member in members:
        if member.name == MANIFEST_NAME and not member.is_dir:
            if member.size > _MANIFEST_MAX:
                raise _invalid("its extension.json is too large")
            with open_member(member.name) as source:
                return source.read()
    raise _invalid("it has no extension.json")


def _check_fits(manifest: Manifest) -> None:
    """Refuse an extension built for another system or another protocol version."""
    here = current_platform()
    if here is None:
        raise ExtensionError("Face recognition is not available for this computer's system.")
    if manifest.platform != here:
        raise ExtensionError(
            f"This extension is for {manifest.platform}, but this computer needs the {here} "
            "version. Download that file from the release page."
        )
    if not manifest.protocol_min <= PROTOCOL_VERSION <= manifest.protocol_max:
        raise ExtensionError(
            f"This extension speaks protocol {manifest.protocol_min} to {manifest.protocol_max}, "
            f"but this Imagory needs {PROTOCOL_VERSION}. "
            "Download the version that matches this Imagory."
        )


def _copy_member(
    open_member: Callable[[str], IO[bytes]], member: _Member, dest: Path | None
) -> str:
    """Stream a member through SHA-256 and, when ``dest`` is given, into a new file under it."""
    digest = hashlib.sha256()
    size = 0
    with open_member(member.name) as source, _create(dest, member.name) as out:
        while chunk := source.read(_CHUNK):
            size += len(chunk)
            if size > member.size:
                raise _invalid(f"{member.name} is larger than the archive says")
            digest.update(chunk)
            if out is not None:
                out.write(chunk)
    return digest.hexdigest()


def _create(dest: Path | None, rel: str):
    """A new file for writing at ``rel`` under ``dest`` (never an existing one), or no file."""
    if dest is None:
        return nullcontext()
    target = _local(dest, rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    return target.open("xb")


def _swap_in(staging: Path, folder: Path) -> None:
    """Rename the checked staging folder to its version folder. Reinstalling the same version
    moves the old folder aside first, and back if the rename fails."""
    aside = staging.with_name(staging.name + "-old")
    if folder.exists():
        folder.rename(aside)
    try:
        staging.rename(folder)
    except OSError:
        if aside.exists():
            aside.rename(folder)
        raise


def _remove_others(base: Path, keep: Path) -> None:
    """Remove earlier versions and leftover staging folders; failures are only logged, since
    the new version is already in place."""
    for child in base.iterdir():
        if child != keep and child.is_dir():
            shutil.rmtree(child, onexc=lambda _f, path, exc: log.warning("Left %s: %s", path, exc))


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.partition("-")[0].split("."))


def _sha256_file(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()
