"""Fetch the two face models and write them to extensions/faces/models/ (git-ignored).

Run at build time, never by the app or the helper (this is the only place that uses the network):

    uv run --group build python extensions/faces/build_models.py [--source FOLDER]

Each file is checked against a pinned SHA-256. With --source, files already in FOLDER are used
instead of downloading. YuNet's declared input shape is patched so ONNX Runtime accepts any image
size (docs/archive/face-spike-runtime.md, finding 1); its graph is size-agnostic.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import urllib.request
from pathlib import Path

import onnx

HELPER = Path(__file__).resolve().parent
MODELS = HELPER / "models"
ZOO = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"

YUNET = "face_detection_yunet_2023mar.onnx"
SFACE = "face_recognition_sface_2021dec.onnx"
DOWNLOADS = {  # file -> (zoo folder, SHA-256 of the original)
    YUNET: (
        "face_detection_yunet",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
    SFACE: (
        "face_recognition_sface",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(name: str, source: Path | None) -> Path:
    """The original file, checked against its pinned hash."""
    folder, expected = DOWNLOADS[name]
    if source is not None and (source / name).is_file():
        path = source / name
    else:
        path = MODELS / (name + ".download")
        MODELS.mkdir(exist_ok=True)
        urllib.request.urlretrieve(f"{ZOO}{folder}/{name}", path)  # noqa: S310
    if sha256(path) != expected:
        raise SystemExit(f"{name}: SHA-256 does not match the pinned value")
    return path


def patch_dynamic_shape(source: Path, destination: Path) -> None:
    """Write YuNet with the image height and width, and the output lengths, left open."""
    model = onnx.load(source)
    dims = model.graph.input[0].type.tensor_type.shape.dim
    dims[2].dim_param = "H"
    dims[3].dim_param = "W"
    for output in model.graph.output:
        output.type.tensor_type.shape.dim[1].dim_param = output.name + "_n"
    onnx.save(model, destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--source", type=Path, help="folder that already holds the original files")
    args = parser.parse_args()
    MODELS.mkdir(exist_ok=True)
    yunet = fetch(YUNET, args.source)
    patch_dynamic_shape(yunet, MODELS / YUNET)
    sface = fetch(SFACE, args.source)
    if sface != MODELS / SFACE:
        shutil.copyfile(sface, MODELS / SFACE)
    for leftover in MODELS.glob("*.download"):
        leftover.unlink()
    print(f"models written to {MODELS}")


if __name__ == "__main__":
    main()
