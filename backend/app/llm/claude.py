"""Thin, defensive wrapper over the Anthropic Messages API (vision + JSON)."""
from __future__ import annotations

import base64
import io
import json
import logging
import re
from typing import Any

from PIL import Image

from app.config import get_settings
from app.core.consent import cloud_ok

log = logging.getLogger("lumina.claude")
_client = None


def _get_client():
    global _client
    s = get_settings()
    if not s.has_claude:
        return None
    if _client is None:
        import anthropic

        _client = anthropic.Anthropic(api_key=s.anthropic_api_key)
    return _client


def _img_block(img: Image.Image, max_side: int = 1280) -> dict:
    im = img.copy()
    im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85)
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()},
    }


def extract_json(text: str) -> Any:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1)
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("no JSON found in model output")


def ask_json(
    system: str,
    prompt: str,
    images: list[Image.Image] | None = None,
    fast: bool = False,
    max_tokens: int = 2500,
) -> Any | None:
    """Return parsed JSON, or None when Claude is unavailable / fails (callers fall back)."""
    client = _get_client()
    if client is None or not cloud_ok():
        return None
    s = get_settings()
    content: list[dict] = [_img_block(i) for i in (images or [])]
    content.append({"type": "text", "text": prompt + "\n\nRespond with JSON only."})
    try:
        msg = client.messages.create(
            model=s.claude_fast_model if fast else s.claude_model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": content}],
        )
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    except Exception as exc:  # network, auth – never break the loop
        log.warning("claude ask_json failed: %s", exc)
        return None
    try:
        return extract_json(text)
    except Exception as exc:  # parsing
        log.warning("claude ask_json failed: %s (stop_reason=%s, output=%r)", exc, getattr(msg, "stop_reason", None),
                    text[:300])
        return None


def ask_text(system: str, prompt: str, fast: bool = True, max_tokens: int = 1200) -> str | None:
    client = _get_client()
    if client is None or not cloud_ok():
        return None
    s = get_settings()
    try:
        msg = client.messages.create(
            model=s.claude_fast_model if fast else s.claude_model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    except Exception as exc:
        log.warning("claude ask_text failed: %s", exc)
        return None
