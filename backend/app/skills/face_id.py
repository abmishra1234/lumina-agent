"""Local face verification (same-person check) with OpenCV YuNet + SFace.

Runs fully in-process: no photo or biometric data leaves the server. Models are
downloaded at image build time (see backend/Dockerfile) into FACE_MODELS_DIR.
"""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger("lumina.face_id")

MODELS_DIR = Path(os.environ.get("FACE_MODELS_DIR", "/srv/models"))
DETECTOR = MODELS_DIR / "face_detection_yunet_2023mar.onnx"
RECOGNIZER = MODELS_DIR / "face_recognition_sface_2021dec.onnx"
COSINE_SAME = 0.363          # SFace reference threshold (LFW) for "same identity"

_local = threading.local()   # cv2 DNN objects are not thread-safe → one per thread


def available() -> bool:
    return DETECTOR.is_file() and RECOGNIZER.is_file()


def _models():
    if not hasattr(_local, "det"):
        _local.det = cv2.FaceDetectorYN.create(str(DETECTOR), "", (320, 320), 0.8, 0.3, 5000)
        _local.rec = cv2.FaceRecognizerSF.create(str(RECOGNIZER), "")
    return _local.det, _local.rec


def _embeddings(rgb: np.ndarray) -> tuple[list[np.ndarray], int] | None:
    """Embeddings of the largest face, as captured and mirrored (front cameras often save mirrored selfies)."""
    det, rec = _models()
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    scale = min(1.0, 1280 / max(bgr.shape[:2]))
    if scale < 1.0:
        bgr = cv2.resize(bgr, None, fx=scale, fy=scale)
    out = []
    for img in (bgr, cv2.flip(bgr, 1)):
        det.setInputSize((img.shape[1], img.shape[0]))
        _, faces = det.detect(img)
        if faces is None or len(faces) == 0:
            continue
        face = max(faces, key=lambda f: f[2] * f[3])   # largest face
        out.append((rec.feature(rec.alignCrop(img, face)), int(face[2])))
    if not out:
        return None
    return [e for e, _ in out], out[0][1]


def landmarks(rgb: np.ndarray) -> list[dict] | None:
    """Faces with eye/mouth positions from YuNet, largest first; None when the model isn't installed."""
    if not available():
        return None
    try:
        det, _ = _models()
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        scale = min(1.0, 1280 / max(bgr.shape[:2]))
        small = cv2.resize(bgr, None, fx=scale, fy=scale) if scale < 1.0 else bgr
        det.setInputSize((small.shape[1], small.shape[0]))
        _, faces = det.detect(small)
    except cv2.error as exc:
        log.warning("landmark detection failed: %s", exc)
        return None
    if faces is None:
        return []
    out = []
    for f in sorted(faces, key=lambda f: -f[2] * f[3]):
        f = f[:14] / scale
        # YuNet order: box(4), right eye, left eye, nose tip, right mouth corner, left mouth corner
        out.append({"box": tuple(int(v) for v in f[:4]), "eyes": ((f[4], f[5]), (f[6], f[7])),
                    "mouth": ((f[10] + f[12]) / 2, (f[11] + f[13]) / 2), "mouth_w": abs(f[12] - f[10])})
    return out


def verify(selfie_rgb: np.ndarray, photo_rgb: np.ndarray) -> dict:
    """Return {"verified", "method", "confidence", "reason"}; never raises."""
    if not available():
        return {"verified": False, "method": "unavailable", "confidence": None, "reason": "models_missing"}
    try:
        a, b = _embeddings(selfie_rgb), _embeddings(photo_rgb)
    except cv2.error as exc:
        log.warning("face verification failed: %s", exc)
        return {"verified": False, "method": "unavailable", "confidence": None, "reason": "error"}
    if a is None or b is None:
        log.info("likeness: no face in %s", "selfie" if a is None else "photo")
        return {"verified": False, "method": "sface", "confidence": None,
                "reason": "no_face_in_selfie" if a is None else "no_face_in_photo"}
    _, rec = _models()
    # mirror-tolerant: best match of the photo against the selfie as captured or flipped
    cos = max(float(rec.match(ea, eb, cv2.FaceRecognizerSF_FR_COSINE)) for ea in a[0] for eb in b[0][:1])
    log.info("likeness: cosine=%.3f threshold=%.3f selfie_face_px=%d photo_face_px=%d", cos, COSINE_SAME, a[1], b[1])
    return {"verified": cos >= COSINE_SAME, "method": "sface", "confidence": round(cos, 3), "reason": None}
