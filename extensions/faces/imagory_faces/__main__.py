"""Protocol loop: one JSON line in, one JSON line out. stdout is the protocol, so log to stderr."""

from __future__ import annotations

import argparse
import gc
import logging
import os
import sys
from dataclasses import dataclass, field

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


def worker_threads(argv: list[str] | None = None) -> int:
    """The ``--threads N`` option (the app halves it for Low impact), else CPU count minus
    one; at least one."""
    parser = argparse.ArgumentParser(prog="imagory-faces")
    parser.add_argument("--threads", type=int, default=(os.cpu_count() or 2) - 1)
    return max(1, parser.parse_args(argv).threads)


def hello_reply(threads: int) -> protocol.HelloReply:
    return protocol.HelloReply(
        helper_version=__version__,
        protocol_min=protocol.PROTOCOL_VERSION,
        protocol_max=protocol.PROTOCOL_VERSION,
        models=models.available_models(),
        threads=threads,
    )


@dataclass
class Waiting:
    """A ``Cluster`` or ``Similar`` collecting its faces until ``FacesEnd``."""

    request: protocol.Cluster | protocol.Similar
    faces: list[protocol.FaceVector] = field(default_factory=list)
    done: bool = False


def collect(waiting: Waiting | None, message: protocol.FaceChunk | protocol.FacesEnd):
    """Add a chunk to the request being collected, or mark it complete. A message that
    doesn't belong to it is logged and the request dropped (returns None)."""
    if waiting is None or waiting.request.request_id != message.request_id:
        log.warning("dropped a request: unexpected %s", type(message).__name__)
        return None
    if isinstance(message, protocol.FacesEnd):
        waiting.done = True
    else:
        waiting.faces.extend(message.faces)
    return waiting


def answer(waiting: Waiting) -> protocol.Clustered | protocol.Ranked:
    from imagory_faces import cluster  # loads numpy

    if isinstance(waiting.request, protocol.Cluster):
        return cluster.cluster(waiting.request, waiting.faces)
    return cluster.rank(waiting.request, waiting.faces)


def main(argv: list[str] | None = None) -> int:
    threads = worker_threads(argv)
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        lower_priority()
    except OSError as exc:
        log.warning("could not lower priority: %s", exc)
    detector = None
    waiting: Waiting | None = None
    for line in sys.stdin:
        try:
            request = protocol.decode_request(line)
        except protocol.ProtocolError as exc:
            log.warning("skipped message: %s", exc)
            continue
        if isinstance(request, protocol.Bye):
            return 0
        reply = None
        if isinstance(request, protocol.Detect):
            if detector is None:  # numpy and ONNX Runtime load only when there is work for them
                from imagory_faces.detect import Detector

                detector = Detector(threads)
            reply = detector.run(request)
        elif isinstance(request, protocol.Cluster | protocol.Similar):
            waiting = Waiting(request)
        elif isinstance(request, protocol.FaceChunk | protocol.FacesEnd):
            waiting = collect(waiting, request)
            if waiting and waiting.done:
                detector = None  # let go of the models: grouping needs the memory
                gc.collect()
                reply = answer(waiting)
                waiting = None
        else:
            reply = hello_reply(threads)
        if reply is not None:
            sys.stdout.write(protocol.encode(reply))
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
