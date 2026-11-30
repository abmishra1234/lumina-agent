"""Device-tier skill implementations (OpenCV/NumPy, no network).

Every handler: (rgb uint8 HxWx3, strength 0..1, params) -> rgb uint8.
"""
from __future__ import annotations

from collections.abc import Callable

import cv2
import numpy as np

from app.skills.vision import detect_faces, measure

Handler = Callable[[np.ndarray, float, dict], np.ndarray]


def _blend(a: np.ndarray, b: np.ndarray, t: float) -> np.ndarray:
    return cv2.addWeighted(a, 1 - t, b, t, 0)


# ---------------------------------------------------------------- masks ----
def face_mask(rgb: np.ndarray, grow: float = 0.35) -> np.ndarray:
    m = np.zeros(rgb.shape[:2], np.float32)
    for x, y, w, h in detect_faces(rgb):
        cx, cy = x + w // 2, y + h // 2
        cv2.ellipse(m, (cx, cy), (int(w * (0.5 + grow / 2)), int(h * (0.62 + grow / 2))), 0, 0, 360, 1.0, -1)
    return cv2.GaussianBlur(m, (0, 0), max(rgb.shape[:2]) / 120)


_MASK_CACHE: dict[str, np.ndarray] = {}


def subject_mask(rgb: np.ndarray) -> np.ndarray:
    """GrabCut subject matte (cached per image content — several skills share it)."""
    import hashlib

    key = hashlib.blake2b(cv2.resize(rgb, (64, 64)).tobytes() + str(rgb.shape).encode(), digest_size=12).hexdigest()
    if key not in _MASK_CACHE:
        if len(_MASK_CACHE) > 64:
            _MASK_CACHE.clear()
        _MASK_CACHE[key] = _subject_mask(rgb)
    return _MASK_CACHE[key]


def _subject_mask(rgb: np.ndarray) -> np.ndarray:
    h, w = rgb.shape[:2]
    scale = 360 / max(h, w)
    small = cv2.resize(rgb, (int(w * scale), int(h * scale))) if scale < 1 else rgb.copy()
    s = scale if scale < 1 else 1.0
    sh, sw = small.shape[:2]
    faces = detect_faces(rgb)
    if faces:
        x, y, fw, fh = [int(v * s) for v in faces[0]]
        rect = (max(1, x - int(1.6 * fw)), max(1, y - int(0.8 * fh)), min(sw - 2, int(4.2 * fw)), sh - max(1, y - int(0.8 * fh)) - 1)
    else:
        rect = (int(sw * 0.18), int(sh * 0.08), int(sw * 0.64), int(sh * 0.9))
    mask = np.zeros((sh, sw), np.uint8)
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(cv2.cvtColor(small, cv2.COLOR_RGB2BGR), mask, rect, bgd, fgd, 3, cv2.GC_INIT_WITH_RECT)
        fg = np.where((mask == 1) | (mask == 3), 1.0, 0.0).astype(np.float32)
    except cv2.error:
        fg = np.zeros((sh, sw), np.float32)
        x, y, rw, rh = rect
        fg[y:y + rh, x:x + rw] = 1
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    fg = cv2.resize(fg, (w, h))
    return np.clip(cv2.GaussianBlur(fg, (0, 0), max(h, w) / 300), 0, 1)


