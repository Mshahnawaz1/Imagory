"""Protocol loop: one JSON line in, one JSON line out. stdout is the protocol, so log to stderr."""

from __future__ import annotations

import logging
import os
import sys

from imagory.faces import protocol
from imagory_faces import __version__, models

log = logging.getLogger("imagory_faces")


def lower_priority() -> None:
    """Run below normal priority so the computer stays usable during a long run."""
    if sys.platform == "win32":
        import ctypes

        below_normal = 0x00004000
        ctypes.windll.kernel32.SetPriorityClass(
            ctypes.windll.kernel32.GetCurrentProcess(), below_normal
        )
    else:
        os.nice(10)


def worker_threads() -> int:
    """CPU count minus one, at least one."""
    return max(1, (os.cpu_count() or 2) - 1)


def hello_reply() -> protocol.HelloReply:
    return protocol.HelloReply(
        helper_version=__version__,
        protocol_min=protocol.PROTOCOL_VERSION,
        protocol_max=protocol.PROTOCOL_VERSION,
        models=models.available_models(),
        threads=worker_threads(),
    )


def main() -> int:
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        lower_priority()
    except OSError as exc:
        log.warning("could not lower priority: %s", exc)
    detector = None
    for line in sys.stdin:
        try:
            request = protocol.decode_request(line)
        except protocol.ProtocolError as exc:
            log.warning("skipped message: %s", exc)
            continue
        if isinstance(request, protocol.Bye):
            return 0
        if isinstance(request, protocol.Detect):
            if detector is None:  # numpy and ONNX Runtime load only when there is work for them
                from imagory_faces.detect import Detector

                detector = Detector(worker_threads())
            reply = detector.run(request)
        else:
            reply = hello_reply()
        sys.stdout.write(protocol.encode(reply))
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
