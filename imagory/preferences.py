"""Interface preferences in ``ui.json``: the look of the app on this PC, kept out of the library
database so a library opened on another PC keeps that PC's look."""

from __future__ import annotations

import json
import logging
import sys
from dataclasses import asdict, dataclass, fields, replace

from imagory import paths

log = logging.getLogger(__name__)

INTERFACE_SIZES = (100, 115, 130)  # percent
# Windows scales the interface with its display setting; Linux (WSL included) often doesn't.
DEFAULT_INTERFACE_SIZE = 100 if sys.platform == "win32" else 115


@dataclass(frozen=True)
class Prefs:
    theme: str = "system"
    font: str = "Source Sans 3"
    sidebar_collapsed: bool = False
    thumb_size: int = 160  # px, the grid's default (``photo_grid.ICON_SIZE``)
    info_open: bool = False
    people_hint_dismissed: bool = False
    interface_size: int = DEFAULT_INTERFACE_SIZE  # percent, one of ``INTERFACE_SIZES``


def load() -> Prefs:
    """The saved preferences. A missing file gives the defaults; a broken file or a key of the
    wrong type gives the defaults for what is broken, with a warning. Unknown keys are ignored."""
    path = paths.ui_prefs_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Prefs()
    except (OSError, ValueError) as exc:
        log.warning("Ignoring unreadable %s: %s", path, exc)
        return Prefs()
    if not isinstance(data, dict):
        log.warning("Ignoring %s: not a JSON object", path)
        return Prefs()

    defaults = Prefs()
    values = {}
    for field in fields(Prefs):
        if field.name not in data:
            continue
        value = data[field.name]
        # ``type() is`` rather than ``isinstance``, so true is not taken for a size.
        if type(value) is type(getattr(defaults, field.name)):
            values[field.name] = value
        else:
            log.warning("Ignoring %s in %s: %r", field.name, path, value)
    return replace(defaults, **values)


def save(prefs: Prefs) -> None:
    """Write the preferences to ``ui.json``, atomically."""
    paths.write_json_atomic(paths.ui_prefs_path(), asdict(prefs))
