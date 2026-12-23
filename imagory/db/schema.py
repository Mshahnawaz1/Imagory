"""The baseline schema, numbered migrations, and opening (creating or migrating) a database."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path

from imagory.db.connection import connect, transaction

log = logging.getLogger(__name__)


# A new database is created from _SCHEMA at BASELINE_VERSION. Every later change is a step
# appended to MIGRATIONS that moves the schema up by one version inside one transaction.
# Never edit a step once it has shipped; append a new one instead.


def _execute_script(conn: sqlite3.Connection, script: str) -> None:
    """Run several statements without ``executescript``, which would commit the transaction."""
    buffer = ""
    for line in script.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            conn.execute(buffer)
            buffer = ""
    if buffer.strip():
        raise ValueError(f"Incomplete SQL statement: {buffer.strip()[:80]}")


_SCHEMA = """
CREATE TABLE sources (
    id              INTEGER PRIMARY KEY,
    label           TEXT NOT NULL,
    root_path       TEXT NOT NULL,
    type            TEXT NOT NULL DEFAULT 'plain'
                    CHECK (type IN ('plain', 'takeout', 'cleaned')),
    type_overridden INTEGER NOT NULL DEFAULT 0,
    added_at        TEXT NOT NULL,
    last_scan_at    TEXT
);

CREATE TABLE photos (
    id              INTEGER PRIMARY KEY,
    content_hash    TEXT UNIQUE,
    primary_file_id INTEGER REFERENCES files(id) ON DELETE SET NULL,
    width           INTEGER,
    height          INTEGER,
    format          TEXT,
    taken_at_local  TEXT,
    taken_at_utc    TEXT,
    date_source     TEXT,
    latitude        REAL,
    longitude       REAL,
    description     TEXT,
    favorite        INTEGER NOT NULL DEFAULT 0,
    uploaded_at_utc TEXT,
    -- EXIF camera details (PRD §8.6)
    camera_make       TEXT,
    camera_model      TEXT,
    lens_model        TEXT,
    f_number          REAL,
    exposure_time     REAL,
    iso               INTEGER,
    focal_length      REAL,
    focal_length_35mm INTEGER
);

-- exif_taken_at and exif_offset keep the EXIF date inputs, so dates can be recomputed
-- (e.g. on a source type change) without rescanning. exif_offset is OffsetTimeOriginal,
-- or the offset derived from the GPS UTC time when that is missing (dates.choose_exif_offset).
CREATE TABLE files (
    id                    INTEGER PRIMARY KEY,
    source_id             INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    photo_id              INTEGER REFERENCES photos(id) ON DELETE SET NULL,
    relative_path         TEXT NOT NULL COLLATE NOCASE,
    size                  INTEGER NOT NULL,
    modified_time         INTEGER NOT NULL,
    content_hash          TEXT,
    status                TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'missing')),
    taken_at_local        TEXT,
    taken_at_utc          TEXT,
    date_source           TEXT,
    sidecar_relative_path TEXT,
    first_seen_at         TEXT NOT NULL,
    last_seen_at          TEXT NOT NULL,
    exif_taken_at         TEXT,
    exif_offset           TEXT,
    UNIQUE (source_id, relative_path)
);