def sky_mask(rgb: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    h = rgb.shape[0]
    bright = (hsv[..., 2] > 150) & (((hsv[..., 0] > 85) & (hsv[..., 0] < 135)) | (hsv[..., 1] < 40))
    m = bright.astype(np.float32)
    m[int(h * 0.6):] = 0
    return cv2.GaussianBlur(m, (0, 0), 8)


def region_mask(rgb: np.ndarray, region: str) -> np.ndarray | None:
    if region == "face":
        return face_mask(rgb)
    if region == "subject":
        return subject_mask(rgb)
    if region == "background":
        return 1 - subject_mask(rgb)
    if region == "sky":
        return sky_mask(rgb)
    return None


def apply_protection(orig: np.ndarray, edited: np.ndarray, regions: list[str]) -> np.ndarray:
    if not regions:
        return edited
    if edited.shape != orig.shape:
        orig = cv2.resize(orig, (edited.shape[1], edited.shape[0]))
    keep = np.zeros(orig.shape[:2], np.float32)
    for r in regions:
        m = region_mask(orig, r)
        if m is not None:
            keep = np.maximum(keep, m)
    k = keep[..., None]
    return (orig * k + edited * (1 - k)).astype(np.uint8)


# ------------------------------------------------------------- handlers ----
def lowlight(rgb, t, p):
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    L = lab[..., 0]
    clahe = cv2.createCLAHE(clipLimit=1.5 + 2.0 * t, tileGridSize=(8, 8))
    L2 = clahe.apply(L)
    mean = L.mean() / 255
    gamma = np.clip(np.log(0.5) / np.log(max(mean, 0.05)), 0.45, 1.0)
    gamma = 1 - (1 - gamma) * (0.4 + 0.6 * t)
    lut = np.array([((i / 255) ** gamma) * 255 for i in range(256)], np.uint8)
    L2 = cv2.LUT(L2, lut)
    # highlight protection
    L3 = np.where(L > 230, (0.7 * L + 0.3 * L2), L2).astype(np.uint8)
    lab[..., 0] = L3
    out = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
    return _blend(rgb, out, 0.55 + 0.45 * t)


def tone_hdr(rgb, t, p):
    f = rgb.astype(np.float32) / 255
    lum = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    base = cv2.bilateralFilter(lum, 9, 0.1, 9)
    detail = lum - base
    comp = base / (1 + base * (0.6 + 0.8 * t))
    comp = comp / (comp.max() + 1e-6) * min(base.max(), 0.98)
    new = np.clip(comp + detail * (1.2 + 0.6 * t), 0, 1)
    ratio = (new + 1e-4) / (lum + 1e-4)
    out = np.clip(f * ratio[..., None], 0, 1)
    return _blend(rgb, (out * 255).astype(np.uint8), 0.5 + 0.5 * t)


def auto_wb(rgb, t, p):
    f = rgb.astype(np.float32)
    means = f.reshape(-1, 3).mean(0)
    gray = means.mean()
    gains = gray / (means + 1e-6)
    gains = 1 + (gains - 1) * (0.5 + 0.5 * t)
    out = np.clip(f * gains, 0, 255).astype(np.uint8)
    return out


def vibrance(rgb, t, p):
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV).astype(np.float32)
    s = hsv[..., 1] / 255
    boost = (0.25 + 0.45 * t) * (1 - s)          # boost low-saturation more (protects skin)
    hsv[..., 1] = np.clip((s + boost * s + 0.04 * t) * 255, 0, 255)
    out = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2RGB)
    style = p.get("style") or ("warm" if p.get("task") == "warmth" else "cinematic" if p.get("task") == "cinematic_grade" else None)
    if style == "warm":
        out = np.clip(out.astype(np.float32) * np.array([1 + 0.07 * t, 1 + 0.02 * t, 1 - 0.07 * t]), 0, 255).astype(np.uint8)
    elif style == "cinematic":
        f = out.astype(np.float32) / 255
        lum = f.mean(axis=2, keepdims=True)
        teal = np.array([0.92, 1.0, 1.08])
        orange = np.array([1.08, 1.0, 0.9])
        graded = f * (teal * (1 - lum) + orange * lum)
        graded = 0.5 + (graded - 0.5) * (1 + 0.15 * t)
        out = (np.clip(graded, 0, 1) * 255).astype(np.uint8)
    return out


def denoise(rgb, t, p):
    sigma = measure(rgb).noise_sigma
    h = float(np.clip(sigma * (0.8 + 0.8 * t), 3, 18))
    out = cv2.fastNlMeansDenoisingColored(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), None, h, h, 5, 13)
    return cv2.cvtColor(out, cv2.COLOR_BGR2RGB)


def sharpen(rgb, t, p):
    # never sharpen noise: pre-denoise when grain is visible (planner-independent safety net)
    from app.skills.vision import _noise_sigma

    sigma = _noise_sigma(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
    if sigma > 2.5 and not p.get("_no_predenoise"):
        h = float(np.clip(sigma * 1.2, 3, 14))
        rgb = cv2.cvtColor(cv2.fastNlMeansDenoisingColored(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), None, h, h, 5, 13), cv2.COLOR_BGR2RGB)
    blur = cv2.GaussianBlur(rgb, (0, 0), 1.2 + 1.0 * t)
    amount = 0.6 + 1.2 * t
    out = cv2.addWeighted(rgb, 1 + amount, blur, -amount, 0)
    # halo suppression: limit change near strong edges
    edges = cv2.Canny(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), 80, 200)
    edges = cv2.GaussianBlur(edges.astype(np.float32) / 255, (0, 0), 1.5)[..., None]
    return (out * (1 - 0.4 * edges) + rgb * 0.4 * edges).astype(np.uint8)


