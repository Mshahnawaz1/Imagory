# Imagory faces helper

A separate program that Imagory starts for face recognition (plan: `docs/face-recognition.md`).
It speaks JSON lines on stdin and stdout, using the app's own `imagory/faces/protocol.py`
(one copy; the build bundles that module only, no Qt). It never opens the database or the network.

## Layout

- `imagory_faces/`: the helper (`__main__.py` is the protocol loop).
- `imagory-faces.spec`: PyInstaller `--onedir` spec.
- `package.py`: builds the helper and writes the extension archive.
- `models/`, `LICENSES/`: optional folders copied into the archive when they exist.
- `tests/`: `uv run pytest extensions/faces/tests`.

## Build

Run from the repository root, on the OS you are building for (PyInstaller does not cross-compile):

    uv run python extensions/faces/package.py

This writes `extensions/faces/dist/Imagory-Faces-<version>-<platform>.zip` (Windows) or `.tar.gz`
(Linux), with `extension.json` and SHA-256 hashes inside. `dist/` and `build/` are git-ignored.
Keep the version in `pyproject.toml` and `imagory_faces/__init__.py` the same (a test checks).
