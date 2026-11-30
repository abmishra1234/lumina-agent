"""Cloud-tier generative skills (Gemini image model, instruction prompts).

Each handler returns None when the provider is unavailable or refuses; the
Executor then walks the manifest fallback chain (RFP 7.3.1: never fail silently).
"""
from __future__ import annotations

from collections.abc import Callable

import numpy as np
from PIL import Image

from app.llm import gemini

INTENSITY_WORD = {0.35: "subtle, barely noticeable", 0.65: "balanced, natural", 1.0: "bold but still photorealistic"}


def _word(t: float) -> str:
    return INTENSITY_WORD[min(INTENSITY_WORD, key=lambda k: abs(k - t))]


def _run(rgb: np.ndarray, instruction: str) -> np.ndarray | None:
    out = gemini.edit_image(Image.fromarray(rgb), instruction)
    return None if out is None else np.asarray(out)


PROMPTS: dict[str, Callable[[float, dict], str]] = {
    "gen-relight": lambda t, p: (
        f"Relight this photo like a professional portrait/photo studio would: {_word(t)} change. "
        "Fix dim, harsh or uneven lighting, lift the subject's face with soft key light, recover shadows, keep the scene's mood."
    ),
    "gen-pose-refine": lambda t, p: (
        f"Refine the main subject's pose and presence ({_word(t)}): confident upright posture, relaxed natural hands, "
        "eyes open looking toward camera, natural stance. Keep the same person, clothes, background and framing."
    ),
    "gen-object-removal": lambda t, p: (
        "Remove distracting background objects, clutter and any strangers/photobombers. Reconstruct the background "
        "realistically. Do not modify the main subject at all."
    ),
    "gen-sky-replace": lambda t, p: (
        f"Replace the dull sky with a beautiful, believable {p.get('sky', 'golden-hour sky with soft clouds')} "
        "and relight the foreground consistently. Do not change people."
    ),
    "gen-dream-scene": lambda t, p: (
        f"Place the main person from this photo into this scene: {p.get('scene_prompt', 'a golden-hour beach')}. "
        "Match light direction, colour temperature, perspective, scale, depth of field and film grain; add physically "
        "plausible contact shadows, reflections and edge light wrap. Same person, same face, same outfit"
        + (f", adapt outfit lightly to the scene ({p['outfit']})" if p.get("outfit") else "")
        + ". Photorealistic travel photo."
    ),
    "gen-colorize": lambda t, p: "Colourise this black-and-white photo with historically plausible, natural colours.",
    "gen-expression": lambda t, p: (
        f"Give the main subject a fresher, more engaged expression ({_word(t)}): soft genuine smile, brighter eyes, "
        "less tired look. Same identity."
    ),
    "gen-outpaint": lambda t, p: "Extend the canvas so no limbs are cut off and the subject has breathing room; seamless continuation.",
}


def make_handler(skill_id: str):
    def handler(rgb: np.ndarray, t: float, p: dict) -> np.ndarray | None:
        prompt_fn = PROMPTS.get(skill_id)
        if prompt_fn is None:
            return None
        extra = p.get("feedback_hint")
        instruction = prompt_fn(t, p) + (f" User guidance: {extra}" if extra else "")
        return _run(rgb, instruction)

    return handler


HANDLERS = {sid: make_handler(sid) for sid in PROMPTS}
