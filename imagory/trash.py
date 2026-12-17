"""Move indexed files to the library's trash and restore them on request."""

from __future__ import annotations

import errno
import json
import logging
import os
import re
import shutil
import sqlite3
import stat
from collections.abc import Callable, Collection, Iterable
from dataclasses import asdict, dataclass, field, replace
from itertools import count
from pathlib import Path
from tempfile import NamedTemporaryFile

from imagory import db, paths
from imagory.cleanup.hashing import hash_file
from imagory.media import VIDEO_EXTENSIONS

log = logging.getLogger(__name__)


@dataclass
class TrashResult:
    moved: int = 0
    errors: list[str] = field(default_factory=list)
    restored_sources: set[int] = field(default_factory=set)


@dataclass(frozen=True)
class TrashOrigin:
    source_id: int
    source_added_at: str
    root_path: str
    relative_path: str
    size: int
    content_hash: str | None
    preview_stamp: list[int] | None = None


def _origins_dir(folder: Path) -> Path:
    directory = folder.parent / ".trash-origins"
    if directory.is_symlink() or directory.is_junction():
        raise OSError("The trash records folder is a link.")
    return directory


def trash_record_times(folder: Path) -> dict[str, int]:
    """Names and timestamps of origin records written when files move to Trash."""
    times: dict[str, int] = {}
    try:
        with os.scandir(_origins_dir(folder)) as entries:
            for entry in entries:
                try:
                    info = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue  # A restore may have removed the record.
                if stat.S_ISREG(info.st_mode):
                    times[entry.name] = info.st_mtime_ns
    except FileNotFoundError:
        pass
    except OSError as exc:
        log.warning("Could not list trash records in %s: %s", folder, exc)
    return times


def preview_content_hash(path: Path) -> str | None:
    """Reuse the indexed hash only while the trashed file still has its recorded identity."""
    try:
        origin = _read_origin(_origins_dir(path.parent) / path.name)
        info = path.lstat()
    except (OSError, ValueError, TypeError):
        return None
    digest = origin.content_hash
    if (
        origin.preview_stamp is not None
        and stat.S_ISREG(info.st_mode)
        and origin.preview_stamp == _preview_stamp(info)
        and isinstance(digest, str)
        and re.fullmatch(r"[0-9a-f]{32}", digest)
    ):
        return digest
    return None


def _preview_stamp(info: os.stat_result) -> list[int]:
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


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
    origins = _origins_dir(folder)
    target = _reserve_name(folder, source.name)
    record = origins / target.name
    origin = TrashOrigin(
        file.source_id,
        file.source_added_at,
        file.root_path,
        file.relative_path,
        file.size,
        file.content_hash,
    )
    # Record the origin before moving the media so an interrupted move can still be restored.
    try:
        _write_origin(record, origin)
        _check_unchanged(original, source.lstat())
        try:
            os.replace(source, target)
        except OSError as exc:
            if exc.errno != errno.EXDEV:
                raise
            _copy_file(source, target, original, os.replace)
        else:
            _remember_preview_stamp(origin, target, original)
            return True
    except OSError:
        target.unlink(missing_ok=True)
        _remove_origin(record)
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


def _remember_preview_stamp(origin: TrashOrigin, target: Path, original: os.stat_result) -> None:
    if not origin.content_hash or target.suffix.lower() not in VIDEO_EXTENSIONS:
        return
    # A rename can change ctime. Record the final time after checking we moved the same file.
    try:
        info = target.lstat()
        if (
            info.st_ino
            and os.path.samestat(original, info)
            and (info.st_size, info.st_mtime_ns) == (original.st_size, original.st_mtime_ns)
        ):
            record = _origins_dir(target.parent) / target.name
            _write_origin(record, replace(origin, preview_stamp=_preview_stamp(info)))
    except OSError:
        # The original restore record is already durable. This extra field only saves reads.
        log.debug("Could not save the video preview identity for %s", target, exc_info=True)


def _read_origin(record: Path) -> TrashOrigin:
    if record.is_symlink():
        raise ValueError("The trash record is a link.")
    return TrashOrigin(**json.loads(record.read_text(encoding="utf-8")))


def _write_origin(record: Path, origin: TrashOrigin) -> None:
    record.parent.mkdir(exist_ok=True)
    data = asdict(origin)
    if origin.preview_stamp is None:
        del data["preview_stamp"]
    # A unique temporary name also avoids collisions with another valid trash filename.
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=record.parent, delete_on_close=False
    ) as pending:
        json.dump(data, pending)
        pending.flush()
        os.fsync(pending.fileno())
        pending.close()
        os.replace(pending.name, record)


def _remove_origin(record: Path) -> None:
    try:
        record.unlink(missing_ok=True)
    except OSError as exc:
        log.warning("Could not remove trash record %s: %s", record, exc)


