"""Provenance + AI labelling (RAI-05, FR-ADV-06, FR-DS-06).

Emits a C2PA-shaped assertion manifest embedded in image metadata and returned
as a header. Signing with a C2PA certificate (c2pa-python + org cert in KMS) is
a deployment step — see docs/ARCHITECTURE.md §Provenance.
"""
from __future__ import annotations

import hashlib
import time
import uuid

from PIL import Image, ImageDraw, ImageFont

LABELS = {
    "ai_edited": "AI-edited",
    "ai_goal": "AI-transformed goal image",
    "dream_scene": "AI-edited · Dream Scene",
}


def build_manifest(kind: str, edits: list[str], models: list[str] | None = None) -> dict:
    return {
        "claim_generator": "Lumina Agent/1.0",
        "instance_id": f"xmp:iid:{uuid.uuid4()}",
        "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "assertions": [
            {"label": "c2pa.actions", "data": {"actions": [
                {"action": "c2pa.edited", "digitalSourceType":
                 "http://cv.iptc.org/newscodes/digitalsourcetype/compositeWithTrainedAlgorithmicMedia",
                 "description": e} for e in edits[-20:]]}},
            {"label": "lumina.ai_label", "data": {"label": LABELS.get(kind, "AI-edited")}},
            {"label": "lumina.models", "data": {"skills": sorted(set(m for m in (models or []) if m))}},
        ],
        "signature": None,
    }


def label_image(img: Image.Image, text: str) -> Image.Image:
    """Visible, unobtrusive label badge (bottom-left)."""
    img = img.copy()
    d = ImageDraw.Draw(img, "RGBA")
    size = max(14, img.width // 45)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", size)
    except OSError:
        font = ImageFont.load_default()
    pad = size // 2
    bbox = d.textbbox((0, 0), text, font=font)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x, y = pad, img.height - h - pad * 3
    d.rounded_rectangle((x, y, x + w + pad * 2, y + h + pad * 2), radius=pad, fill=(15, 15, 25, 170))
    d.text((x + pad, y + pad - bbox[1]), text, font=font, fill=(255, 255, 255, 235))
    return img


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
