from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from app.skills import classical
from app.skills.vision import identity_similarity

FIXTURE = Path(__file__).resolve().parents[2] / "frontend" / "e2e" / "fixtures" / "portrait.jpg"


@pytest.fixture(scope="module")
def portrait():
    if not FIXTURE.is_file():
        pytest.skip("portrait fixture missing")
    rgb = np.asarray(Image.open(FIXTURE).convert("RGB"))
    return cv2.resize(rgb, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)


def _skin_detail(rgb, mask):
    """High-frequency energy on skin: what reads as pores, lines and wrinkles."""
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    return float((np.abs(g - cv2.GaussianBlur(g, (0, 0), 2)) * mask).sum() / mask.sum())


def test_skin_mask_leaves_out_eyes_and_mouth(portrait):
    faces = classical.face_features(portrait)
    assert faces
    m = classical.skin_mask(portrait, faces)
    (ex, ey), _ = faces[0]["eyes"]
    mx, my = faces[0]["mouth"]
    assert m[int(ey), int(ex)] < 0.3 and m[int(my), int(mx)] < 0.3
    assert m.max() > 0.9


def test_sharpen_does_not_dig_into_skin(portrait):
    m = classical.skin_mask(portrait) > 0.8
    before = _skin_detail(portrait, m)
    assert _skin_detail(classical.sharpen(portrait, 1.0, {}), m) < before * 1.25


def test_beauty_retouch_softens_skin_and_keeps_identity(portrait):
    m = classical.skin_mask(portrait) > 0.8
    out = classical.retouch(portrait, 0.65, {})
    assert _skin_detail(out, m) < _skin_detail(portrait, m) * 0.9
    assert identity_similarity(portrait, out) >= 0.95
    assert out.shape == portrait.shape


def test_identity_check_still_catches_a_changed_face(portrait):
    from app.skills.vision import detect_faces

    x, y, w, h = detect_faces(portrait)[0]
    swapped = portrait.copy()
    face = portrait[y:y + h, x:x + w]
    swapped[y:y + h, x:x + w] = cv2.flip(face, 0)            # same pixels, different face structure
    assert identity_similarity(portrait, swapped) < 0.85
    brighter = cv2.convertScaleAbs(portrait, alpha=1.6, beta=25)   # tone-only edit: same person
    assert identity_similarity(portrait, brighter) >= 0.95


def test_skin_guard_blocks_added_texture_but_allows_smoothing(portrait):
    m = classical.skin_mask(portrait) > 0.8
    harsh = cv2.addWeighted(portrait, 2.5, cv2.GaussianBlur(portrait, (0, 0), 2), -1.5, 0)   # crude over-sharpen
    assert _skin_detail(classical.guard_skin(portrait, harsh), m) < _skin_detail(portrait, m) * 1.15
    smooth = cv2.bilateralFilter(portrait, 9, 40, 9)
    guarded = classical.guard_skin(portrait, smooth)
    assert _skin_detail(guarded, m) < _skin_detail(portrait, m) * 0.95                       # smoothing survives


def test_beauty_glow_is_gentle_and_keeps_identity(portrait):
    out = classical.beauty_glow(portrait, 0.65, {})
    assert out.shape == portrait.shape
    assert identity_similarity(portrait, out) >= 0.95
    assert abs(float(out.mean()) - float(portrait.mean())) < 25                              # a filter, not a relight


def test_cloud_output_gets_original_detail_back(portrait):
    from app.skills.generative import restore_detail

    h, w = portrait.shape[:2]
    small = cv2.resize(portrait, (w // 3, h // 3), interpolation=cv2.INTER_AREA)            # model works at ~1K
    gen = cv2.resize(cv2.convertScaleAbs(small, alpha=1.2, beta=10), (w, h), interpolation=cv2.INTER_LANCZOS4)
    restored = restore_detail(portrait, gen)

    def fine(im):
        g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY).astype(np.float32)
        return (g - cv2.GaussianBlur(g, (0, 0), 1.0)).ravel()

    ref = fine(portrait)
    assert np.corrcoef(fine(restored), ref)[0, 1] > np.corrcoef(fine(gen), ref)[0, 1] + 0.15  # real detail is back
    assert abs(float(restored.mean()) - float(gen.mean())) < 3                                # model's light kept


def test_retouch_heals_dark_spots_on_face_and_neck(portrait):
    f = classical.face_features(portrait)[0]
    x, y, w, h = f["box"]
    spotted = portrait.copy()
    pts = [(int(x + w * fx), int(y + h * fy)) for fx, fy in [(0.2, 0.6), (0.8, 0.62), (0.3, 0.3), (0.55, 1.05)]]
    for px, py in pts:
        cv2.circle(spotted, (px, py), 3, (30, 20, 15), -1)
    out = classical.retouch(spotted, 0.65, {})
    before = cv2.cvtColor(spotted, cv2.COLOR_RGB2GRAY).astype(np.float32)
    after = cv2.cvtColor(out, cv2.COLOR_RGB2GRAY).astype(np.float32)
    healed = sum(after[py, px] - before[py, px] > 15 for px, py in pts)
    assert healed >= 3


def test_skin_mask_reaches_the_neck_but_not_the_eyes(portrait):
    f = classical.face_features(portrait)[0]
    x, y, w, h = f["box"]
    m = classical.skin_mask(portrait)
    (ex, ey), _ = f["eyes"]
    assert m[int(ey), int(ex)] < 0.3
    assert m[int(y + h * 1.02), int(x + w * 0.5)] > 0.5      # just below the chin
