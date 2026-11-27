"""Starting the faces helper program and talking to it."""

from __future__ import annotations

import subprocess

from imagory.faces.protocol import (
    PROTOCOL_VERSION,
    Bye,
    Hello,
    HelloReply,
    ProtocolError,
    decode_reply,
    encode,
    supports,
)

# No console window for the helper on Windows; 0 elsewhere.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class HelperError(Exception):
    """The helper could not start, or did not speak the protocol. The message is for the user."""


def hello(command: list[str], timeout: float = 15.0) -> HelloReply:
    """Start the helper, shake hands and let it exit; raise HelperError if that fails."""
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            creationflags=_NO_WINDOW,
        )
    except OSError as exc:
        raise HelperError(f"The face recognition program could not start: {exc}") from exc
    try:
        out, err = process.communicate(
            encode(Hello(PROTOCOL_VERSION)) + encode(Bye()), timeout=timeout
        )
    except subprocess.TimeoutExpired as exc:
        process.kill()
        process.communicate()
        raise HelperError("The face recognition program did not answer.") from exc
    first_line = out.partition("\n")[0]
    if not first_line:
        detail = err.strip().splitlines()[-1:] or [f"exit code {process.returncode}"]
        raise HelperError(f"The face recognition program stopped without answering: {detail[0]}")
    try:
        reply = decode_reply(first_line)
    except ProtocolError as exc:
        raise HelperError(
            "The face recognition program gave an answer Imagory can't read."
        ) from exc
    if not supports(reply):
        raise HelperError(
            f"This face recognition program speaks protocol {reply.protocol_min} to "
            f"{reply.protocol_max}, but this Imagory needs {PROTOCOL_VERSION}. "
            "Download the version that matches this Imagory."
        )
    return reply
