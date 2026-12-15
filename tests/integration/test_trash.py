"""A confirmed move preserves the bytes and updates the catalogue for each copy."""

import errno
import os
import shutil

import pytest

from imagory import db, paths, thumbs, trash
from imagory.scanner import Scanner
from tests.imaging import make_image


@pytest.fixture
def indexed_copies(library, tmp_path):
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    original = tmp_path / "first" / "photo.jpg"
    make_image(original)
    duplicate = tmp_path / "second" / original.name
    duplicate.parent.mkdir()
    shutil.copy2(original, duplicate)
    sources = [db.create_source(conn, str(p.parent), p.parent.name) for p in (original, duplicate)]
    for source in sources:
        Scanner(conn, source, paths.thumbs_dir(root), root, workers=1).run()
    [photo] = db.grid_photos(conn)
    yield conn, root, photo.photo_id, original, duplicate, sources
    conn.close()


def test_trash_all_copies_and_skip_on_rescan(indexed_copies):
    conn, root, photo_id, original, duplicate, sources = indexed_copies
    content = original.read_bytes()
    album_id = db.create_album(conn, "Keep the album")
    db.add_photos_to_album(conn, album_id, [photo_id])
    sidecar = original.with_suffix(".jpg.json")
    sidecar.write_text("{}")
    folder = paths.trash_dir(root)
    folder.mkdir()
    (folder / ".trash-photo.jpg").write_bytes(b"existing file")

    result = trash.move_to_trash(conn, root, [photo_id])

    assert result.moved == 2 and not result.errors
    assert not original.exists() and not duplicate.exists()
    assert sidecar.read_text() == "{}"
    assert (folder / ".trash-photo.jpg").read_bytes() == b"existing file"
    assert (folder / ".trash-photo (2).jpg").read_bytes() == content
    assert (folder / ".trash-photo (3).jpg").read_bytes() == content
    assert not db.grid_photos(conn)
    assert not db.filtered_grid_photos(conn, db.PhotoFilter(album_id=album_id))
    assert [album.id for album in db.list_albums(conn)] == [album_id]

    hidden = original.with_name(".trash-restored.jpg")
    shutil.copy2(folder / ".trash-photo (2).jpg", hidden)
    for source in sources:
        summary = Scanner(conn, source, paths.thumbs_dir(root), root, workers=1).run()
        assert summary.counts.found == summary.counts.missing == 0
    assert hidden.read_bytes() == content and not db.grid_photos(conn)


@pytest.mark.parametrize("copy_fails", [False, True])
def test_move_between_drives(indexed_copies, monkeypatch, copy_fails):
    conn, root, photo_id, original, duplicate, _ = indexed_copies
    content = duplicate.read_bytes()
    replace = os.replace

    def replace_on_same_drive(source, target):
        if source == duplicate:
            raise OSError(errno.EXDEV, "Different drive")
        replace(source, target)

    monkeypatch.setattr(trash.os, "replace", replace_on_same_drive)
    if copy_fails:

        def write_partial(src, dst):
            dst.write(src.read(5))
            raise OSError(errno.ENOSPC, "Disk full")

        monkeypatch.setattr(trash.shutil, "copyfileobj", write_partial)

    result = trash.move_to_trash(conn, root, [photo_id])

    assert not original.exists()
    folder = paths.trash_dir(root)
    assert (folder / ".trash-photo.jpg").read_bytes() == content
    if copy_fails:
        assert result.moved == 1 and "Disk full" in result.errors[0]
        assert duplicate.read_bytes() == content
        assert [p.relative_path for p in db.grid_photos(conn)] == [duplicate.name]
        assert sorted(p.name for p in folder.iterdir()) == [".trash-photo.jpg"]
    else:
        assert result.moved == 2 and not result.errors
        assert not duplicate.exists() and not db.grid_photos(conn)
        assert (folder / ".trash-photo (2).jpg").read_bytes() == content


def test_trash_uses_indexed_media_without_assuming_an_image_format(library, tmp_path):
    root = paths.ensure_library_dir()
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"indexed media")
    info = video.stat()
    digest = thumbs.hash_file(video)
    conn = db.open_database(paths.db_path(root))
    source = db.create_source(conn, str(tmp_path), "Media")
    db.insert_file(
        conn,
        source.id,
        db.FileRecord(
            video.name,
            info.st_size,
            info.st_mtime_ns,
            1,
            1,
            "VIDEO",
            "",
            "unknown",
            content_hash=digest,
        ),
        db.utc_now(),
    )
    [item] = db.grid_photos(conn)

    result = trash.move_to_trash(conn, root, [item.photo_id])

    assert result.moved == 1 and not result.errors
    assert not video.exists() and not db.grid_photos(conn)
    trashed = paths.trash_dir(root) / ".trash-clip.mp4"
    assert trashed.read_bytes() == b"indexed media"
    assert trash.preview_content_hash(trashed) == digest

    replacement = tmp_path / "replacement.mp4"
    replacement.write_bytes(b"changed media")  # same length as the indexed clip
    os.utime(replacement, ns=(info.st_atime_ns, info.st_mtime_ns))
    os.replace(replacement, trashed)
    assert trash.preview_content_hash(trashed) is None
    conn.close()


