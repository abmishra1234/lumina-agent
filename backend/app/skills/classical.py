"""Device-tier skill implementations (OpenCV/NumPy, no network).

Every handler: (rgb uint8 HxWx3, strength 0..1, params) -> rgb uint8.
"""
from __future__ import annotations

from collections.abc import Callable

import cv2
import numpy as np

from app.skills.vision import detect_faces, measure

Handler = Callable[[np.ndarray, float, dict], np.ndarray]


def ctl(p: dict, key: str) -> float:
    """A user fine-tune control: a 0..2 multiplier on one aspect of a skill (1 = as designed)."""
    try:
        return float(np.clip(float(p.get("controls", {}).get(key, 1.0)), 0.0, 2.0))
    except (TypeError, ValueError):
        return 1.0


def _blend(a: np.ndarray, b: np.ndarray, t: float) -> np.ndarray:
    return cv2.addWeighted(a, 1 - t, b, t, 0)


# ---------------------------------------------------------------- masks ----
def face_mask(rgb: np.ndarray, grow: float = 0.35) -> np.ndarray:
    m = np.zeros(rgb.shape[:2], np.float32)
    for x, y, w, h in detect_faces(rgb):
        cx, cy = x + w // 2, y + h // 2
        cv2.ellipse(m, (cx, cy), (int(w * (0.5 + grow / 2)), int(h * (0.62 + grow / 2))), 0, 0, 360, 1.0, -1)
    return cv2.GaussianBlur(m, (0, 0), max(rgb.shape[:2]) / 120)


def face_features(rgb: np.ndarray) -> list[dict]:
    """Faces with eye/mouth positions: YuNet landmarks when installed, else face-proportion estimates."""
    from app.skills import face_id

    found = face_id.landmarks(rgb)
    if found is not None:
        return found
    out = []
    for x, y, w, h in detect_faces(rgb):
        out.append({"box": (x, y, w, h), "eyes": ((x + 0.32 * w, y + 0.40 * h), (x + 0.68 * w, y + 0.40 * h)),
                    "mouth": (x + 0.5 * w, y + 0.76 * h), "mouth_w": 0.38 * w})
    return out


_SKIN_CACHE: dict[str, np.ndarray] = {}


def _content_key(rgb: np.ndarray, tag: str) -> str:
    import hashlib

    return hashlib.blake2b(cv2.resize(rgb, (64, 64)).tobytes() + f"{rgb.shape}{tag}".encode(), digest_size=12).hexdigest()


def skin_mask(rgb: np.ndarray, faces: list[dict] | None = None, features: bool | str = False) -> np.ndarray:
    """Soft 0..1 mask of facial skin: eyes, brows, lips and hair are left out (unless
    `features`), so retouching never blurs features and sharpening never digs into skin."""
    if faces is not None:
        return _skin_mask_scaled(rgb, faces, features)
    key = _content_key(rgb, f"skin{features}")
    if key not in _SKIN_CACHE:
        if len(_SKIN_CACHE) > 64:
            _SKIN_CACHE.clear()
        _SKIN_CACHE[key] = _skin_mask_scaled(rgb, face_features(rgb), features)
    return _SKIN_CACHE[key]


def _skin_mask_scaled(rgb: np.ndarray, faces: list[dict], features: bool | str, limit: int = 1100) -> np.ndarray:
    """Masks are smooth, so large photos are segmented at ~1K pixels and the mask scaled up."""
    h, w = rgb.shape[:2]
    k = max(h, w) / limit
    if k <= 1 or not faces:
        return _skin_mask(rgb, faces, features)
    small = cv2.resize(rgb, (round(w / k), round(h / k)), interpolation=cv2.INTER_AREA)
    sf = [{"box": tuple(int(v / k) for v in f["box"]), "eyes": tuple((ex / k, ey / k) for ex, ey in f["eyes"]),
           "mouth": (f["mouth"][0] / k, f["mouth"][1] / k), "mouth_w": f["mouth_w"] / k} for f in faces]
    return cv2.resize(_skin_mask(small, sf, features), (w, h), interpolation=cv2.INTER_LINEAR)


def _odd(n: float) -> int:
    return max(3, int(n) | 1)