def superres(rgb, t, p):
    factor = int(p.get("factor", 2))
    h, w = rgb.shape[:2]
    limit = 8192 if p.get("export") else 2048  # interactive loop keeps a bounded working size; export may go to 4x
    if max(h, w) * factor > limit:
        factor = max(1, limit // max(h, w))
    if factor <= 1:
        return sharpen(rgb, 0.3, p)
    up = cv2.resize(rgb, (w * factor, h * factor), interpolation=cv2.INTER_LANCZOS4)
    return sharpen(up, 0.25 + 0.3 * t, {**p, "_no_predenoise": True})


def straighten(rgb, t, p):
    ang = measure(rgb).tilt_deg
    if abs(ang) < 0.3:
        return rgb
    h, w = rgb.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.0)
    rot = cv2.warpAffine(rgb, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
    rad = np.radians(abs(ang))
    scale = 1 / (np.cos(rad) - min(h, w) / max(h, w) * np.sin(rad) + 1e-6)
    scale = float(np.clip(scale, 1.0, 1.25))
    M2 = cv2.getRotationMatrix2D((w / 2, h / 2), 0, scale)
    return cv2.warpAffine(rot, M2, (w, h), flags=cv2.INTER_CUBIC)


def smart_crop(rgb, t, p, aspect: float | None = None):
    h, w = rgb.shape[:2]
    faces = detect_faces(rgb)
    aspect = aspect or p.get("aspect") or (w / h)
    keep = 1 - 0.12 * t if p.get("aspect") is None else 1.0
    cw = min(w, int(h * aspect)) if aspect else w
    ch = min(h, int(cw / aspect))
    cw, ch = int(cw * keep), int(ch * keep)
    if faces:
        x, y, fw, fh = faces[0]
        cx = x + fw / 2
        cy = y + fh / 2
        tx = cx - cw * (1 / 3 if cx < w / 2 else 2 / 3) if p.get("aspect") is None else cx - cw / 2
        ty = cy - ch / 3
    else:
        tx, ty = (w - cw) / 2, (h - ch) / 2
    x0 = int(np.clip(tx, 0, w - cw))
    y0 = int(np.clip(ty, 0, h - ch))
    out = rgb[y0:y0 + ch, x0:x0 + cw]
    if p.get("aspect") is None:
        out = cv2.resize(out, (w, h), interpolation=cv2.INTER_CUBIC)
    return out


def subject_pop(rgb, t, p):
    m = subject_mask(rgb)[..., None]
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    clahe = cv2.createCLAHE(clipLimit=1.2 + 1.5 * t, tileGridSize=(6, 6))
    lab2 = lab.copy()
    lab2[..., 0] = clahe.apply(lab[..., 0])
    pop = cv2.cvtColor(lab2, cv2.COLOR_LAB2RGB)
    pop = sharpen(pop, 0.2 + 0.3 * t, {**p, "_no_predenoise": True})
    bg = (rgb.astype(np.float32) * (1 - 0.08 * t)).astype(np.uint8)
    return (pop * m + bg * (1 - m)).astype(np.uint8)


def retouch(rgb, t, p):
    m = face_mask(rgb, grow=0.1)
    if m.max() == 0:
        return rgb
    smooth = cv2.bilateralFilter(rgb, 9, 30 + 40 * t, 9)
    low = cv2.GaussianBlur(rgb, (0, 0), 3)
    high = rgb.astype(np.float32) - low.astype(np.float32)
    # frequency separation: smooth low frequencies, keep ~70% of texture
    smoothed_low = cv2.GaussianBlur(smooth, (0, 0), 3).astype(np.float32)
    out = np.clip(smoothed_low + high * (0.85 - 0.25 * t), 0, 255)
    # gentle under-eye lift (luminance only, no tone change)
    lab = cv2.cvtColor(out.astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
    lab[..., 0] = np.clip(lab[..., 0] * (1 + 0.04 * t), 0, 255)
    out = cv2.cvtColor(lab.astype(np.uint8), cv2.COLOR_LAB2RGB)
    k = (m * (0.6 + 0.4 * t))[..., None]
    return (out * k + rgb * (1 - k)).astype(np.uint8)


def bokeh(rgb, t, p):
    m = subject_mask(rgb)[..., None]
    k = int(9 + 22 * t) | 1
    blurred = cv2.GaussianBlur(rgb, (k, k), 0)
    return (rgb * m + blurred * (1 - m)).astype(np.uint8)


def restoration(rgb, t, p):
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    tophat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9)))
    blackhat = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9)))
    scratches = ((tophat > 45) | (blackhat > 45)).astype(np.uint8) * 255
    out = cv2.inpaint(rgb, scratches, 3, cv2.INPAINT_TELEA)
    out = auto_wb(out, 0.6, p)
    out = lowlight(out, 0.3 + 0.3 * t, p)
    return denoise(out, 0.3, p)


