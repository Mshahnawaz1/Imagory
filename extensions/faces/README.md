# Offline face recognition for Imagory

Install the package for your platform in **Settings › Face recognition**, choose a source and start **Find faces**. Review the suggested groups in People and name the ones you recognize. [Installation and user guide](https://www.imagory.app/docs/face-recognition).

Imagory starts this helper locally when face recognition is needed.
It speaks JSON lines on stdin and stdout, using the app's own `imagory/faces/protocol.py`
(one copy; the build bundles that module only, no Qt). It never opens the database or the network.

## Layout

- `imagory_faces/`: the helper. `__main__.py` is the protocol loop; `models.py` (the model's id and
  files), `images.py` (decode), `recognition.py` (YuNet, SFace, alignment) and `detect.py` (a
  `detect` batch: decode threads, models, crops).
- `imagory-faces.spec`: PyInstaller `--onedir` spec.
- `package.py`: builds the helper and writes the extension archive.
- `build_models.py`: fetches the models into `models/` (git-ignored). The only code that uses the
  network, and only at build time.
- `licences/`: the YuNet and SFace licence texts. `package.py` adds the other `LICENSES/` files
  from the installed packages.
- `tests/`: `scripts/test.sh all` (runs with `--all-packages`), or
  `uv run --all-packages pytest extensions/faces/tests`. Without `--all-packages` the tests that
  need NumPy and ONNX Runtime are skipped. Tests marked `face_model` need `models/` and sample
  photos (`IMAGORY_FACE_SAMPLES=<folder>`); they skip without them.

## Build

Run from the repository root, on the OS you are building for (PyInstaller does not cross-compile).
First the models (`--source FOLDER` uses original files already there instead of downloading):

    uv run --package imagory-faces --group build python extensions/faces/build_models.py

Then the archive:

    uv run --package imagory-faces python extensions/faces/package.py

This writes `extensions/faces/dist/Imagory-Faces-<version>-<platform>.zip` (Windows) or `.tar.gz`
(Linux), with `extension.json` and SHA-256 hashes inside. `dist/` and `build/` are git-ignored.
Keep the version in `pyproject.toml` and `imagory_faces/__init__.py` the same (a test checks).

Then the checks CI runs (`.github/workflows/faces-build.yml`, which also writes `SHA256SUMS`):

    uv run --package imagory-faces python extensions/faces/offline_check.py
    uv run --package imagory-faces python extensions/faces/smoke.py extensions/faces/dist/<archive>

`offline_check.py` fails if network modules are bundled; `smoke.py` installs the archive with the
app's own checks into a temporary data folder and runs `hello` and one `detect`.

## What `detect` does

Per photo: decode from the original file (draft mode, EXIF orientation, longest edge `max_edge`),
YuNet finds faces (score 0.9 or more), each face is aligned to 112 x 112 and embedded by SFace
(128 values, L2-normalised, sent as float16), and a 160 px crop is written under `crops_dir`.
Boxes and landmarks are fractions of the oriented image. `quality` is the detector score, scaled
down in proportion for faces under 80 px on their shorter side in the decoded image. A photo that
fails gives an item with `error`; the batch goes on. Nothing is written except the crops.
