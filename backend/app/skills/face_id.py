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


def _embedding(rgb: np.ndarray) -> np.ndarray | None:
    det, rec = _models()
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    scale = min(1.0, 1280 / max(bgr.shape[:2]))
    if scale < 1.0:
        bgr = cv2.resize(bgr, None, fx=scale, fy=scale)
    det.setInputSize((bgr.shape[1], bgr.shape[0]))
    _, faces = det.detect(bgr)
    if faces is None or len(faces) == 0:
        return None
    face = max(faces, key=lambda f: f[2] * f[3])   # largest face
    return rec.feature(rec.alignCrop(bgr, face))


def verify(selfie_rgb: np.ndarray, photo_rgb: np.ndarray) -> dict:
    """Return {"verified", "method", "confidence", "reason"}; never raises."""
    if not available():
        return {"verified": False, "method": "unavailable", "confidence": None, "reason": "models_missing"}
    try:
        a, b = _embedding(selfie_rgb), _embedding(photo_rgb)
    except cv2.error as exc:
        log.warning("face verification failed: %s", exc)
        return {"verified": False, "method": "unavailable", "confidence": None, "reason": "error"}
    if a is None or b is None:
        return {"verified": False, "method": "sface", "confidence": None,
                "reason": "no_face_in_selfie" if a is None else "no_face_in_photo"}
    _, rec = _models()
    cos = float(rec.match(a, b, cv2.FaceRecognizerSF_FR_COSINE))
    return {"verified": cos >= COSINE_SAME, "method": "sface", "confidence": round(cos, 3), "reason": None}