SCENES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
    "golden_hour_beach": ((255, 190, 120), (40, 110, 160)),
    "santorini": ((250, 250, 255), (30, 110, 200)),
    "swiss_alps": ((220, 235, 250), (80, 120, 150)),
    "tokyo_night": ((40, 20, 80), (230, 60, 140)),
    "studio_grey": ((90, 92, 96), (40, 42, 46)),
    "taj_mahal_dawn": ((255, 210, 190), (150, 170, 210)),
    "diwali_festival": ((60, 20, 10), (255, 170, 60)),
}


def dream_composite(rgb, t, p):
    """Offline fallback: subject matte over a procedural scene backdrop + colour harmonisation."""
    h, w = rgb.shape[:2]
    top, bottom = SCENES.get(p.get("scene_key", ""), SCENES["golden_hour_beach"])
    grad = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    bg = (np.array(top, np.float32) * (1 - grad) + np.array(bottom, np.float32) * grad)
    bg = np.repeat(bg, w, axis=1)
    noise = cv2.GaussianBlur(np.random.default_rng(7).normal(0, 10, (h, w, 1)).astype(np.float32), (0, 0), 25)
    bg = np.clip(bg + noise.reshape(h, w, 1), 0, 255)
    m = subject_mask(rgb)[..., None]
    # harmonise subject toward scene light (colour temperature match)
    scene_mean = bg.reshape(-1, 3).mean(0)
    subj = rgb.astype(np.float32)
    subj_mean = (subj * m).reshape(-1, 3).sum(0) / (m.sum() + 1e-6)
    tint = 1 + 0.18 * (scene_mean / (scene_mean.mean() + 1e-6) - subj_mean / (subj_mean.mean() + 1e-6))
    subj = np.clip(subj * tint, 0, 255)
    # light wrap on edges
    inner = cv2.GaussianBlur(m[..., 0], (0, 0), 6)[..., None]
    wrap = np.clip(m - inner, 0, 1) * 0.6          # light wrap: scene light bleeding onto subject edges
    comp = subj * m + bg * (1 - m)
    comp = comp * (1 - wrap) + cv2.GaussianBlur(bg, (0, 0), 8) * wrap
    # contact shadow under subject
    ys, xs = np.where(m[..., 0] > 0.5)
    if len(ys):
        shadow = np.zeros((h, w), np.float32)
        cv2.ellipse(shadow, (int(xs.mean()), int(min(h - 5, ys.max()))), (int((xs.max() - xs.min()) * 0.45), max(6, h // 40)), 0, 0, 360, 1, -1)
        shadow = cv2.GaussianBlur(shadow, (0, 0), h / 60)[..., None] * (1 - m) * 0.45
        comp = comp * (1 - shadow)
    return np.clip(comp, 0, 255).astype(np.uint8)


HANDLERS: dict[str, Handler] = {
    "lowlight-retinex": lowlight,
    "tone-hdr": tone_hdr,
    "color-auto-wb": auto_wb,
    "color-vibrance-grade": vibrance,
    "denoise-nlm": denoise,
    "sharpen-deblur": sharpen,
    "superres-lanczos": superres,
    "geometry-straighten": straighten,
    "smart-crop-thirds": smart_crop,
    "subject-pop": subject_pop,
    "portrait-retouch-fs": retouch,
    "background-bokeh": bokeh,
    "restoration-classic": restoration,
    "classic-dream-composite": dream_composite,
}