def test_trashing_a_duplicate_keeps_the_photo_and_album(indexed_copies):
    conn, root, photo_id, original, duplicate, _ = indexed_copies
    album_id = db.create_album(conn, "Trip")
    db.add_photos_to_album(conn, album_id, [photo_id])
    first, second = db.files_for_trash(conn, photo_id)

    refused = trash.move_to_trash(conn, root, [photo_id], copy_ids={first.id, second.id})
    assert refused.moved == 0 and refused.errors and original.exists() and duplicate.exists()

    # A keeper also has to exist on disk. A stale index must not let the last file move.
    saved = duplicate.with_name("saved.jpg")
    duplicate.rename(saved)
    refused = trash.move_to_trash(conn, root, [photo_id], copy_ids={first.id})
    assert refused.moved == 0 and refused.errors and original.exists()
    saved.rename(duplicate)

    result = trash.move_to_trash(conn, root, [photo_id], copy_ids={first.id})
    assert result.moved == 1 and not result.errors
    assert not original.exists() and duplicate.exists()
    [remaining] = db.filtered_grid_photos(conn, db.PhotoFilter(album_id=album_id))
    assert remaining.photo_id == photo_id
    assert db.files_for_trash(conn, photo_id) == [second]


def test_restore_returns_each_copy_to_its_source_without_overwriting(indexed_copies):
    conn, root, photo_id, original, duplicate, sources = indexed_copies
    content = original.read_bytes()
    modified = original.stat().st_mtime_ns
    assert trash.move_to_trash(conn, root, [photo_id]).moved == 2
    folder = paths.trash_dir(root)
    legacy = folder / ".trash-legacy.jpg"
    legacy.write_bytes(content)
    original.write_bytes(b"replacement")

    result = trash.restore_from_trash(
        conn, root, [".trash-photo.jpg", ".trash-photo (2).jpg", legacy.name]
    )

    assert result.moved == 1 and result.restored_sources == {sources[1].id}
    assert "already exists" in result.errors[0]
    assert "original location is unavailable" in result.errors[1]
    assert original.read_bytes() == b"replacement" and duplicate.read_bytes() == content
    assert legacy.exists() and (folder / ".trash-photo.jpg").exists()

    original.unlink()
    result = trash.restore_from_trash(conn, root, [".trash-photo.jpg"])
    assert result.moved == 1 and result.restored_sources == {sources[0].id}
    assert not result.errors and original.read_bytes() == content
    assert original.stat().st_mtime_ns == modified


@pytest.mark.parametrize("unlink_fails", [False, True])
def test_restore_to_a_relocated_source_across_drives(
    indexed_copies, tmp_path, monkeypatch, unlink_fails
):
    conn, root, photo_id, original, _, sources = indexed_copies
    new_root = tmp_path / "relocated"
    new_root.mkdir()
    target = new_root / original.name
    content = original.read_bytes()
    file, _ = db.files_for_trash(conn, photo_id)
    assert trash.move_to_trash(conn, root, [photo_id], copy_ids={file.id}).moved == 1
    db.relocate_source(conn, sources[0].id, str(new_root))
    name = ".trash-photo.jpg"
    trashed = paths.trash_dir(root) / name
    operation = "rename" if os.name == "nt" else "link"
    move = getattr(os, operation)

    def same_drive_only(source, dest, **kwargs):
        if source == trashed:
            raise OSError(errno.EXDEV, "Different drive")
        return move(source, dest, **kwargs)

    monkeypatch.setattr(trash.os, operation, same_drive_only)
    if unlink_fails:
        unlink = type(trashed).unlink

        def unlink_unless_trashed(path, *args, **kwargs):
            if path == trashed:
                raise PermissionError("File in use")
            return unlink(path, *args, **kwargs)

        monkeypatch.setattr(type(trashed), "unlink", unlink_unless_trashed)
    result = trash.restore_from_trash(conn, root, [name])

    assert result.moved == 1 and result.restored_sources == {sources[0].id}
    assert target.read_bytes() == content and not original.exists()
    if unlink_fails:
        assert "File in use" in result.errors[0]
        assert trashed.read_bytes() == content
    else:
        assert not result.errors and not trashed.exists()
