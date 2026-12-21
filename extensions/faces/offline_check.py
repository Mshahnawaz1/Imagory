"""Fail if the built helper bundles network code it does not need (privacy, plan "Privacy").

Run from the repository root, after package.py (needs PyInstaller, so use the helper's env):
    uv run --package imagory-faces python extensions/faces/offline_check.py

Looks at what PyInstaller packed: the module list of the frozen helper (build/.../PYZ-00.pyz) and
the files next to it (dist/.../_internal). What the Linux build holds, found 2026-11-28:
- `socket` stays. The standard library's `multiprocessing` and `concurrent.futures` import it and
  numpy's modules reach it too, but the helper never opens a connection. Its tests also replace
  `socket.socket` with a function that fails.
- `urllib.parse`, `urllib.error` and `urllib.response` stay: string handling, no connections.
- Without the spec's excludes, `ssl`, `http`, `urllib.request`, `ftplib`, `xmlrpc` and `asyncio`
  came in through `concurrent.futures.process`, numpy's `lib._datasource` and Pillow. The spec now
  excludes them, so they are the deny-list below. `_ssl` and OpenSSL's libssl are on it as files
  (on Windows `_ssl.pyd` and `libssl-*.dll`; Linux has `_ssl` built into the Python library, so
  `ssl` being out of the module list is what proves it there). `_hashlib` and libcrypto are not
  on it: they only hash.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable
from pathlib import Path

HELPER = Path(__file__).resolve().parent

# Top-level modules, and what is below them, that are network clients or servers.
FORBIDDEN_MODULES = frozenset(
    {
        *("ssl", "http", "urllib.request", "ftplib", "smtplib", "imaplib", "poplib", "nntplib"),
        *("telnetlib", "xmlrpc", "socketserver", "asyncio", "webbrowser", "wsgiref", "cgi"),
        *("requests", "urllib3", "certifi", "httpx", "aiohttp"),
    }
)
FORBIDDEN_FILES = re.compile(r"^(_ssl\b|libssl)", re.IGNORECASE)


def forbidden_modules(modules: Iterable[str]) -> list[str]:
    """The modules that are on the deny-list or inside a package that is, sorted."""

    def listed(name: str) -> bool:
        parts = name.split(".")
        return any(".".join(parts[:i]) in FORBIDDEN_MODULES for i in range(1, len(parts) + 1))

    return sorted(name for name in modules if listed(name))


def forbidden_files(names: Iterable[str]) -> list[str]:
    """The file names (not paths) of OpenSSL or the ssl extension module, sorted."""
    return sorted(name for name in names if FORBIDDEN_FILES.match(name))


def packed_modules(pyz: Path) -> list[str]:
    from PyInstaller.archive.readers import ZlibArchiveReader  # only the build environment has it

    return list(ZlibArchiveReader(str(pyz)).toc)


def main() -> None:
    pyz = HELPER / "build" / "imagory-faces" / "PYZ-00.pyz"
    dists = sorted((HELPER / "dist").glob("Imagory-Faces-*/imagory-faces"))
    if not pyz.is_file() or len(dists) != 1:
        sys.exit(
            f"offline check: run package.py first (found {pyz.is_file()=}, {len(dists)} builds)"
        )
    modules = packed_modules(pyz)
    file_names = [p.name for p in dists[0].rglob("*") if p.is_file()]
    bad = forbidden_modules(modules) + forbidden_files(file_names)
    print(f"offline check: {len(modules)} modules and {len(file_names)} files in the helper")
    if bad:
        sys.exit("offline check FAILED, network code in the helper: " + ", ".join(bad))
    print("offline check passed")


if __name__ == "__main__":
    main()
