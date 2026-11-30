"""Gemini image model wrapper for generative skills (relight, dream-scene, pose, persona)."""
from __future__ import annotations

import io
import logging

from PIL import Image

from app.config import get_settings
from app.core.consent import cloud_ok

log = logging.getLogger("lumina.gemini")
_client = None

GUARDRAIL = (
    "Hard rules: keep the exact identity, face shape, skin tone and ethnicity of every person; "
    "keep all clothing fully on and coverage unchanged; no nudity or sexualisation; "
    "photorealistic, natural result with no artefacts; do not add text, logos or watermarks; "
    "do not change anyone who is not the main subject except for technical fixes."
)


def _get_client():
    global _client
    s = get_settings()
    if not s.has_gemini:
        return None
    if _client is None:
        from google import genai

        _client = genai.Client(api_key=s.gemini_api_key)
    return _client


def available() -> bool:
    return get_settings().has_gemini and cloud_ok()


def edit_image(img: Image.Image, instruction: str, extra_images: list[Image.Image] | None = None) -> Image.Image | None:
    """Instruction-based image edit. Returns None on unavailability/failure (router falls back)."""
    client = _get_client()
    if client is None or not cloud_ok():
        return None
    from google.genai import types

    s = get_settings()
    buf = io.BytesIO()
    src = img.copy()
    src.thumbnail((1536, 1536))
    src.save(buf, format="PNG")
    parts: list = [types.Part.from_bytes(data=buf.getvalue(), mime_type="image/png")]
    for extra in extra_images or []:
        b2 = io.BytesIO()
        extra.save(b2, format="PNG")
        parts.append(types.Part.from_bytes(data=b2.getvalue(), mime_type="image/png"))
    parts.append(f"{instruction}\n\n{GUARDRAIL}")
    try:
        resp = client.models.generate_content(
            model=s.gemini_image_model,
            contents=parts,
            config=types.GenerateContentConfig(response_modalities=["IMAGE", "TEXT"]),
        )
        for cand in resp.candidates or []:
            for part in cand.content.parts or []:
                if getattr(part, "inline_data", None) and part.inline_data.data:
                    out = Image.open(io.BytesIO(part.inline_data.data)).convert("RGB")
                    if out.size != img.size:
                        out = out.resize(img.size, Image.LANCZOS)
                    return out
        log.warning("gemini returned no image (possibly safety-blocked)")
    except Exception as exc:
        log.warning("gemini edit failed: %s", exc)
    return None
