"""Cloud-tier generative skills (Gemini image model, instruction prompts).

Each handler returns None when the provider is unavailable or refuses; the
Executor then walks the manifest fallback chain (RFP 7.3.1: never fail silently).
"""
from __future__ import annotations

from collections.abc import Callable

import cv2
import numpy as np
from PIL import Image

from app.llm import gemini
from app.skills.classical import big_blur

INTENSITY_WORD = {0.35: "subtle, barely noticeable", 0.65: "balanced, natural", 1.0: "bold but still photorealistic"}


def _word(t: float) -> str:
    return INTENSITY_WORD[min(INTENSITY_WORD, key=lambda k: abs(k - t))]


# Image models drift toward a stylised, over-processed look unless told otherwise.
NATURAL = (" Keep it looking like a real, untouched-camera photo: natural skin texture (no plastic or waxy skin, "
           "no added wrinkles), no HDR or over-sharpened look, and no light rays, lens flares, sparkles or glow effects "
           "that aren't in the original.")


def restore_detail(src: np.ndarray, gen: np.ndarray) -> np.ndarray:
    """Put the original photo's real detail back into a cloud edit.

    Cloud image models work at ~1K pixels, so their output is upscaled back to the
    photo's size: faces turn soft, waxy or blocky. Wherever the edit kept the layout
    (same structure, new light/colour) we keep the model's light and colour but the
    original's fine detail. Where the model really changed something (removed an
    object, new pose, new scene) structure no longer matches and its output stays.
    """
    if gen.shape != src.shape:
        gen = cv2.resize(gen, (src.shape[1], src.shape[0]), interpolation=cv2.INTER_LANCZOS4)
    h, w = src.shape[:2]
    s = max(2.0, max(h, w) / 700)                       # detail finer than the model's working resolution
    fs, fg = src.astype(np.float32), gen.astype(np.float32)
    restored = cv2.GaussianBlur(fg, (0, 0), s) + 0.85 * (fs - cv2.GaussianBlur(fs, (0, 0), s))
    # local structural agreement (normalised cross-correlation of mid-scale luminance)
    a = cv2.GaussianBlur(cv2.cvtColor(src, cv2.COLOR_RGB2GRAY).astype(np.float32), (0, 0), s)
    b = cv2.GaussianBlur(cv2.cvtColor(gen, cv2.COLOR_RGB2GRAY).astype(np.float32), (0, 0), s)
    ws = s * 6
    ma, mb = big_blur(a, ws), big_blur(b, ws)
    va = big_blur(a * a, ws) - ma * ma
    vb = big_blur(b * b, ws) - mb * mb
    cov = big_blur(a * b, ws) - ma * mb
    ncc = cov / np.sqrt(np.maximum(va * vb, 1e-3))
    flat = (va < 4) & (vb < 4)                          # featureless in both: nothing can be misplaced
    agree = np.where(flat, 1.0, np.clip((ncc - 0.55) / 0.3, 0, 1)).astype(np.float32)
    agree = big_blur(agree, ws)[..., None]
    return np.clip(fg * (1 - agree) + restored * agree, 0, 255).astype(np.uint8)


def _run(rgb: np.ndarray, instruction: str, extra: list[Image.Image] | None = None) -> np.ndarray | None:
    out = gemini.edit_image(Image.fromarray(rgb), instruction + NATURAL, extra)
    return None if out is None else restore_detail(rgb, np.asarray(out))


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
        ("Place the main person from the first image into the second image, which is the exact background to use "
         f"({p.get('scene_prompt', 'a travel destination')}); keep that background's place, composition and landmarks. "
         if p.get("_plate") else
         f"Place the main person from this photo into this scene: {p.get('scene_prompt', 'a golden-hour beach')}. ")
        + "Keep the person at the same position and size in the frame. "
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
        plates = None
        if skill_id == "gen-dream-scene" and p.get("scene_key"):
            from app.skills import scenes

            loaded = scenes.load_plate(p["scene_key"])
            if loaded is not None:                       # give the model the chosen background itself
                plates = [Image.fromarray(loaded[0]).resize((1536, int(1536 * loaded[0].shape[0] / loaded[0].shape[1])))]
                p = {**p, "_plate": True}
        hint = p.get("feedback_hint")
        instruction = prompt_fn(t, p) + (f" User guidance: {hint}" if hint else "")
        return _run(rgb, instruction, plates)

    return handler


HANDLERS = {sid: make_handler(sid) for sid in PROMPTS}
