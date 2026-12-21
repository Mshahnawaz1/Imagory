"""YuNet face detection and SFace embeddings on ONNX Runtime and NumPy.

Ported from spike S1's pipeline A (docs/archive/face-spike-runtime.md), which matches OpenCV's
``FaceDetectorYN`` and ``FaceRecognizerSF`` (same boxes, embedding cosine 0.9995 or better).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnxruntime
from PIL import Image

SCORE_THRESHOLD = 0.9
NMS_THRESHOLD = 0.3
TOP_K = 5000
ALIGNED_SIZE = 112
# SFace's reference landmarks (left eye, right eye, nose, left and right mouth corner) in a
# 112 x 112 aligned face.
TEMPLATE = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    dtype=np.float64,
)


@dataclass(frozen=True)
class Detection:
    """A face in pixels of the image it was found in."""

    box: tuple[float, float, float, float]  # x, y, width, height
    landmarks: np.ndarray  # shape (5, 2)
    score: float


def nms(boxes: np.ndarray, scores: np.ndarray, threshold: float) -> list[int]:
    """Greedy non-maximum suppression on x, y, w, h boxes, highest score first."""
    order = np.argsort(-scores)[:TOP_K]
    x1, y1 = boxes[:, 0], boxes[:, 1]
    x2, y2 = x1 + boxes[:, 2], y1 + boxes[:, 3]
    areas = boxes[:, 2] * boxes[:, 3]
    keep = []
    while order.size:
        i = order[0]
        keep.append(int(i))
        rest = order[1:]
        width = np.maximum(0, np.minimum(x2[i], x2[rest]) - np.maximum(x1[i], x1[rest]))
        height = np.maximum(0, np.minimum(y2[i], y2[rest]) - np.maximum(y1[i], y1[rest]))
        overlap = width * height
        order = rest[overlap / (areas[i] + areas[rest] - overlap) <= threshold]
    return keep


def similarity_transform(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """The 2 x 3 matrix of the least-squares similarity transform from ``src`` to ``dst``
    (Umeyama's method), both arrays of shape (n, 2)."""
    src_mean, dst_mean = src.mean(0), dst.mean(0)
    src_centred, dst_centred = src - src_mean, dst - dst_mean
    covariance = dst_centred.T @ src_centred / len(src)
    u, d, vt = np.linalg.svd(covariance)
    sign = np.eye(2)
    if np.linalg.det(covariance) < 0:
        sign[1, 1] = -1
    rotation = u @ sign @ vt
    scale = (d * np.diag(sign)).sum() / src_centred.var(0).sum()
    matrix = np.zeros((2, 3))
    matrix[:, :2] = scale * rotation
    matrix[:, 2] = dst_mean - scale * rotation @ src_mean
    return matrix


def align(image: Image.Image, landmarks: np.ndarray) -> np.ndarray:
    """The face as a 112 x 112 RGB array, with its landmarks moved onto ``TEMPLATE``."""
    matrix = similarity_transform(landmarks.astype(np.float64), TEMPLATE)
    inverse = np.linalg.inv(np.vstack([matrix, [0, 0, 1]]))[:2]
    # Pillow puts pixel (0, 0) at [0, 1) and OpenCV at 0. Shifting by half a pixel on each side
    # makes this match OpenCV's alignCrop; without it embeddings drift to cosine 0.97.
    inverse[:, 2] += 0.5 - 0.5 * inverse[:, :2].sum(axis=1)
    aligned = image.transform(
        (ALIGNED_SIZE, ALIGNED_SIZE), Image.AFFINE, tuple(inverse.reshape(-1)), Image.BILINEAR
    )
    return np.asarray(aligned)


class FaceEngine:
    """Both models, loaded once. ``threads`` is ONNX Runtime's intra-op thread count."""

    def __init__(self, yunet: Path, sface: Path, threads: int) -> None:
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        providers = ["CPUExecutionProvider"]
        self._detector = onnxruntime.InferenceSession(str(yunet), options, providers=providers)
        self._recognizer = onnxruntime.InferenceSession(str(sface), options, providers=providers)

    def detect(self, image: Image.Image) -> list[Detection]:
        """Faces in the image, best first."""
        width, height = image.size
        padded_w, padded_h = (width + 31) // 32 * 32, (height + 31) // 32 * 32
        blob = np.zeros((1, 3, padded_h, padded_w), np.float32)
        blob[0, :, :height, :width] = np.asarray(image)[:, :, ::-1].transpose(2, 0, 1)  # BGR
        out = self._detector.run(None, {"input": blob})
        rows = []
        for level, stride in enumerate((8, 16, 32)):
            rows.extend(self._level_rows(out, level, stride, padded_w, padded_h))
        if not rows:
            return []
        rows = np.concatenate(rows)
        return [
            Detection(tuple(map(float, row[:4])), row[4:14].reshape(5, 2), float(row[14]))
            for row in rows[nms(rows[:, :4], rows[:, 14], NMS_THRESHOLD)]
        ]

    @staticmethod
    def _level_rows(out: list, level: int, stride: int, padded_w: int, padded_h: int) -> list:
        """Decode one detector output level into rows of x, y, w, h, 5 landmarks, score."""
        cls, obj, bbox, kps = out[level], out[3 + level], out[6 + level], out[9 + level]
        columns = padded_w // stride
        index = np.arange((padded_h // stride) * columns)
        col, row = index % columns, index // columns
        score = np.sqrt(np.clip(cls[0, :, 0], 0, 1) * np.clip(obj[0, :, 0], 0, 1))
        keep = score >= SCORE_THRESHOLD
        if not keep.any():
            return []
        box, points, col, row, score = (
            bbox[0][keep],
            kps[0][keep],
            col[keep],
            row[keep],
            score[keep],
        )
        centre_x, centre_y = (col + box[:, 0]) * stride, (row + box[:, 1]) * stride
        box_w, box_h = np.exp(box[:, 2]) * stride, np.exp(box[:, 3]) * stride
        result = np.zeros((len(score), 15), np.float32)
        result[:, 0], result[:, 1] = centre_x - box_w / 2, centre_y - box_h / 2
        result[:, 2], result[:, 3] = box_w, box_h
        for j in range(5):
            result[:, 4 + 2 * j] = (points[:, 2 * j] + col) * stride
            result[:, 5 + 2 * j] = (points[:, 2 * j + 1] + row) * stride
        result[:, 14] = score
        return [result]

    def embed(self, image: Image.Image, detection: Detection) -> np.ndarray:
        """The face's SFace embedding: 128 float32 values, L2-normalised."""
        blob = align(image, detection.landmarks).transpose(2, 0, 1)[None].astype(np.float32)
        embedding = self._recognizer.run(None, {"data": blob})[0][0]
        return embedding / np.linalg.norm(embedding)