CREATE TABLE scan_runs (
    id             INTEGER PRIMARY KEY,
    source_id      INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    started_at     TEXT NOT NULL,
    finished_at    TEXT,
    status         TEXT NOT NULL,
    found          INTEGER NOT NULL DEFAULT 0,
    added          INTEGER NOT NULL DEFAULT 0,
    updated        INTEGER NOT NULL DEFAULT 0,
    unchanged      INTEGER NOT NULL DEFAULT 0,
    missing        INTEGER NOT NULL DEFAULT 0,
    errors         INTEGER NOT NULL DEFAULT 0,
    skipped_by_ext TEXT NOT NULL DEFAULT '{}',
    moved          INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

-- Deleting an album or a photo removes memberships only (PRD §8.8).
CREATE TABLE albums (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created_at TEXT NOT NULL
);

CREATE TABLE album_photos (
    album_id INTEGER NOT NULL REFERENCES albums(id) ON DELETE CASCADE,
    photo_id INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    added_at TEXT NOT NULL,
    PRIMARY KEY (album_id, photo_id)
);

-- People (PRD §8.9). takeout_names keeps the names read from Takeout exactly as read; the
-- user's edits (renames, merges, removals, deletions) live in people, photo_people,
-- person_aliases and photo_people_removed, so the Takeout state can always be re-derived.
CREATE TABLE people (
    id     INTEGER PRIMARY KEY,
    name   TEXT NOT NULL UNIQUE COLLATE NOCASE,
    hidden INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE photo_people (
    photo_id  INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    origin    TEXT NOT NULL CHECK (origin IN ('takeout', 'manual')),
    PRIMARY KEY (photo_id, person_id, origin)
);

CREATE TABLE takeout_names (
    photo_id INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    name     TEXT NOT NULL COLLATE NOCASE,
    PRIMARY KEY (photo_id, name)
);

-- A name that no longer is a person's name, so a Takeout name finds the person it now
-- belongs to: 'renamed' and 'merged' point at it, 'deleted' (person_id NULL) keeps a scan
-- from recreating it.
CREATE TABLE person_aliases (
    name      TEXT PRIMARY KEY COLLATE NOCASE,
    person_id INTEGER REFERENCES people(id) ON DELETE SET NULL,
    kind      TEXT NOT NULL CHECK (kind IN ('renamed', 'merged', 'deleted'))
);

-- The user removed this photo from this person: scans never link them again.
CREATE TABLE photo_people_removed (
    photo_id  INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    PRIMARY KEY (photo_id, person_id)
);

-- Takeout cleanup (PRD §8.10). Present in every database, used only in output databases.
CREATE TABLE cleanup_runs (
    id            INTEGER PRIMARY KEY,
    input_path    TEXT NOT NULL COLLATE NOCASE,
    input_label   TEXT NOT NULL,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    status        TEXT NOT NULL DEFAULT 'analysing'
                  CHECK (status IN ('analysing', 'planned', 'copying', 'done',
                                    'cancelled')),
    photos        INTEGER NOT NULL DEFAULT 0,
    other_files   INTEGER NOT NULL DEFAULT 0,
    duplicates    INTEGER NOT NULL DEFAULT 0,
    trash_skipped INTEGER NOT NULL DEFAULT 0,
    errors        INTEGER NOT NULL DEFAULT 0,
    bytes_copied  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE extra_files (
    id              INTEGER PRIMARY KEY,
    source_id       INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    relative_path   TEXT NOT NULL COLLATE NOCASE,
    size            INTEGER NOT NULL,
    modified_time   INTEGER NOT NULL,
    content_hash    TEXT,
    extension       TEXT NOT NULL,
    taken_at_local  TEXT,
    taken_at_utc    TEXT,
    date_source     TEXT,
    latitude        REAL,
    longitude       REAL,
    description     TEXT,
    favorite        INTEGER NOT NULL DEFAULT 0,
    uploaded_at_utc TEXT,
    people          TEXT NOT NULL DEFAULT '[]',
    UNIQUE (source_id, relative_path)
);

-- file_id / extra_file_id point at the kept row (the one that ends up in the cleaned
-- source). No ON DELETE action: deleting a row that still has origins fails.
CREATE TABLE file_origins (
    id                     INTEGER PRIMARY KEY,
    run_id                 INTEGER NOT NULL REFERENCES cleanup_runs(id),
    file_id                INTEGER REFERENCES files(id),
    extra_file_id          INTEGER REFERENCES extra_files(id),
    original_relative_path TEXT NOT NULL COLLATE NOCASE,
    sidecar_relative_path  TEXT,
    album_folder           TEXT,
    CHECK ((file_id IS NULL) <> (extra_file_id IS NULL))
);

CREATE TABLE cleanup_copies (
    id                   INTEGER PRIMARY KEY,
    run_id               INTEGER NOT NULL REFERENCES cleanup_runs(id),
    file_id              INTEGER REFERENCES files(id),
    extra_file_id        INTEGER REFERENCES extra_files(id),
    source_relative_path TEXT NOT NULL COLLATE NOCASE,
    target_relative_path TEXT NOT NULL UNIQUE COLLATE NOCASE,
    status               TEXT NOT NULL DEFAULT 'pending'
                         CHECK (status IN ('pending', 'done', 'error')),
    error                TEXT,
    CHECK ((file_id IS NULL) <> (extra_file_id IS NULL))
);

CREATE INDEX idx_photos_taken_at_local ON photos(taken_at_local);
CREATE INDEX idx_photos_primary_file_id ON photos(primary_file_id);
CREATE INDEX idx_files_photo_id ON files(photo_id);
CREATE INDEX idx_files_content_hash ON files(content_hash);
CREATE INDEX idx_files_source_status ON files(source_id, status);
CREATE INDEX idx_files_source_hash ON files(source_id, content_hash);
CREATE INDEX idx_scan_runs_source_id ON scan_runs(source_id);
CREATE INDEX idx_album_photos_photo_id ON album_photos(photo_id);
CREATE INDEX idx_photo_people_person_id ON photo_people(person_id);
CREATE INDEX idx_file_origins_file_id ON file_origins(file_id);
CREATE INDEX idx_file_origins_extra_file_id ON file_origins(extra_file_id);
CREATE INDEX idx_extra_files_content_hash ON extra_files(content_hash);
CREATE INDEX idx_cleanup_copies_run_status ON cleanup_copies(run_id, status);
"""


# The version _SCHEMA creates. Older databases (0.2.x and development builds) are set aside
# by :func:`open_database` instead of being migrated.
BASELINE_VERSION = 7


# Version 8: faces (docs/face-recognition.md, "Migration 8"). photo_people is rebuilt
# because SQLite can't change a CHECK in place: links now also come from faces.
_FACES_SCHEMA = """
CREATE TABLE photo_people_new (
    photo_id  INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    origin    TEXT NOT NULL CHECK (origin IN ('takeout', 'manual', 'face')),
    PRIMARY KEY (photo_id, person_id, origin)
);
INSERT INTO photo_people_new (photo_id, person_id, origin)
    SELECT photo_id, person_id, origin FROM photo_people;
DROP TABLE photo_people;
ALTER TABLE photo_people_new RENAME TO photo_people;
CREATE INDEX idx_photo_people_person_id ON photo_people(person_id);

CREATE TABLE face_groups (
    id         INTEGER PRIMARY KEY,
    model_id   TEXT NOT NULL,
    created_at TEXT NOT NULL,
    hidden     INTEGER NOT NULL DEFAULT 0
);

-- box and landmarks are fractions of the oriented image; landmarks is a JSON list of
-- 10 numbers (5 points). embedding is float16 little-endian, L2-normalised.
CREATE TABLE faces (
    id         INTEGER PRIMARY KEY,
    photo_id   INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    model_id   TEXT NOT NULL,
    box_x      REAL NOT NULL,
    box_y      REAL NOT NULL,
    box_w      REAL NOT NULL,
    box_h      REAL NOT NULL,
    landmarks  TEXT NOT NULL,
    score      REAL NOT NULL,
    quality    REAL NOT NULL,
    embedding  BLOB NOT NULL,
    person_id  INTEGER REFERENCES people(id) ON DELETE SET NULL,
    assignment TEXT CHECK (assignment IN ('auto', 'confirmed')),
    group_id   INTEGER REFERENCES face_groups(id) ON DELETE SET NULL,
    hidden     INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

ALTER TABLE people ADD COLUMN cover_face_id INTEGER REFERENCES faces(id) ON DELETE SET NULL;

CREATE TABLE face_rejections (
    face_id    INTEGER NOT NULL REFERENCES faces(id) ON DELETE CASCADE,
    person_id  INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    PRIMARY KEY (face_id, person_id)
);

CREATE TABLE group_rejections (
    group_id  INTEGER NOT NULL REFERENCES face_groups(id) ON DELETE CASCADE,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    PRIMARY KEY (group_id, person_id)
);

-- One row per photo the model has looked at: the work list is the photos without one.
CREATE TABLE face_scans (
    photo_id   INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    model_id   TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('ok', 'error')),
    face_count INTEGER NOT NULL DEFAULT 0,
    error      TEXT,
    scanned_at TEXT NOT NULL,
    PRIMARY KEY (photo_id, model_id)
);

CREATE TABLE face_runs (
    id          INTEGER PRIMARY KEY,
    model_id    TEXT NOT NULL,
    kind        TEXT NOT NULL CHECK (kind IN ('detect', 'group')),
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    status      TEXT NOT NULL,
    photos      INTEGER NOT NULL DEFAULT 0,
    faces       INTEGER NOT NULL DEFAULT 0,
    errors      INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX idx_faces_photo_id ON faces(photo_id);
CREATE INDEX idx_faces_person_id ON faces(person_id);
CREATE INDEX idx_faces_model_group ON faces(model_id, group_id);
CREATE INDEX idx_face_rejections_person_id ON face_rejections(person_id);
"""


def _migration_8_faces(conn: sqlite3.Connection) -> None:
    _execute_script(conn, _FACES_SCHEMA)


def _migration_9_face_group_index(conn: sqlite3.Connection) -> None:
    # Applying a group step deletes emptied groups; without this, each one scans every face
    # twice (the query and ON DELETE SET NULL): minutes at 100,000 faces instead of seconds.
    _execute_script(conn, "CREATE INDEX idx_faces_group_id ON faces(group_id);")


def _migration_10_sidebar_collections(conn: sqlite3.Connection) -> None:
    _execute_script(
        conn,
        "ALTER TABLE photos ADD COLUMN favorite_override INTEGER "
        "CHECK (favorite_override IN (0, 1));\n"
        "ALTER TABLE albums ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0 "
        "CHECK (pinned IN (0, 1));\n"
        "CREATE INDEX idx_files_photo_first_seen ON files(photo_id, first_seen_at);",
    )


def _migration_11_pending_face_grouping(conn: sqlite3.Connection) -> None:
    # Reconsider eligible faces once after upgrading, including any missed after a clock change.
    conn.execute(
        "ALTER TABLE faces ADD COLUMN pending_grouping INTEGER NOT NULL DEFAULT 1 "
        "CHECK (pending_grouping IN (0, 1))"
    )


# MIGRATIONS[i] moves the schema from BASELINE_VERSION + i to BASELINE_VERSION + i + 1.
MIGRATIONS: list[Callable[[sqlite3.Connection], None]] = [
    _migration_8_faces,
    _migration_9_face_group_index,
    _migration_10_sidebar_collections,
    _migration_11_pending_face_grouping,
]
SCHEMA_VERSION = BASELINE_VERSION + len(MIGRATIONS)


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def migrate(conn: sqlite3.Connection, db_file: Path | None = None) -> int:
    """Create or upgrade the schema to :data:`SCHEMA_VERSION` and return the new version.

    An empty database gets :data:`_SCHEMA` directly. An existing database is backed up to
    ``<db_file>.bak`` before the first migration step.
    """
    current = schema_version(conn)
    if current > SCHEMA_VERSION:
        raise RuntimeError(
            f"Database schema version {current} is newer than this Imagory "
            f"(supports {SCHEMA_VERSION}). Please update Imagory."
        )
    if current == SCHEMA_VERSION:
        return current
    if current == 0:
        log.info("Creating database schema version %d", BASELINE_VERSION)
        with transaction(conn):
            _execute_script(conn, _SCHEMA)
            conn.execute(f"PRAGMA user_version = {BASELINE_VERSION}")
        current = BASELINE_VERSION
    elif current < BASELINE_VERSION:
        raise RuntimeError(f"Database schema version {current} is too old to migrate")
    elif db_file is not None:
        backup = Path(str(db_file) + ".bak")
        log.info("Backing up database to %s before migrating", backup)
        dest = sqlite3.connect(str(backup))
        try:
            conn.backup(dest)
        finally:
            dest.close()
    for version in range(current + 1, SCHEMA_VERSION + 1):
        log.info("Migrating database to schema version %d", version)
        with transaction(conn):
            MIGRATIONS[version - BASELINE_VERSION - 1](conn)
            conn.execute(f"PRAGMA user_version = {version}")
    return SCHEMA_VERSION


def set_aside_old_database(db_file: Path) -> Path | None:
    """Rename a database older than :data:`BASELINE_VERSION` (with its ``-wal`` and ``-shm``)
    to ``<name>.old-v<version>`` so a fresh one can be created. Nothing is deleted.

    Returns the new path, or None if the database is missing or not old.
    """
    if not db_file.is_file():
        return None
    conn = connect(db_file)
    try:
        version = schema_version(conn)
    finally:
        conn.close()
    if not 0 < version < BASELINE_VERSION:
        return None
    base = f"{db_file}.old-v{version}"
    target, n = Path(base), 1
    while target.exists():
        n += 1
        target = Path(f"{base}-{n}")
    for suffix in ("-wal", "-shm", ""):  # the main file last: it is what marks the library
        part = Path(f"{db_file}{suffix}")
        if part.exists():
            part.rename(f"{target}{suffix}")
    log.warning("Set aside the old database %s (schema version %d) as %s", db_file, version, target)
    return target


def open_database(db_file: Path) -> sqlite3.Connection:
    """Connect to the library database, creating or migrating it as needed.

    A database older than :data:`BASELINE_VERSION` is set aside first
    (:func:`set_aside_old_database`) and a fresh one is created.
    """
    set_aside_old_database(db_file)
    conn = connect(db_file)
    migrate(conn, db_file)
    return conn
