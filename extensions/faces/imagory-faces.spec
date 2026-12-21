# PyInstaller spec for the faces helper. Build with:  uv run python extensions/faces/package.py
# Produces a --onedir folder, dist/imagory-faces/ (imagory-faces.exe on Windows).

from pathlib import Path

HELPER = Path(SPECPATH)
REPO = HELPER.parent.parent

a = Analysis(
    [str(HELPER / "imagory_faces" / "__main__.py")],
    # imagory.faces.protocol is the one shared module. Importing it runs imagory/__init__.py and
    # imagory/faces/__init__.py, which are both docstring and version only: no Qt comes along.
    pathex=[str(REPO), str(HELPER)],
    binaries=[],
    datas=[],
    hiddenimports=["imagory.faces.crops"],
    # The last line is the network code the helper never uses (docs/face-recognition.md,
    # "Privacy"); offline_check.py fails the build if any of it comes back. `socket` stays: the
    # standard library's multiprocessing imports it, and nothing here opens a connection.
    excludes=["tkinter", "unittest", "pydoc", "pytest", "PySide6", "shiboken6"]
    + ["ssl", "http", "urllib.request", "ftplib", "xmlrpc", "asyncio", "smtplib"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="imagory-faces", console=True)
coll = COLLECT(exe, a.binaries, a.datas, name="imagory-faces")