def restore_from_trash(
    conn: sqlite3.Connection,
    library_root: Path,
    names: Iterable[str],
    *,
    cancelled: Callable[[], bool] = lambda: False,
) -> TrashResult:
    """Restore the original filenames and report the registered sources to rescan."""
    folder = paths.trash_dir(library_root.resolve())
    if folder.is_symlink() or folder.is_junction():
        raise OSError("The trash folder is a link.")
    origins = _origins_dir(folder)
    result = TrashResult()
    for name in dict.fromkeys(names):
        if cancelled():
            break
        try:
            # Serialize against trash moves and changes to the registered source location.
            with db.transaction(conn):
                source, removal_error = _restore_one(conn, folder, origins, name)
        except sqlite3.Error:
            log.exception("Could not read the library while restoring from trash")
            result.errors.append("Could not read the source location from the library.")
            break
        except FileExistsError:
            result.errors.append(
                f"{name} — A file already exists at the original location. "
                "Free that path before retrying Restore to source."
            )
        except (OSError, RuntimeError) as exc:
            log.warning("Could not restore %s: %s", name, exc)
            result.errors.append(f"{name} — {exc}")
        else:
            result.moved += 1
            if source is not None:
                result.restored_sources.add(source.id)
            if removal_error is not None:
                result.errors.append(f"{name} — Could not remove the trash copy: {removal_error}")
    return result


def _restore_one(
    conn: sqlite3.Connection, folder: Path, origins: Path, name: str
) -> tuple[db.Source | None, OSError | None]:
    if Path(name).name != name or not name.startswith(paths.TRASH_PREFIX):
        raise OSError("Invalid trash filename.")
    record = origins / name
    try:
        origin = _read_origin(record)
        if (
            not isinstance(origin.root_path, str)
            or not isinstance(origin.relative_path, str)
            or not isinstance(origin.source_id, int)
        ):
            raise ValueError("Invalid source path.")
    except (FileNotFoundError, ValueError, TypeError) as exc:
        raise OSError("The original location is unavailable. Use Open trash folder.") from exc

    source = db.get_source(conn, origin.source_id)
    if source is not None and source.added_at != origin.source_added_at:
        source = None  # The id may have been reused after removing the source.
    target = _restore_target(folder, origin, source)
    trashed = folder / name
    original = trashed.lstat()
    if not stat.S_ISREG(original.st_mode) or original.st_size != origin.size:
        raise OSError("The file in trash has changed.")
    if origin.content_hash is not None and hash_file(str(trashed)) != origin.content_hash:
        raise OSError("The file in trash has changed.")
    target.parent.mkdir(parents=True, exist_ok=True)
    removal_error = _restore_file(trashed, target, original)
    if removal_error is None:
        _remove_origin(record)
    return source, removal_error


def _restore_target(folder: Path, origin: TrashOrigin, source: db.Source | None) -> Path:
    root = Path(source.root_path if source else origin.root_path)
    if not root.is_absolute():
        raise OSError("The recorded source folder is invalid.")
    try:
        root = root.resolve(strict=True)
    except FileNotFoundError as exc:
        raise OSError("The source folder is unavailable. Reconnect it and try again.") from exc
    relative = Path(origin.relative_path)
    target = root / relative
    if (
        relative.anchor
        or not relative.parts
        or ".." in relative.parts
        or target.is_relative_to(folder)
        or target.parent.resolve() != target.parent
    ):
        raise OSError("The original location is outside its source folder or crosses a link.")
    return target


def _restore_file(source: Path, target: Path, original: os.stat_result) -> OSError | None:
    _check_unchanged(original, source.lstat())
    if os.name == "nt":
        try:
            os.rename(source, target)  # Windows rename fails if the target exists.
            return None
        except OSError as exc:
            if exc.errno != errno.EXDEV:
                raise
            _copy_file(source, target, original, os.rename)
    else:
        # link publishes a complete file and fails atomically if the destination exists.
        try:
            os.link(source, target, follow_symlinks=False)
        except OSError as exc:
            if exc.errno not in (errno.EXDEV, errno.EOPNOTSUPP, errno.EPERM):
                raise
            _copy_file(source, target, original, _publish_restore)
    try:
        current = source.lstat()
        if not os.path.samestat(original, current) or (
            original.st_size,
            original.st_mtime_ns,
        ) != (current.st_size, current.st_mtime_ns):
            raise OSError("The file in trash changed while it was being restored.")
        source.unlink()
    except FileNotFoundError:
        pass
    except OSError as exc:
        return exc
    return None


def _publish_restore(partial: Path, target: Path) -> None:
    try:
        os.link(partial, target)
    except OSError as exc:
        if exc.errno not in (errno.EOPNOTSUPP, errno.EPERM):
            raise
        # Filesystems without hard links still support exclusive creation.
        with partial.open("rb") as reader, target.open("xb") as writer:
            try:
                shutil.copyfileobj(reader, writer)
                writer.flush()
                os.fsync(writer.fileno())
                info = partial.stat()
                os.utime(writer.fileno(), ns=(info.st_atime_ns, info.st_mtime_ns))
            except OSError:
                target.unlink(missing_ok=True)
                raise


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


def _copy_file(
    source: Path,
    target: Path,
    original: os.stat_result,
    publish: Callable[[Path, Path], None],
) -> None:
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
        publish(Path(partial.name), target)


def _check_unchanged(original: os.stat_result, current: os.stat_result) -> None:
    # Windows lstat and fstat can report creation and change time respectively as ctime.
    time_field = "st_birthtime_ns" if os.name == "nt" else "st_ctime_ns"
    if not os.path.samestat(original, current) or (
        original.st_size,
        original.st_mtime_ns,
        getattr(original, time_field),
    ) != (current.st_size, current.st_mtime_ns, getattr(current, time_field)):
        raise OSError("The file changed while it was being moved.")
