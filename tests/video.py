"""Generate small, playable video fixtures without invoking an external encoder."""

from pathlib import Path
from struct import pack


def make_video(path: Path, color: tuple[int, int, int] = (200, 30, 30)) -> Path:
    """Write an AVI with two uncompressed 16 × 16 frames at two frames per second."""
    width = height = 16
    frame = bytes(reversed(color)) * (width * height)  # 24-bit BGR, rows align to 4 bytes

    def chunk(tag: bytes, data: bytes) -> bytes:
        return tag + pack("<I", len(data)) + data + b"\0" * (len(data) % 2)

    main = pack(
        "<14I", 500_000, 2 * len(frame), 0, 0, 2, 0, 1, len(frame), width, height, 0, 0, 0, 0
    )
    stream = pack(
        "<4s4sIHHIIIIIIIIhhhh",
        b"vids",
        b"DIB ",
        0,
        0,
        0,
        0,
        1,
        2,
        0,
        2,
        len(frame),
        0,
        0,
        0,
        0,
        width,
        height,
    )
    bitmap = pack("<IiiHHIIiiII", 40, width, height, 1, 24, 0, len(frame), 0, 0, 0, 0)
    headers = chunk(
        b"LIST",
        b"hdrl"
        + chunk(b"avih", main)
        + chunk(b"LIST", b"strl" + chunk(b"strh", stream) + chunk(b"strf", bitmap)),
    )
    frames = chunk(b"LIST", b"movi" + 2 * chunk(b"00db", frame))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(chunk(b"RIFF", b"AVI " + headers + frames))
    return path