def _skin_mask(rgb: np.ndarray, faces: list[dict], features: bool | str) -> np.ndarray:
    """Face and neck skin for each person.

    Skin colour is sampled from the person's own cheeks (works for every skin tone). The
    search area covers the face and the neck/upper chest below it; only skin connected to
    the face is kept (so a wooden table or tree bark behind someone is never "skin").
    Dark spots, blemishes and under-eye circles are filled in as skin so retouching can
    reach them; eyes, brows, lips and nostrils are cut back out unless `features`.
    """
    h, w = rgb.shape[:2]
    mask = np.zeros((h, w), np.float32)
    if not faces:
        return mask
    ycc = cv2.cvtColor(rgb, cv2.COLOR_RGB2YCrCb).astype(np.float32)
    for f in faces:
        x, y, fw, fh = f["box"]
        if fw < 24:
            continue
        (lx, ly), (rx, ry) = f["eyes"]
        eye_d = max(abs(rx - lx), fw * 0.25)
        cx = int(x + fw / 2)
        face = np.zeros((h, w), np.uint8)
        cv2.ellipse(face, (cx, int(y + fh * 0.52)), (int(fw * 0.56), int(fh * 0.66)), 0, 0, 360, 1, -1)
        face[:max(0, int(min(ly, ry) - 1.1 * eye_d))] = 0        # stop at the hairline: forehead ≈ 1.1 eye spacings
        neck = np.zeros((h, w), np.uint8)
        cv2.ellipse(neck, (cx, int(y + fh * 1.45)), (int(fw * 0.85), int(fh * 0.8)), 0, 0, 360, 1, -1)
        neck[:int(y + fh * 0.7)] = 0
        area = np.maximum(face, neck)
        pts = [(int(lx), int(ly + 0.55 * eye_d)), (int(rx), int(ry + 0.55 * eye_d))]
        r = max(2, int(eye_d * 0.12))
        samples = np.concatenate([ycc[max(0, py - r):py + r, max(0, px - r):px + r].reshape(-1, 3) for px, py in pts])
        if not len(samples):
            continue
        my, mcr, mcb = np.median(samples, axis=0)
        d = np.sqrt(((ycc[..., 1] - mcr) / 9) ** 2 + ((ycc[..., 2] - mcb) / 9) ** 2)
        floor = np.where(face > 0, 0.55, 0.4).astype(np.float32)      # necks sit in shadow; hairlines don't
        skin = np.clip(1.6 - d, 0, 1) * np.clip((ycc[..., 0] - floor * my) / (0.15 * my), 0, 1) * area
        # keep only skin that connects to this face
        n, labels = cv2.connectedComponents((skin > 0.4).astype(np.uint8))
        core = np.unique(labels[(face > 0) & (labels > 0)])
        skin *= np.isin(labels, core) | (face > 0)
        # fill spots, blemishes and dark circles (small holes fully enclosed by skin) back in as skin;
        # unlike a morphological close this can't spill into the hairline or background
        binary = (skin > 0.4).astype(np.uint8)
        nh, hl, hstats, _ = cv2.connectedComponentsWithStats(1 - binary, connectivity=4)
        holes = np.zeros((h, w), np.float32)
        for i in range(1, nh):
            hx, hy, hw, hh_, harea = hstats[i]
            enclosed = hx > 0 and hy > 0 and hx + hw < w and hy + hh_ < h
            if enclosed and harea < 0.6 * eye_d * eye_d and area[hy + hh_ // 2, hx + hw // 2]:
                holes[hl == i] = 1
        skin = np.maximum(skin, holes * area)
        if features is not True:
            feat = np.ones((h, w), np.float32)                   # eyes + brows (+ lips + nostrils)
            for ex, ey in f["eyes"]:
                cv2.ellipse(feat, (int(ex), int(ey)), (int(eye_d * 0.36), int(eye_d * 0.2)), 0, 0, 360, 0, -1)
                cv2.ellipse(feat, (int(ex), int(ey - eye_d * 0.33)), (int(eye_d * 0.42), int(eye_d * 0.13)), 0, 0, 360, 0, -1)
            mx, my_ = f["mouth"]
            if features != "eyes":
                cv2.ellipse(feat, (int(mx), int(my_)), (int(max(f["mouth_w"], eye_d * 0.6) * 0.62), int(eye_d * 0.2)), 0, 0, 360, 0, -1)
            nose_y = (ly + ry) / 2 + 0.62 * (my_ - (ly + ry) / 2)
            if features != "eyes":
                cv2.ellipse(feat, (int(mx), int(nose_y)), (int(eye_d * 0.36), int(eye_d * 0.12)), 0, 0, 360, 0, -1)
            skin *= feat
        mask = np.maximum(mask, skin)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return cv2.GaussianBlur(mask, (0, 0), max(1.5, max(f["box"][2] for f in faces) / 90))


def skin_safe(before: np.ndarray, after: np.ndarray, keep: float = 1.0, features: bool | str = True) -> np.ndarray:
    """Keep an edit's brightness/colour change on skin but drop the fine detail it added.

    Local contrast and sharpening read as deeper wrinkles and blotchy pores on faces, yet
    simply masking them out leaves the face darker than its eyes and lips. Blurring the
    edit's delta keeps the tonal lift and removes only its texture. With `features`, eyes,
    brows and lips are treated the same way so they don't look pasted onto smooth skin.
    """
    skin = skin_mask(before, features=features)
    if skin.max() == 0:
        return after
    b, a = before.astype(np.float32), after.astype(np.float32)
    sigma = max(3.0, max(before.shape[:2]) / 70)
    toned = b + cv2.GaussianBlur(a - b, (0, 0), sigma)
    k = (skin * keep)[..., None]
    return np.clip(a * (1 - k) + toned * k, 0, 255).astype(np.uint8)


def guard_skin(before: np.ndarray, after: np.ndarray) -> np.ndarray:
    """Universal face guard, run after every step: on skin an edit may remove texture
    (denoise, retouch) but never add it (sharpening, local contrast, HDR, upscaling).

    Allowed texture scales with the edit's brightness change, so lifting a dark face
    keeps its natural look instead of flattening it.
    """
    if before.shape != after.shape:
        return after
    skin = skin_mask(before)
    if skin.max() == 0:
        return after
    b, a = before.astype(np.float32), after.astype(np.float32)
    sigma = max(2.0, max(before.shape[:2]) / 300)
    lb, la = cv2.GaussianBlur(b, (0, 0), sigma), cv2.GaussianBlur(a, (0, 0), sigma)
    hb, ha = b - lb, a - la
    allowed = hb * np.clip((la + 8) / (lb + 8), 0.5, 2.0)
    h = np.where(np.abs(ha) <= np.abs(allowed) + 0.15, ha, allowed)
    k = skin[..., None]
    return np.clip(a * (1 - k) + (la + h) * k, 0, 255).astype(np.uint8)


_MASK_CACHE: dict[str, np.ndarray] = {}


def subject_mask(rgb: np.ndarray) -> np.ndarray:
    """GrabCut subject matte (cached per image content — several skills share it)."""
    key = _content_key(rgb, "subject")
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
    gamma = np.clip(np.log(0.42) / np.log(max(mean, 0.05)), 0.5, 1.0)   # aim for a natural, not mid-grey, exposure
    gamma = 1 - (1 - gamma) * (0.4 + 0.6 * t)
    lut = np.array([((i / 255) ** gamma) * 255 for i in range(256)], np.uint8)
    L2 = cv2.LUT(L2, lut)
    # highlight protection
    L3 = np.where(L > 230, (0.7 * L + 0.3 * L2), L2).astype(np.uint8)
    # Lifting only lightness makes colours (and skin) look pale and washed out: let colour
    # grow with the light, as it would in a properly exposed shot.
    gain = cv2.GaussianBlur((L3.astype(np.float32) + 10) / (L.astype(np.float32) + 10), (0, 0), 5)
    chroma = np.clip(np.sqrt(gain), 1.0, 1.5)[..., None]
    ab = lab[..., 1:].astype(np.float32) - 128
    lab[..., 1:] = np.clip(128 + ab * chroma, 0, 255).astype(np.uint8)
    lab[..., 0] = L3
    out = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
    out = _blend(rgb, out, 0.55 + 0.45 * t)
    # Brightening a dark photo brightens its sensor grain too: clean it up in proportion to the lift,
    # otherwise smooth faces end up sitting on a grainy body and background.
    # (Phone low-light grain is coarse and blotchy, which per-pixel noise estimators miss, so the
    # brightening gain itself drives the strength.)
    gain = (out.mean() + 1) / (rgb.mean() + 1)
    if gain > 1.2:
        hh = float(np.clip(2.5 + 3.5 * (gain - 1) + measure(rgb).noise_sigma, 3, 12))
        # mottling is mostly colour noise: clean chroma hard, luminance lightly (keeps hair and fabric texture)
        out = cv2.cvtColor(cv2.fastNlMeansDenoisingColored(cv2.cvtColor(out, cv2.COLOR_RGB2BGR), None, hh * 0.35, hh, 5, 15), cv2.COLOR_BGR2RGB)
    # CLAHE lifts faces nicely but also digs pores and lines into blotches: keep only its lift on skin
    # (eyes keep their local contrast so the face doesn't go flat; nose and lips blend with the skin)
    return skin_safe(rgb, out, features="eyes")


def tone_hdr(rgb, t, p):
    f = rgb.astype(np.float32) / 255
    lum = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    base = cv2.bilateralFilter(lum, 9, 0.1, 9)
    detail = lum - base
    comp = base / (1 + base * (0.6 + 0.8 * t))
    comp = comp / (comp.max() + 1e-6) * min(base.max(), 0.98)
    new = np.clip(comp + detail * (1.0 + 0.2 * t), 0, 1)   # recover highlights, don't fake "HDR" crunch
    ratio = (new + 1e-4) / (lum + 1e-4)
    out = np.clip(f * ratio[..., None], 0, 1)
    return skin_safe(rgb, _blend(rgb, (out * 255).astype(np.uint8), 0.5 + 0.5 * t))


def auto_wb(rgb, t, p):
    f = rgb.astype(np.float32)
    # Estimate the cast from near-neutral pixels only: a colourful outfit or wall would
    # otherwise drag skin toward grey-blue (plain gray-world failure).
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    neutral = (hsv[..., 1] < 70) & (hsv[..., 2] > 40) & (hsv[..., 2] < 245)
    pix = f[neutral] if neutral.sum() > 0.02 * neutral.size else f.reshape(-1, 3)
    means = pix.mean(0)
    gray = means.mean()
    gains = np.clip(gray / (means + 1e-6), 0.85, 1.15)            # correct casts, never repaint the photo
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
    out = np.clip(out * (1 - 0.4 * edges) + rgb * 0.4 * edges, 0, 255).astype(np.uint8)
    # sharpening skin only exaggerates pores, lines and wrinkles
    return skin_safe(rgb, out, keep=0.95, features=False)   # crisp eyes and lips are flattering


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
    face = skin_mask(rgb, features=True)[..., None]       # faces keep their own light: local contrast on
    pop = pop.astype(np.float32) * (1 - face) + rgb.astype(np.float32) * face   # skin = blotches and glare
    bg = rgb.astype(np.float32) * (1 - 0.08 * t)
    return np.clip(pop * m + bg * (1 - m), 0, 255).astype(np.uint8)


def retouch(rgb, t, p):
    """Natural beauty retouch: softens wrinkles, blotches and under-eye shadows but keeps
    pores and every facial feature, so skin looks real rather than plastic."""
    faces = face_features(rgb)
    if not faces:
        return rgb
    skin = skin_mask(rgb, faces)
    if skin.max() == 0:
        return rgb
    ys, xs = np.nonzero(skin > 0.01)
    pad = int(max(f["box"][2] for f in faces) * 0.15)
    y0, y1 = max(0, ys.min() - pad), min(rgb.shape[0], ys.max() + pad + 1)
    x0, x1 = max(0, xs.min() - pad), min(rgb.shape[1], xs.max() + pad + 1)
    shifted = [{**f, "box": (f["box"][0] - x0, f["box"][1] - y0, *f["box"][2:]),
                "eyes": tuple((ex - x0, ey - y0) for ex, ey in f["eyes"]),
                "mouth": (f["mouth"][0] - x0, f["mouth"][1] - y0)} for f in faces]
    out = rgb.copy()
    c = {k: ctl(p, k) for k in ("smooth", "under_eye", "spots")}
    out[y0:y1, x0:x1] = _retouch_crop(rgb[y0:y1, x0:x1], skin[y0:y1, x0:x1], shifted, t, c)
    return out


def _heal_spots(img: np.ndarray, skin: np.ndarray, faces: list[dict], fw: float, t: float, amount: float = 1.0) -> np.ndarray:
    """Remove small dark dots (acne marks, spots, grain specks) from skin.

    A morphological black-hat finds marks darker than their surroundings; only small,
    roughly round, isolated ones are healed (lines, nostrils, shading and larger marks such
    as moles are left alone). The threshold adapts to the photo's grain, and healing is
    done by inpainting from the surrounding skin.
    """
    u8 = np.clip(img, 0, 255).astype(np.uint8)
    gray = cv2.cvtColor(u8, cv2.COLOR_RGB2GRAY).astype(np.float32)
    ks = _odd(fw / 28)
    blackhat = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ks, ks)))
    core = skin > 0.6
    # Nostrils and the gaps between teeth are small dark "spots" too: never heal inside a
    # generous nose-and-mouth zone (landmarks can be estimates, so the zone is wide).
    for f in faces:
        (lx, ly), (rx, ry) = f["eyes"]
        eye_d = max(abs(rx - lx), f["box"][2] * 0.25)
        mx, my_ = f["mouth"]
        top = (ly + ry) / 2 + 0.25 * eye_d
        cv2.ellipse(core.view(np.uint8), (int(mx), int((top + my_) / 2)), (int(eye_d * 0.5), int((my_ - top) / 2 + eye_d * 0.1)), 0, 0, 360, 0, -1)
        cv2.ellipse(core.view(np.uint8), (int(mx), int(my_)), (int(eye_d * 0.7), int(eye_d * 0.32)), 0, 0, 360, 0, -1)
    if core.sum() < 100:
        return img
    vals = blackhat[core]
    if amount <= 0:
        return img
    thr = max(10.0, float(np.median(vals) + 4 * 1.4826 * np.median(np.abs(vals - np.median(vals))))) / max(amount, 0.5)
    thr = max(thr, 6.0)
    cand = ((blackhat > thr) & core).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
    max_area = 0.5 * ks * ks
    spots = np.zeros_like(cand)
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area <= max_area and max(w, h) <= ks and max(w, h) <= 2.5 * max(1, min(w, h)):   # small, round-ish
            spots[labels == i] = 1
    if not spots.any() or spots.sum() > 0.06 * core.sum():       # nothing to do, or it's texture not spots
        return img
    spots = cv2.dilate(spots, np.ones((3, 3), np.uint8), iterations=max(1, ks // 8))
    healed = cv2.inpaint(u8, spots, max(3, ks // 2), cv2.INPAINT_TELEA).astype(np.float32)
    k = (cv2.GaussianBlur(spots.astype(np.float32), (0, 0), 1.0) * min(1.0, (0.8 + 0.2 * t) * amount))[..., None]
    return img * (1 - k) + healed * k


def _retouch_crop(rgb, skin, faces, t, c=None):
    c = c or {}
    sm, ue = c.get("smooth", 1.0), c.get("under_eye", 1.0)
    fw = float(np.mean([f["box"][2] for f in faces]))
    img = _heal_spots(rgb.astype(np.float32), skin, faces, fw, t, c.get("spots", 1.0))
    # three-band frequency separation, scaled to face size
    s_fine, s_mid = max(0.7, fw / 320), max(2.0, fw / 26)
    g1 = cv2.GaussianBlur(img, (0, 0), s_fine)
    g2 = cv2.GaussianBlur(img, (0, 0), s_mid)
    fine, mid, low = img - g1, g1 - g2, g2
    # mid band holds wrinkles, fine lines and blotches; keep only its strong structural edges (nose, jaw)
    gray = cv2.cvtColor(np.clip(g1, 0, 255).astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
    mag = cv2.magnitude(cv2.Sobel(gray, cv2.CV_32F, 1, 0), cv2.Sobel(gray, cv2.CV_32F, 0, 1))
    mag = cv2.GaussianBlur(mag, (0, 0), s_fine * 2)
    ref = float(np.median(mag[skin > 0.5])) if (skin > 0.5).any() else float(np.median(mag))
    structure = np.clip((mag / (ref + 1e-3) - 1.2) / 1.5, 0, 1)[..., None]   # relative: works on dark/soft photos
    mid_keep = 1 - min(0.9, (0.25 + 0.35 * t) * sm)   # keeps 63% (subtle) .. 40% (bold) of fine lines
    mid_keep = mid_keep + (1 - mid_keep) * structure
    low = low + (cv2.GaussianBlur(low, (0, 0), s_mid * 1.5) - low) * (0.15 * t * sm)  # even out blotchy tone
    out = low + mid * mid_keep + fine * (1.0 - min(0.5, 0.15 * t * sm))               # pores stay
    if ue > 0:
        out = _under_eyes(out, skin, faces, t, ue)
    k = (skin * (0.8 + 0.2 * t))[..., None]
    return np.clip(out * k + rgb.astype(np.float32) * (1 - k), 0, 255).astype(np.uint8)


def _under_eyes(out: np.ndarray, skin: np.ndarray, faces: list[dict], t: float, amount: float = 1.0) -> np.ndarray:
    """Dark circles and puffiness: soften the under-eye shading (puffiness reads as a
    highlight/shadow bulge), then bring brightness and colour toward the person's own
    cheek. No overall skin lightening (skill guardrail): only the shadowed area moves."""
    lab = cv2.cvtColor(np.clip(out, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
    H, W = skin.shape
    for f in faces:
        (lx, ly), (rx, ry) = f["eyes"]
        eye_d = max(abs(rx - lx), f["box"][2] * 0.25)
        under = np.zeros((H, W), np.float32)
        for ex, ey in f["eyes"]:
            cv2.ellipse(under, (int(ex), int(ey + eye_d * 0.3)), (int(eye_d * 0.38), int(eye_d * 0.2)), 0, 0, 360, 1.0, -1)
            cv2.ellipse(under, (int(ex), int(ey)), (int(eye_d * 0.34), int(eye_d * 0.17)), 0, 0, 360, 0.0, -1)  # not the eye
        region = np.clip(cv2.GaussianBlur(under, (0, 0), eye_d * 0.07) * 1.6, 0, 1) * np.clip(skin * 1.5, 0, 1)
        if region.max() == 0:
            continue
        cheeks = [(int(ex), int(ey + 0.6 * eye_d)) for ex, ey in f["eyes"]]
        cheeks = [(cx, cy) for cx, cy in cheeks if 0 <= cy < H and 0 <= cx < W]
        if not cheeks:
            continue
        r = max(2, int(eye_d * 0.1))
        ref = np.median(np.concatenate([lab[max(0, cy - r):cy + r, max(0, cx - r):cx + r].reshape(-1, 3) for cx, cy in cheeks]), axis=0)
        L = lab[..., 0]
        depuff = cv2.GaussianBlur(L, (0, 0), eye_d * 0.09)
        L += (depuff - L) * region * min(1.0, (0.3 + 0.3 * t) * amount)            # soften puffy shading
        shade = np.clip(ref[0] - cv2.GaussianBlur(L, (0, 0), eye_d * 0.05), 0, 55)
        L += shade * region * min(1.1, (0.75 + 0.35 * t) * amount)                # lift the dark circle
        w_ab = (region * min(1.0, (0.5 + 0.4 * t) * amount))[..., None]
        lab[..., 1:] += (ref[1:] - lab[..., 1:]) * w_ab                            # brown/purple tint -> cheek tone
    return cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB).astype(np.float32)


def big_blur(img: np.ndarray, sigma: float) -> np.ndarray:
    """Wide Gaussian blur computed at reduced resolution (same look, a fraction of the time)."""
    k = max(1, int(sigma // 6))
    if k == 1:
        return cv2.GaussianBlur(img, (0, 0), sigma)
    h, w = img.shape[:2]
    small = cv2.resize(img, (max(1, w // k), max(1, h // k)), interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.GaussianBlur(small, (0, 0), sigma / k), (w, h), interpolation=cv2.INTER_LINEAR)


def beauty_glow(rgb, t, p):
    """Soft-glow beauty filter, the digital cousin of a Pro-Mist lens filter.

    Light sources and highlights bloom softly, micro-contrast eases a little (a touch more
    on faces), shadows open up, colour warms and the frame gets a gentle vignette. It works
    on the whole picture like a lens filter (no per-face reshaping), so it flatters every
    face in group photos too.
    """
    f = rgb.astype(np.float32) / 255
    h, w = f.shape[:2]
    lum = cv2.cvtColor(f, cv2.COLOR_RGB2GRAY)
    hi = f * np.clip((lum - 0.55) / 0.35, 0, 1)[..., None]           # only bright areas glow
    halo = big_blur(hi, max(h, w) / 60)
    g = ctl(p, "glow")
    out = 1 - (1 - f) * (1 - halo * np.float32(min(1.0, (0.35 + 0.45 * t) * g)))   # screen blend: light blooms
    out = cv2.addWeighted(out, 1 - 0.04 * t, big_blur(out, max(h, w) / 250), 0.04 * t, 0)   # faint diffusion
    face = skin_mask(rgb)                                             # skin only: eyes and lips stay crisp
    if face.max() > 0:                                                # a touch more softness on skin
        ys, xs = np.nonzero(face > 0.01)
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        region = out[y0:y1, x0:x1]
        soft = cv2.GaussianBlur(region, (0, 0), max(1.5, max(h, w) / 900))
        region += (soft - region) * face[y0:y1, x0:x1, None] * np.float32(min(0.8, (0.15 + 0.2 * t) * g))   # retouch does the rest
    inv = 1 - out
    out += np.float32(0.05 * t) * inv * inv * inv                     # open shadows
    sq = out * out
    out -= np.float32(0.03 * t) * sq * sq                             # roll off highlights
    wt = t * ctl(p, "warmth")
    out *= np.array([1 + 0.025 * wt, 1 + 0.008 * wt, 1 - 0.02 * wt], np.float32)   # warm, skin-friendly
    yy = ((np.arange(h, dtype=np.float32) - h / 2) / (h / 2)) ** 2
    xx = ((np.arange(w, dtype=np.float32) - w / 2) / (w / 2)) ** 2
    vig = 1 - np.float32(0.12 * t * ctl(p, "vignette")) * np.clip(yy[:, None] + xx[None, :] - 0.35, 0, 1)
    out *= vig[..., None]                                             # soft vignette
    return (np.clip(out, 0, 1) * 255).astype(np.uint8)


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


def _fit_plate(plate: np.ndarray, w: int, h: int, horizon: float, eye_y: float | None) -> np.ndarray:
    """Cover-crop the plate to the photo's frame. A real eye-level photo puts the horizon
    near the subject's eye line, so the crop slides to line them up when it can."""
    ph, pw = plate.shape[:2]
    scale = max(w / pw, h / ph) * 1.04                     # a little slack to slide the crop
    sw, sh = int(round(pw * scale)), int(round(ph * scale))
    big = cv2.resize(plate, (sw, sh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    x0 = (sw - w) // 2
    target = eye_y if eye_y is not None else h * 0.45
    y0 = int(np.clip(horizon * sh - target, 0, sh - h))
    return big[y0:y0 + h, x0:x0 + w]


def _decontaminate(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Remove the old background's colour from semi-transparent edges (hair, shoulders)."""
    f = rgb.astype(np.float32)
    inv = (1 - alpha).astype(np.float32)
    sigma = max(4.0, max(rgb.shape[:2]) / 120)
    old_bg = big_blur(f * inv[..., None], sigma) / np.maximum(big_blur(inv, sigma), 1e-3)[..., None]
    a = np.maximum(alpha, 0.05)[..., None]
    fg = np.clip((f - (1 - a) * old_bg) / a, 0, 255)
    edge = ((alpha > 0.02) & (alpha < 0.98))[..., None]
    return np.where(edge, fg, f)


def _harmonise(fg: np.ndarray, alpha: np.ndarray, bg: np.ndarray, meta: dict, k: float) -> np.ndarray:
    """Relight the person toward the scene: its light colour, its brightness and the side the light comes from."""
    lab = cv2.cvtColor(np.clip(fg, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
    blab = cv2.cvtColor(bg, cv2.COLOR_RGB2LAB).astype(np.float32)
    core = alpha > 0.6
    if core.sum() < 50:
        return fg
    # ambient colour cast and exposure (bounded, so skin tone is tinted, never repainted)
    for c, lim, w_ in ((0, 22, 0.5), (1, 7, 0.6), (2, 7, 0.6)):
        shift = np.clip((blab[..., c].mean() - lab[..., c][core].mean()) * w_ * k, -lim, lim)
        lab[..., c] += shift
    # tint from the scene's key light
    light = np.array(meta.get("light_rgb", [255, 255, 255]), np.float32)
    llab = cv2.cvtColor(np.clip(light, 0, 255).astype(np.uint8)[None, None], cv2.COLOR_RGB2LAB)[0, 0].astype(np.float32)
    lab[..., 1:] += np.clip((llab[1:] - 128) * 0.12 * k, -5, 5)
    # directional light: a gentle ramp across the subject toward the lit side
    side = meta.get("light_side", "front")
    if side in ("left", "right"):
        ys, xs = np.nonzero(core)
        x0, x1 = xs.min(), xs.max() + 1
        ramp = np.zeros(alpha.shape, np.float32)
        ramp[:, x0:x1] = np.linspace(1, -1, x1 - x0, dtype=np.float32)[None, :] * (1 if side == "left" else -1)
        lab[..., 0] += ramp * 6 * k
    return cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB).astype(np.float32)


def dream_composite(rgb, t, p):
    """Place the person into a destination background so it looks photographed there."""
    from app.skills import matting, scenes
    from app.skills.vision import measure

    h, w = rgb.shape[:2]
    key = p.get("scene_key") or "studio_grey"
    loaded = scenes.load_plate(key) or scenes.load_plate("studio_grey")
    plate, meta = loaded
    alpha = matting.person_alpha(rgb)
    if alpha.max() < 0.5:
        return None                                     # nobody to place: let the router report it
    faces = face_features(rgb)
    eye_y = float(np.mean([e[1] for e in faces[0]["eyes"]])) if faces else None
    bg = _fit_plate(plate, w, h, float(meta.get("horizon", 0.5)), eye_y).astype(np.float32)

    # depth of field: the bigger the person in frame, the softer the background (like a real lens)
    ys, xs = np.nonzero(alpha > 0.5)
    subj_h = (ys.max() - ys.min()) / h
    sigma = max(h, w) * (0.0015 + 0.009 * float(np.clip(subj_h, 0, 1))) * (0.6 + 0.6 * t) * ctl(p, "bg_blur")
    if sigma > 0.8:
        bg = big_blur(bg, sigma)
    # match the photo's grain and softness so the plate doesn't look cleaner than the person
    noise = measure(rgb).noise_sigma
    if noise > 0.5:
        bg = bg + np.random.default_rng(3).normal(0, noise, bg.shape).astype(np.float32)

    fg = _decontaminate(rgb, alpha)
    fg = _harmonise(fg, alpha, np.clip(bg, 0, 255).astype(np.uint8), meta, (0.6 + 0.4 * t) * ctl(p, "match"))
    a = alpha[..., None]
    comp = fg * a + bg * (1 - a)
    # light wrap: scene light bleeding softly onto the person's edges
    r = max(3.0, max(h, w) / 200)
    wrap = (alpha * big_blur((1 - alpha).astype(np.float32), r))[..., None] * min(1.0, (0.55 + 0.3 * t) * ctl(p, "match"))
    comp = comp * (1 - wrap) + big_blur(bg, r * 1.5) * wrap
    # contact shadow, only when the feet are in frame (otherwise there is no ground to cast on)
    bottom = ys.max()
    if bottom < h * 0.96:
        shadow = np.zeros((h, w), np.float32)
        width = int((np.ptp(xs[ys > bottom - h * 0.05]) if (ys > bottom - h * 0.05).any() else np.ptp(xs)) * 0.8) + 8
        offset = {"left": 1, "right": -1}.get(meta.get("light_side"), 0) * width // 4
        cv2.ellipse(shadow, (int(xs[ys > bottom - h * 0.05].mean()) + offset, int(bottom)), (width, max(4, h // 60)), 0, 0, 360, 1, -1)
        shadow = cv2.GaussianBlur(shadow, (0, 0), h / 80) * (1 - alpha) * 0.4
        comp = comp * (1 - shadow[..., None])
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
    "beauty-glow": beauty_glow,
}
