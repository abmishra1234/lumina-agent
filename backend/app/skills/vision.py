"""Classical computer-vision measurements used by the Detector and Critic.

These run fully in-process (the "device tier" of the reference implementation).
Production builds swap in quantised MUSIQ/NIQE and ArcFace-class ONNX packs via
the same functions; the contracts stay identical.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

import cv2
import numpy as np

_local = threading.local()   # CascadeClassifier is not thread-safe → one per thread


def _cascade() -> cv2.CascadeClassifier:
    if not hasattr(_local, "face"):
        _local.face = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    return _local.face


@dataclass
class Metrics:
    brightness: float      # 0..255 mean L
    contrast: float        # std of L
    shadows_clip: float    # fraction of pixels < 12
    highlights_clip: float # fraction of pixels > 245
    sharpness: float       # variance of Laplacian (normalised to 1MP)
    noise_sigma: float
    colorfulness: float    # Hasler–Süsstrunk
    cast: float            # channel imbalance 0..1
    cast_dir: str
    tilt_deg: float
    megapixels: float
    faces: list[tuple[int, int, int, int]]
    grayscale: bool

    def as_dict(self) -> dict:
        d = self.__dict__.copy()
        d["faces"] = [list(map(int, f)) for f in self.faces]
        return d


def detect_faces(rgb: np.ndarray) -> list[tuple[int, int, int, int]]:
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    scale = 800 / max(gray.shape)
    small = cv2.resize(gray, None, fx=scale, fy=scale) if scale < 1 else gray
    s = scale if scale < 1 else 1.0
    small = cv2.equalizeHist(small)
    found = _cascade().detectMultiScale(small, scaleFactor=1.1, minNeighbors=6, minSize=(36, 36))
    faces = [(int(x / s), int(y / s), int(w / s), int(h / s)) for (x, y, w, h) in found]
    return sorted(faces, key=lambda f: -f[2] * f[3])


def _noise_sigma(gray: np.ndarray) -> float:
    # Immerkaer fast noise estimation
    h, w = gray.shape
    k = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], dtype=np.float32)
    conv = cv2.filter2D(gray.astype(np.float32), -1, k)
    return float(np.sum(np.abs(conv)) * np.sqrt(0.5 * np.pi) / (6 * (w - 2) * (h - 2)))


def _tilt(gray: np.ndarray) -> float:
    edges = cv2.Canny(gray, 60, 160)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 360, threshold=120, minLineLength=gray.shape[1] // 4, maxLineGap=12)
    if lines is None:
        return 0.0
    angles = []
    for x1, y1, x2, y2 in lines[:, 0]:
        a = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        if abs(a) < 12:
            angles.append(a)
    if len(angles) < 3:
        return 0.0
    return float(np.median(angles))


def measure(rgb: np.ndarray) -> Metrics:
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    L = lab[..., 0].astype(np.float32) * (255 / 255)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    mp = rgb.shape[0] * rgb.shape[1] / 1e6
    small = cv2.resize(gray, (1000, int(1000 * gray.shape[0] / gray.shape[1]))) if gray.shape[1] > 1000 else gray
    sharp = float(cv2.Laplacian(small, cv2.CV_64F).var())
    r, g, b = [rgb[..., i].astype(np.float32) for i in range(3)]
    rg, yb = r - g, 0.5 * (r + g) - b
    colorful = float(np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2))
    means = np.array([r.mean(), g.mean(), b.mean()])
    cast = float((means.max() - means.min()) / (means.mean() + 1e-6))
    cast_dir = ["red/warm", "green", "blue/cool"][int(np.argmax(means))]
    gray_like = float(np.mean(np.abs(r - g)) + np.mean(np.abs(g - b))) < 4.0
    return Metrics(
        brightness=float(L.mean()),
        contrast=float(L.std()),
        shadows_clip=float((gray < 12).mean()),
        highlights_clip=float((gray > 245).mean()),
        sharpness=sharp,
        noise_sigma=_noise_sigma(small),
        colorfulness=colorful,
        cast=cast,
        cast_dir=cast_dir,
        tilt_deg=_tilt(small),
        megapixels=mp,
        faces=detect_faces(rgb),
        grayscale=gray_like,
    )


def quality_score(rgb: np.ndarray) -> float:
    """No-reference quality proxy in 0..100 (exposure, contrast, sharpness, noise, colour)."""
    m = measure(rgb)
    expo = 1 - min(abs(m.brightness - 128) / 128, 1)
    contrast = min(m.contrast / 60, 1)
    sharp = min(np.log1p(m.sharpness) / np.log1p(800), 1)
    noise = 1 - min(m.noise_sigma / 12, 1)
    colour = min(m.colorfulness / 60, 1)
    clip = 1 - min((m.shadows_clip + m.highlights_clip) * 4, 1)
    score = 100 * (0.24 * expo + 0.16 * contrast + 0.22 * sharp + 0.14 * noise + 0.12 * colour + 0.12 * clip)
    return round(float(score), 1)


def _face_crop(rgb: np.ndarray, face: tuple[int, int, int, int], size: int = 112) -> np.ndarray:
    x, y, w, h = face
    pad = int(0.15 * w)
    crop = rgb[max(0, y - pad): y + h + pad, max(0, x - pad): x + w + pad]
    g = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    g = cv2.resize(g, (size, size))
    g = cv2.equalizeHist(g)               # lighting-invariant
    return cv2.GaussianBlur(g, (0, 0), 2.2).astype(np.float32)   # suppress sensor noise; keep facial structure


def _iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ix = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / float(a[2] * a[3] + b[2] * b[3] - inter + 1e-6)


def identity_similarity(orig: np.ndarray, cand: np.ndarray) -> float | None:
    """Identity-preservation proxy (lighting-invariant structural correlation of face crops).

    Returns None when no face is present. Production: ArcFace-class embedding cosine.
    """
    f1 = detect_faces(orig)
    if not f1:
        return None
    sx, sy = cand.shape[1] / orig.shape[1], cand.shape[0] / orig.shape[0]
    f2 = detect_faces(cand)
    x, y, w, h = f1[0]
    target = (int(x * sx), int(y * sy), int(w * sx), int(h * sy))
    # Tone/colour edits don't move faces, but the detector's box jitters with brightness
    # (and can lock onto a false "face" on small photos), so compare at the original
    # location; when the detector finds the face elsewhere (crop, straighten, outpaint)
    # compare there too and keep the better match. A genuinely changed or vanished face
    # scores low at both.
    boxes = [target]
    if f2:
        near = min(f2, key=lambda f: abs(f[0] - target[0]) + abs(f[1] - target[1]))
        if _iou(near, target) < 0.6:
            boxes.append(near)
    a = _face_crop(orig, f1[0])
    ga = cv2.Sobel(a, cv2.CV_32F, 1, 0) + cv2.Sobel(a, cv2.CV_32F, 0, 1)
    ga = ga - ga.mean()
    best = -1.0
    for box in boxes:
        b = _face_crop(cand, box)
        gb = cv2.Sobel(b, cv2.CV_32F, 1, 0) + cv2.Sobel(b, cv2.CV_32F, 0, 1)   # gradients: robust to tone changes
        gb = gb - gb.mean()
        best = max(best, float((ga * gb).sum() / (np.linalg.norm(ga) * np.linalg.norm(gb) + 1e-6)))
    # map correlation (≈0.4 unrelated .. 1.0 identical) onto a cosine-like 0..1 scale
    return round(float(np.clip(0.55 + 0.45 * (best - 0.2) / 0.8, 0, 1)), 3)


def change_heatmap(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """RGB heat-map overlay of changed regions (FR-GAP-04)."""
    if a.shape != b.shape:
        b = cv2.resize(b, (a.shape[1], a.shape[0]))
    diff = cv2.absdiff(cv2.GaussianBlur(a, (9, 9), 0), cv2.GaussianBlur(b, (9, 9), 0)).mean(axis=2)
    diff = cv2.normalize(diff, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    heat = cv2.applyColorMap(diff, cv2.COLORMAP_INFERNO)[..., ::-1]
    return cv2.addWeighted(b, 0.55, heat, 0.45, 0)
