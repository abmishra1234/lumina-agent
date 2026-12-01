"""Person matting for scene compositing.

PP-HumanSeg (OpenCV Zoo, Apache-2.0) gives a coarse 192x192 person probability map;
a fast guided filter then snaps it to the photo's real edges (hair, shoulders, fingers)
so the cut-out blends instead of looking pasted. Runs in-process; no data leaves the
server. Falls back to the GrabCut subject matte when the model isn't installed.
"""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger("lumina.matting")

MODELS_DIR = Path(os.environ.get("FACE_MODELS_DIR", "/srv/models"))
SEG_MODEL = MODELS_DIR / "human_segmentation_pphumanseg_2023mar.onnx"
_local = threading.local()   # cv2.dnn nets are not thread-safe


def available() -> bool:
    return SEG_MODEL.is_file()


def _net():
    if not hasattr(_local, "net"):
        _local.net = cv2.dnn.readNetFromONNX(str(SEG_MODEL))
    return _local.net


def _person_prob(rgb: np.ndarray) -> np.ndarray | None:
    try:
        x = cv2.resize(rgb, (192, 192), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        x = (x - 0.5) / 0.5
        net = _net()
        net.setInput(x.transpose(2, 0, 1)[None])
        out = net.forward()[0]                       # (2, 192, 192): background, person (already softmaxed)
    except cv2.error as exc:
        log.warning("person segmentation failed: %s", exc)
        return None
    return np.clip(out[1], 0, 1).astype(np.float32)


def guided_filter(guide: np.ndarray, src: np.ndarray, radius: int, eps: float = 1e-3, scale: int = 4) -> np.ndarray:
    """Fast guided filter (He et al.): edge-aware smoothing of `src` following `guide` (both 0..1)."""
    h, w = guide.shape[:2]
    scale = max(1, min(scale, radius))
    gs = cv2.resize(guide, (w // scale, h // scale), interpolation=cv2.INTER_AREA) if scale > 1 else guide
    ps = cv2.resize(src, (w // scale, h // scale), interpolation=cv2.INTER_AREA) if scale > 1 else src
    r = max(1, radius // scale)
    box = lambda a: cv2.boxFilter(a, -1, (2 * r + 1, 2 * r + 1))  # noqa: E731
    mi, mp = box(gs), box(ps)
    var = box(gs * gs) - mi * mi
    cov = box(gs * ps) - mi * mp
    a = cov / (var + eps)
    b = mp - a * mi
    ma, mb = box(a), box(b)
    if scale > 1:
        ma = cv2.resize(ma, (w, h), interpolation=cv2.INTER_LINEAR)
        mb = cv2.resize(mb, (w, h), interpolation=cv2.INTER_LINEAR)
    return ma * guide + mb


def _fill_holes(prob: np.ndarray) -> np.ndarray:
    """Background "holes" fully enclosed by the person (shirt text, logos, a gap under an arm
    that doesn't reach the frame edge) become person, so the scene never shows through clothes."""
    h, w = prob.shape
    bg = (prob < 0.5).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(bg, connectivity=4)
    out = prob.copy()
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        touches_edge = x == 0 or y == 0 or x + bw >= w or y + bh >= h
        if not touches_edge and area < 0.02 * h * w:
            out[labels == i] = 1.0
    return out


def person_alpha(rgb: np.ndarray) -> np.ndarray:
    """Soft 0..1 alpha matte of the people in the photo."""
    h, w = rgb.shape[:2]
    prob = _person_prob(rgb) if available() else None
    if prob is not None:
        coarse = cv2.resize(prob, (w, h), interpolation=cv2.INTER_CUBIC)
    else:
        from app.skills.classical import subject_mask

        coarse = subject_mask(rgb)
    coarse = _fill_holes(np.clip(coarse, 0, 1).astype(np.float32))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    radius = max(4, int(max(h, w) / 90))
    alpha = guided_filter(gray, coarse, radius, eps=2e-3)
    alpha = guided_filter(gray, np.clip(alpha, 0, 1), max(2, radius // 3), eps=1e-3)   # second, finer pass for hair
    # edge refinement only belongs near the outline: the solid interior of the body is person
    core = cv2.erode((coarse > 0.5).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1,) * 2))
    alpha = np.maximum(alpha, core.astype(np.float32))
    alpha = np.clip((alpha - 0.1) / 0.8, 0, 1)
    return (alpha * alpha * (3 - 2 * alpha)).astype(np.float32)                       # smoothstep: crisp core, soft edge
