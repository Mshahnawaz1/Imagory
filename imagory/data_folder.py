"""The user-chosen data folder: first-run choice, validation and startup state.

The folder holds the database, thumbnails, logs and Takeout cleanup outputs. App data keeps only
a pointer to it (``config.json``, see ``paths``). Nothing here touches photo folders.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from imagory import paths
from imagory.cleanup.checks import norm_path, path_contains, storage_warning
from imagory.sources import FolderCheck

SUBFOLDER = "Imagory"
_IGNORABLE_NAMES = frozenset({"desktop.ini", "thumbs.db", ".ds_store"})


@dataclass(frozen=True)
class Startup:
    """What startup must do: use ``folder`` (ready), ask the user (first_run), or tell them the
    saved ``folder`` can't be found (missing)."""

    state: Literal["ready", "first_run", "missing"]
    folder: Path | None = None


def resolve_startup() -> Startup:
    """Decide the startup state. ``IMAGORY_LIBRARY`` is always ready and never reads
    ``config.json``. A saved folder that is gone is ``missing``; it is never recreated."""
    override = paths.env_override()
    if override is not None:
        return Startup("ready", override)
    saved = paths.read_configured_folder()
    if saved is None:
        return Startup("first_run")
    return Startup("ready" if saved.is_dir() else "missing", saved)


def default_suggestion() -> Path:
    """The folder the first-run dialog pre-fills: ``Documents\\Imagory`` or ``~/Imagory``."""
    home = Path.home()
    if sys.platform == "win32":
        return home / "Documents" / SUBFOLDER
    return home / SUBFOLDER


def is_library(folder: Path) -> bool:
    """Whether ``folder`` already holds an Imagory database (adopted as it is)."""
    return paths.db_path(folder).is_file()


def _is_empty(folder: Path) -> bool:
    try:
        return not any(e.casefold() not in _IGNORABLE_NAMES for e in os.listdir(folder))
    except OSError:
        return False


def resolve_choice(folder: Path) -> Path:
    """The folder to really use for a pick. A missing, empty or existing-library folder is used
    as it is; any other folder gets an ``Imagory`` subfolder so data never mixes with files.
    A drive root is kept as it is too, so the check refuses it (not ``C:\\Imagory``)."""
    folder = Path(folder)
    if folder.parent == folder or not folder.exists() or is_library(folder) or _is_empty(folder):
        return folder
    return folder / SUBFOLDER


def _protected(folder: Path) -> bool:
    """A drive root, a top-level system folder or (on Windows) the Windows and Program Files
    folders themselves."""
    target = Path(os.path.abspath(folder))
    if target.parent == target:
        return True
    if sys.platform == "win32":  # pragma: no cover - Windows only
        names = ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData")
        roots = [os.environ.get(n) for n in names]
        return any(r and path_contains(norm_path(r), norm_path(target)) for r in roots)
    return target.parent == Path(target.anchor)


def _writable(folder: Path) -> bool:
    probe = Path(os.path.abspath(folder))
    while not probe.exists():
        if probe.parent == probe:
            return False
        probe = probe.parent
    return probe.is_dir() and os.access(probe, os.W_OK | os.X_OK)


def check_data_folder(folder: Path, source_roots: Iterable[Path | str] = ()) -> FolderCheck:
    """Check a folder as the data folder (the one actually used, see :func:`resolve_choice`).

    Refused: a protected folder, a folder that can't be written, and one inside or containing a
    photo source (``source_roots``). A cloud or network folder only warns (PRD §6.4).
    """
    folder = Path(folder)
    if _protected(folder):
        return FolderCheck(error="This is a system or root folder. Choose another folder.")
    if folder.exists() and not folder.is_dir():
        return FolderCheck(error="This is a file, not a folder.")
    if not _writable(folder):
        return FolderCheck(error="Imagory can't write to this folder. Choose another folder.")
    target = norm_path(folder)
    for root in source_roots:
        existing = norm_path(root)
        if path_contains(existing, target) or path_contains(target, existing):
            return FolderCheck(
                error=f"This folder overlaps the photo folder {root}. Imagory never writes "
                "into photo folders."
            )
    warning = storage_warning(folder)
    if warning:
        return FolderCheck(
            warning=f"{warning} Sync tools and network drives can damage the database; "
            "a local folder is safer."
        )
    return FolderCheck()


def set_data_folder(folder: Path) -> Path:
    """Create the data folder with its subfolders and save it as the choice in ``config.json``.

    Call it with a folder that passed :func:`check_data_folder`. Returns the resolved folder.
    ``IMAGORY_LIBRARY`` runs use ``paths.ensure_library_dir`` and never call this.
    """
    root = Path(folder).expanduser().resolve()
    for sub in (root, paths.thumbs_dir(root), paths.logs_dir(root)):
        sub.mkdir(parents=True, exist_ok=True)
    paths.write_configured_folder(root)
    return root
