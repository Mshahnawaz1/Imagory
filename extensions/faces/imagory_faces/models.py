"""The one model the helper ships, and where its files are."""

from __future__ import annotations

import sys
from pathlib import Path

from imagory.faces import protocol

MODEL_ID = "yunet-2023mar+sface-2021dec"
MODEL_NAME = "YuNet + SFace"
LICENCE = "MIT (YuNet), Apache-2.0 (SFace)"
EMBEDDING_SIZE = 128
# Relative to the archive root (the folder that holds extension.json and models/).
YUNET_FILE = "models/face_detection_yunet_2023mar.onnx"
SFACE_FILE = "models/face_recognition_sface_2021dec.onnx"


def archive_root() -> Path:
    """The installed archive's root when frozen; the source folder (where build_models.py
    writes models/) otherwise."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent.parent
    return Path(__file__).resolve().parents[1]


def available_models(root: Path | None = None) -> tuple[protocol.ModelInfo, ...]:
    """The model for hello, listed only when both of its files are present."""
    root = root or archive_root()
    if not all((root / name).is_file() for name in (YUNET_FILE, SFACE_FILE)):
        return ()
    return (protocol.ModelInfo(MODEL_ID, EMBEDDING_SIZE, LICENCE),)
