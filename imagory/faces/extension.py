"""STUB for task A's contract; the lead drops this file when `feat/faces-extension` merges."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

EXTENSION_ID = "imagory-faces"
DOWNLOAD_PAGE = "https://github.com/Mshahnawaz1/Imagory/releases"


class ExtensionError(Exception):
    """The message is shown to the user as is."""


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
    id: str
    version: str
    protocol_min: int
    protocol_max: int
    platform: str
    entry: str
    models: tuple[ModelEntry, ...]
    files: Mapping[str, str]


@dataclass(frozen=True)
class ArchiveInfo:
    manifest: Manifest
    archive_sha256: str
    unpacked_size: int


@dataclass(frozen=True)
class Installed:
    manifest: Manifest
    folder: Path


def current_platform() -> str | None:
    raise NotImplementedError


def inspect_archive(archive: Path) -> ArchiveInfo:
    raise NotImplementedError


def install(archive: Path, root: Path) -> Installed:
    raise NotImplementedError


def installed(root: Path) -> Installed | None:
    raise NotImplementedError


def entry_exists(inst: Installed) -> bool:
    raise NotImplementedError


def helper_command(inst: Installed) -> list[str]:
    raise NotImplementedError


def verify(inst: Installed) -> list[str]:
    raise NotImplementedError


def uninstall(root: Path) -> None:
    raise NotImplementedError
