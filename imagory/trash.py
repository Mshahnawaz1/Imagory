"""Move indexed files to the library's trash on explicit user request."""

from __future__ import annotations

import errno
import logging
import os
import shutil
import sqlite3
import stat
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path
from tempfile import NamedTemporaryFile

from imagory import db, paths

log = logging.getLogger(__name__)


@dataclass
class TrashResult:
    moved: int = 0
    errors: list[str] = field(default_factory=list)


def move_to_trash(
    conn: sqlite3.Connection,
    library_root: Path,
    photo_ids: Iterable[int],
    *,
    copy_ids: Collection[int] | None = None,
    cancelled: Callable[[], bool] = lambda: False,
) -> TrashResult:
    """Move whole photos or specific duplicate copies if a usable copy will remain."""
    folder = paths.trash_dir(library_root.resolve())
    folder.mkdir(exist_ok=True)
    if folder.is_symlink() or folder.is_junction():
        raise OSError(f"The trash folder cannot be a link: {folder}")

    result = TrashResult()
    for photo_id in dict.fromkeys(photo_ids):
        if cancelled():
            break
        # Keep a scan from changing the rows while their files are being moved. Commit each
        # photo so a later error cannot undo the catalogue changes for completed moves.
        try:
            with db.transaction(conn):
                files = db.files_for_trash(conn, photo_id)
                if copy_ids is not None:
                    chosen = [file for file in files if file.id in copy_ids]
                    if not chosen:
                        continue
                    if not _has_keeper(files, copy_ids, folder):
                        message = f"{chosen[0].relative_path}: leave one available copy unselected."
                        log.warning("Skipped duplicate removal: %s", message)
                        result.errors.append(message)
                        continue
                    files = chosen
                removed = []
                for file in files:
                    try:
                        result.moved += _trash_file(file, folder)
                    except (OSError, RuntimeError) as exc:
                        log.warning(
                            "Could not trash %s in %s: %s", file.relative_path, file.root_path, exc
                        )
                        result.errors.append(f"{file.relative_path} — {exc}")
                    else:
                        removed.append(file.id)
                if removed:
                    db.forget_trashed_files(conn, photo_id, removed)
        except sqlite3.Error:
            log.exception("Could not update the library after moving files to trash")
            result.errors.append("Could not update the library. Rescan the affected sources.")
            break
    return result


def _has_keeper(files: list[db.TrashFile], selected: Collection[int], folder: Path) -> bool:
    # Sources can use different aliases for the same path. A keeper must still exist
    # after the selected paths move, even if one has a second index entry.
    selected_paths = set()
    for file in files:
        if file.id in selected:
            try:
                selected_paths.add((Path(file.root_path) / file.relative_path).resolve())
            except (OSError, RuntimeError):
                continue  # This path cannot be moved.
    for file in files:
        if file.id in selected or file.status != "ok":
            continue
        try:
            keeper = _source_file(file, folder)
        except (OSError, RuntimeError):
            continue
        if keeper is not None and keeper[0] not in selected_paths:
            return True
    return False


def _source_file(file: db.TrashFile, folder: Path) -> tuple[Path, os.stat_result] | None:
    root = Path(file.root_path).resolve(strict=True)
    source = root / file.relative_path
    if not source.is_relative_to(root) or source.resolve() != source:
        raise OSError("The indexed location is now a link or is outside its source folder.")
    if source.is_relative_to(folder):
        raise OSError("The indexed file is already in the trash folder.")
    try:
        original = source.lstat()
    except FileNotFoundError:
        # This also repairs a stale row after an interrupted move. If the source root is
        # unavailable, resolving it above fails instead and the row remains retryable.
        return None
    if not stat.S_ISREG(original.st_mode):
        raise OSError("The indexed location is no longer a regular file.")
    if (original.st_size, original.st_mtime_ns) != (file.size, file.modified_time):
        raise OSError("The file changed since it was indexed. Rescan the source and try again.")
    return source, original


def _trash_file(file: db.TrashFile, folder: Path) -> bool:
    current = _source_file(file, folder)
    if current is None:
        return False
    source, original = current
    target = _reserve_name(folder, source.name)
    try:
        _check_unchanged(original, source.lstat())
        os.replace(source, target)
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            target.unlink(missing_ok=True)
            raise
    else:
        return True

    try:
        _copy_to_trash(source, target, original)
    except OSError:
        target.unlink(missing_ok=True)
        raise
    try:
        _check_unchanged(original, source.lstat())
        source.unlink()
    except FileNotFoundError:
        pass  # The complete copy is already in the trash.
    except OSError as exc:
        raise OSError(
            f"A copy is in the trash, but the original could not be moved: {exc}"
        ) from exc
    return True


def _reserve_name(folder: Path, original_name: str) -> Path:
    name = Path(original_name)
    for number in count(1):
        suffix = "" if number == 1 else f" ({number})"
        target = folder / f"{paths.TRASH_PREFIX}{name.stem}{suffix}{name.suffix}"
        try:
            with target.open("xb"):
                pass
            return target
        except FileExistsError:
            continue


def _copy_to_trash(source: Path, target: Path, original: os.stat_result) -> None:
    # A crash during the copy leaves the source intact. Publish only a complete copy.
    with NamedTemporaryFile(dir=target.parent, prefix=".part-", delete_on_close=False) as partial:
        with source.open("rb") as reader:
            _check_unchanged(original, os.fstat(reader.fileno()))
            shutil.copyfileobj(reader, partial)
        if partial.tell() != original.st_size:
            raise OSError("The file changed while it was being copied.")
        partial.flush()
        os.fsync(partial.fileno())
        partial.close()
        _check_unchanged(original, source.lstat())
        os.utime(partial.name, ns=(original.st_atime_ns, original.st_mtime_ns))
        os.replace(partial.name, target)


def _check_unchanged(original: os.stat_result, current: os.stat_result) -> None:
    if not os.path.samestat(original, current) or (
        original.st_size,
        original.st_mtime_ns,
        original.st_ctime_ns,
    ) != (current.st_size, current.st_mtime_ns, current.st_ctime_ns):
        raise OSError("The file changed while it was being moved.")
