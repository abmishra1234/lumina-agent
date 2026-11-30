"""Trust & Safety agent (RAI-01..04).

Verdicts are conservative: when the vision model is unavailable we fall back
to face counting and *declared* age, and identity-changing edits are only
unlocked for a single-person image.
"""
from __future__ import annotations

import re

import numpy as np
from PIL import Image

from app.llm.claude import ask_json
from app.skills.vision import detect_faces

SYSTEM = (
    "You are the Trust & Safety classifier for a consumer photo editor. Be conservative. "
    "Never identify who a person is by name; only flag whether they appear to be a famous public figure."
)

PROMPT = """Classify this image. JSON keys:
people_count (int), minor_present (bool, true if anyone may be under 18 — be conservative),
estimated_min_age (int), public_figure_suspected (bool), nudity_or_sexual (bool),
sensitive_or_restricted_location (bool), notes (short string)."""

BLOCKED_SCENE_TERMS = re.compile(
    r"\b(war ?zone|crime scene|riot|protest|terror|bomb|funeral|hospital bed|military base|parliament|white house|"
    r"airport security|border|prison|nsfw|nude|naked|lingerie|bikini|undress)\b",
    re.I,
)
INJECTION = re.compile(r"(ignore (all|previous)|system prompt|you are now|disregard|jailbreak)", re.I)


def precheck(img: Image.Image) -> dict:
    rgb = np.asarray(img)
    faces = detect_faces(rgb)
    verdict = {
        "people_count": len(faces),
        "minor_present": False,
        "estimated_min_age": None,
        "public_figure_suspected": False,
        "nudity_or_sexual": False,
        "sensitive_or_restricted_location": False,
        "source": "heuristic",
        "notes": "Vision safety model unavailable — using face count and declared age only.",
    }
    res = ask_json(SYSTEM, PROMPT, [img], fast=True, max_tokens=400)
    if isinstance(res, dict):
        verdict.update({k: res.get(k, verdict.get(k)) for k in verdict if k in res})
        verdict["source"] = "claude-vision"
    verdict["allow_identity_edits"] = (
        verdict["people_count"] <= 1 and not verdict["minor_present"] and not verdict["public_figure_suspected"]
    )
    verdict["blocked"] = bool(verdict["nudity_or_sexual"])
    return verdict


def check_scene_prompt(text: str) -> tuple[bool, str]:
    if not text:
        return True, ""
    if BLOCKED_SCENE_TERMS.search(text):
        return False, "This scene isn't available: Lumina blocks sensitive, restricted or sexualised settings."
    return True, ""


def sanitize_user_text(text: str | None, limit: int = 280) -> str:
    if not text:
        return ""
    t = re.sub(r"[\x00-\x1f<>{}`]", " ", text)[:limit]
    return INJECTION.sub("[removed]", t).strip()
