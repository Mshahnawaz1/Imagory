"""Library folder resolution and bundled-resource lookup."""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path

log = logging.getLogger(__name__)

LIBRARY_ENV = "IMAGORY_LIBRARY"
DB_NAME = "imagory.db"
CONFIG_NAME = "config.json"
CONFIG_KEY = "data_folder"
UI_PREFS_NAME = "ui.json"
CLEANUP_DIR_NAME = ".imagory"
CLEANUP_OUTPUTS_NAME = "takeout-cleanup"
TRASH_PREFIX = ".trash-"

type FileStamp = tuple[int, int, int, int, int]


def file_stamp(info: os.stat_result) -> FileStamp:
    """Compare file identity and timestamps from either a path or an open handle."""
    # Windows lstat and fstat can report creation and change time respectively as ctime.
    timestamp = info.st_birthtime_ns if os.name == "nt" else info.st_ctime_ns
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, timestamp


def env_override() -> Path | None:
    """The ``IMAGORY_LIBRARY`` folder, if set. It skips ``config.json`` entirely."""
    override = os.environ.get(LIBRARY_ENV)
    return Path(override).expanduser().resolve() if override else None


def config_dir() -> Path:
    """The platform app-data folder. It holds ``config.json``, the pointer to the data folder,
    and ``ui.json``, the interface preferences; the data itself lives in the folder the user
    chose."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "Imagory"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "imagory"


def config_path() -> Path:
    return config_dir() / CONFIG_NAME


def ui_prefs_path() -> Path:
    """``ui.json``, the interface preferences: next to ``config.json``, or inside the
    ``IMAGORY_LIBRARY`` folder when that is set, so tests and dev runs never touch app data."""
    return (env_override() or config_dir()) / UI_PREFS_NAME


def write_json_atomic(target: Path, data: dict) -> None:
    """Write ``data`` as JSON to ``target`` through a temporary file, so a crash never leaves
    a half-written file behind."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, target)


def read_configured_folder() -> Path | None:
    """The data folder saved in ``config.json``, or None when there is none (first run) or
    the file can't be read."""
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
        value = data[CONFIG_KEY]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return Path(value) if isinstance(value, str) and value else None


def write_configured_folder(folder: Path) -> None:
    """Save the data folder to ``config.json``, atomically."""
    write_json_atomic(config_path(), {CONFIG_KEY: str(folder)})
    log.info("Data folder set to %s", folder)


def library_dir() -> Path:
    """Return the data folder (database, thumbnails, logs), without creating it.

    ``IMAGORY_LIBRARY`` wins (tests and development), then the folder saved in
    ``config.json``. With neither, the app-data folder is returned; startup
    (``data_folder.resolve_startup``) asks the user before that is ever used.
    """
    return env_override() or read_configured_folder() or config_dir()


def ensure_library_dir() -> Path:
    """Return the library folder, creating it and its subfolders if needed."""
    root = library_dir()
    for sub in (root, thumbs_dir(root), logs_dir(root)):
        sub.mkdir(parents=True, exist_ok=True)
    return root


def db_path(root: Path) -> Path:
    return root / DB_NAME


def thumbs_dir(root: Path) -> Path:
    return root / "thumbs"


def face_crops_dir(root: Path) -> Path:
    """The face crops, ``thumbs/faces``: disposable, like the photo thumbnails."""
    return thumbs_dir(root) / "faces"


def logs_dir(root: Path) -> Path:
    return root / "logs"


def trash_dir(root: Path) -> Path:
    return root / "trash"


def extensions_dir(root: Path) -> Path:
    """The folder that holds installed extensions, such as face recognition."""
    return root / "extensions"


def cleanup_outputs_dir(root: Path) -> Path:
    """The default parent of Takeout cleanup outputs inside the data folder."""
    return root / CLEANUP_OUTPUTS_NAME


def cleanup_dir(output: Path) -> Path:
    """Return the hidden ``.imagory`` folder inside a cleanup output folder."""
    return output / CLEANUP_DIR_NAME


def cleanup_db_path(output: Path) -> Path:
    """Return the database path inside a cleanup output folder."""
    return cleanup_dir(output) / DB_NAME


def cleanup_thumbs_dir(output: Path) -> Path:
    """Return the thumbnail folder inside a cleanup output folder."""
    return cleanup_dir(output) / "thumbs"


def cleanup_reports_dir(output: Path) -> Path:
    """Return the report folder inside a cleanup output folder."""
    return cleanup_dir(output) / "reports"


def metadata_json_path(output: Path) -> Path:
    """Return the path of the plain-text ``metadata.json`` in a cleanup output folder."""
    return cleanup_dir(output) / "metadata.json"


def resource_path(relative: str) -> Path:
    """Locate a bundled resource in both normal runs and PyInstaller builds."""
    base = getattr(sys, "_MEIPASS", None)
    if base is not None:
        return Path(base) / relative
    return Path(__file__).resolve().parent / relative
