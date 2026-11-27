"""A stand-in for the faces helper in tests: speaks the protocol and needs no model.

Run as ``python fake_faces_helper.py [mode]``. Modes: ``ok`` (default), ``old`` (answers with a
protocol range the app doesn't speak), ``silent`` (exits without answering), ``garbage``
(answers with a line that isn't JSON).

The helper reports ``FAKE_VERSION``, or the ``FAKE_FACES_VERSION`` environment variable when it
is set, so a test can build an archive whose helper reports another version.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from imagory.faces import protocol

FAKE_VERSION = "0.0.0-fake"
FAKE_MODEL = protocol.ModelInfo(id="fake-model", embedding_size=128, licence="MIT")


def command(mode: str = "ok") -> list[str]:
    """The command line that starts this fake helper."""
    return [sys.executable, str(Path(__file__).resolve()), mode]


def main(mode: str) -> int:
    if mode == "silent":
        return 3
    for line in sys.stdin:
        request = protocol.decode_request(line)
        if isinstance(request, protocol.Bye):
            return 0
        if mode == "garbage":
            sys.stdout.write("not json\n")
        else:
            low, high = (99, 99) if mode == "old" else (1, protocol.PROTOCOL_VERSION)
            version = os.environ.get("FAKE_FACES_VERSION", FAKE_VERSION)
            reply = protocol.HelloReply(version, low, high, (FAKE_MODEL,), threads=1)
            sys.stdout.write(protocol.encode(reply))
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "ok"))
