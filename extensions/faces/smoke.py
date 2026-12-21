"""Smoke test of a built extension archive, as the app would use it (CI, and by hand).

Run from the repository root:  uv run python extensions/faces/smoke.py <archive>
Runs the app's own checks on the archive (`inspect_archive`), installs it into a temporary data
folder (`install`, which unpacks it, starts the helper and compares its version with the
manifest), verifies the installed files, then talks to the installed helper: hello, one `detect`
on a generated image, bye. Exits non-zero with a one-line reason on any failure. Uses only the
standard library and the app package (no Qt), and writes nothing outside a temporary folder.
"""

from __future__ import annotations

import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path

from imagory.faces import client, extension, protocol

BATCH_ID = 1
PHOTO_ID = 7


def png_bytes(width: int, height: int) -> bytes:
    """A plain grey PNG, made without Pillow so the test does not depend on what it tests."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)  # 8-bit greyscale
    rows = (b"\x00" + b"\x80" * width) * height  # a filter byte, then the pixels, per row
    data = zlib.compress(rows)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", data) + chunk(b"IEND", b"")
    )


def check_detected(reply: protocol.Reply) -> None:
    """Raise AssertionError unless ``reply`` answers our one-photo batch without an error."""
    assert isinstance(reply, protocol.Detected), f"expected a detect reply, got {reply!r}"
    assert reply.batch_id == BATCH_ID, f"batch id {reply.batch_id} instead of {BATCH_ID}"
    assert len(reply.items) == 1, f"{len(reply.items)} items for one photo"
    item = reply.items[0]
    assert item.photo_id == PHOTO_ID, f"photo id {item.photo_id} instead of {PHOTO_ID}"
    assert item.error is None, f"the helper could not read the image: {item.error}"


def run(archive: Path, work: Path) -> None:
    timings = []

    def done(name: str, started: float) -> None:
        timings.append(f"{name} {time.monotonic() - started:.1f}s")
        print(f"ok: {timings[-1]}", flush=True)

    started = time.monotonic()
    info = extension.inspect_archive(archive)
    manifest = info.manifest
    print(
        f"archive: {manifest.id} {manifest.version} for {manifest.platform}, "
        f"{info.unpacked_size / 1e6:.0f} MB unpacked, sha256 {info.archive_sha256}"
    )
    done("inspect", started)

    started = time.monotonic()
    installed = extension.install(archive, work / "data")
    done("install (unpack, hash check, hello)", started)

    started = time.monotonic()
    problems = extension.verify(installed)
    assert not problems, f"installed files that do not match the manifest: {problems}"
    command = extension.helper_command(installed)
    reply = client.hello(command)
    assert reply.helper_version == manifest.version, (
        f"hello says version {reply.helper_version}, the manifest says {manifest.version}"
    )
    assert protocol.supports(reply), "the helper does not speak this protocol version"
    model_id = manifest.models[0].id
    assert model_id in {m.id for m in reply.models}, f"hello does not list model {model_id}"
    done("verify, hello", started)

    started = time.monotonic()
    photo = work / "photo.png"
    photo.write_bytes(png_bytes(64, 64))
    item = protocol.DetectItem(PHOTO_ID, str(photo), "0" * 32)
    request = protocol.Detect(BATCH_ID, model_id, 1024, str(work / "crops"), (item,))
    helper = client.Helper(command, work / "helper.log")
    try:
        helper.send(request)
        check_detected(helper.receive())
    finally:
        helper.close()
    done("detect", started)
    print("smoke test passed: " + ", ".join(timings))


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: smoke.py <extension archive>")
    with tempfile.TemporaryDirectory(prefix="imagory-faces-smoke-") as folder:
        try:
            run(Path(sys.argv[1]).resolve(), Path(folder))
        except (extension.ExtensionError, client.HelperError, AssertionError, OSError) as exc:
            log = Path(folder) / "helper.log"
            if log.is_file():
                print(log.read_text(errors="replace")[-2000:], file=sys.stderr)
            sys.exit(f"smoke test FAILED: {exc}")


if __name__ == "__main__":
    main()
