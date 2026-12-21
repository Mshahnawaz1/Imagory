"""Starting the faces helper program and talking to it."""

from __future__ import annotations

import contextlib
import subprocess
from collections.abc import Callable
from pathlib import Path

from imagory.faces.protocol import (
    PROTOCOL_VERSION,
    Bye,
    Hello,
    HelloReply,
    ProtocolError,
    Reply,
    Request,
    decode_reply,
    encode,
    supports,
)

# No console window for the helper on Windows; 0 elsewhere.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


UNREADABLE_ANSWER = "The face recognition program gave an answer Imagory can't read."


class HelperError(Exception):
    """The helper could not start, or did not speak the protocol. The message is for the user."""


def hello(command: list[str], timeout: float = 15.0) -> HelloReply:
    """Start the helper, shake hands and let it exit; raise HelperError if that fails."""
    process = _start(command, stderr=subprocess.PIPE)
    try:
        out, err = process.communicate(
            encode(Hello(PROTOCOL_VERSION)) + encode(Bye()), timeout=timeout
        )
    except subprocess.TimeoutExpired as exc:
        process.kill()
        process.communicate()
        raise HelperError("The face recognition program did not answer.") from exc
    detail = (err.strip().splitlines() or [f"exit code {process.returncode}"])[-1]
    return _check_hello(_decode(out.partition("\n")[0], detail))


class Helper:
    """A helper running for one face run. Used from one thread; ``kill`` may come from another."""

    def __init__(
        self,
        command: list[str],
        log_path: Path,
        *,
        on_started: Callable[[Helper], None] | None = None,
    ) -> None:
        """Start the helper, sending its stderr to ``log_path``, and shake hands."""
        with log_path.open("ab") as log:
            self._process = _start(command, stderr=log)
        try:
            if on_started is not None:
                on_started(self)
            self.info = _check_hello(self._exchange(Hello(PROTOCOL_VERSION)))
        except HelperError:
            self.kill()
            raise

    def send(self, request: Request) -> None:
        try:
            self._process.stdin.write(encode(request))
            self._process.stdin.flush()
        except OSError as exc:
            raise HelperError(f"The face recognition program stopped: {exc}") from exc

    def receive(self) -> Reply:
        """Wait for the next reply; raise HelperError if the helper stops or breaks the protocol."""
        try:
            line = self._process.stdout.readline()
        except OSError as exc:
            raise HelperError(f"The face recognition program stopped: {exc}") from exc
        if not line:
            # The helper closed its output; give it a moment to report why.
            with contextlib.suppress(subprocess.TimeoutExpired):
                self._process.wait(timeout=2)
        return _decode(line, f"exit code {self._process.returncode}")

    def close(self, timeout: float = 10.0) -> None:
        """Ask the helper to exit, and kill it if it doesn't within ``timeout`` seconds."""
        try:
            self.send(Bye())
            self._process.wait(timeout)
        except (HelperError, subprocess.TimeoutExpired):
            self.kill()

    def kill(self) -> None:
        self._process.kill()
        self._process.wait()

    def _exchange(self, request: Request) -> Reply:
        self.send(request)
        return self.receive()


def _start(command: list[str], stderr) -> subprocess.Popen:
    try:
        return subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=stderr,
            text=True,
            encoding="utf-8",
            creationflags=_NO_WINDOW,
        )
    except OSError as exc:
        raise HelperError(f"The face recognition program could not start: {exc}") from exc


def _decode(line: str, detail: str) -> Reply:
    if not line.strip():
        raise HelperError(f"The face recognition program stopped without answering: {detail}")
    try:
        return decode_reply(line)
    except ProtocolError as exc:
        raise HelperError(UNREADABLE_ANSWER) from exc


def _check_hello(reply: Reply) -> HelloReply:
    if not isinstance(reply, HelloReply):
        raise HelperError(UNREADABLE_ANSWER)
    if not supports(reply):
        raise HelperError(
            f"This face recognition program speaks protocol {reply.protocol_min} to "
            f"{reply.protocol_max}, but this Imagory needs {PROTOCOL_VERSION}. "
            "Download the version that matches this Imagory."
        )
    return reply
