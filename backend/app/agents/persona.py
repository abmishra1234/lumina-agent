"""Advance Mode — Persona Transformation agent + feature catalogue (RFP 7.5).

Consent-gated, adult-only, own-likeness-only, realistic caps by default
(FR-ADV-01..06, RAI-01..06). No extreme presets exist in the catalogue at all.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from app.core.provenance import label_image
from app.llm import gemini
from app.skills import classical

LEVELS = {"subtle": 0.35, "balanced": 0.65, "realistic_max": 0.8}  # "Realistic" cap; no beyond-healthy level exists

# id: (area, label, catalogues, achievability, prompt fragment, device fallback)
FEATURES: dict[str, dict] = {
    "eyebrow_shape":   {"area": "Eyebrows", "label": "Eyebrow shape & symmetry", "for": ["men", "women", "neutral"], "class": "A",
                        "prompt": "neatly groomed, symmetric eyebrows with natural density", "fallback": None},
    "eyebrow_arch":    {"area": "Eyebrows", "label": "Brow arch & definition", "for": ["women", "neutral"], "class": "A",
                        "prompt": "softly defined natural brow arch", "fallback": None},
    "under_eye":       {"area": "Eyes", "label": "Under-eye circles & puffiness", "for": ["men", "women", "neutral"], "class": "B",
                        "prompt": "rested eyes with reduced dark circles and puffiness, texture preserved", "fallback": "portrait-retouch-fs"},
    "eye_brightness":  {"area": "Eyes", "label": "Eye brightness", "for": ["men", "women", "neutral"], "class": "C",
                        "prompt": "slightly brighter, clearer eyes from better light", "fallback": None},
    "lip_hydration":   {"area": "Lips", "label": "Lip hydration & evenness", "for": ["men", "women", "neutral"], "class": "B",
                        "prompt": "hydrated lips with even natural colour", "fallback": None},
    "lip_definition":  {"area": "Lips", "label": "Lip definition (bounded)", "for": ["women", "neutral"], "class": "B",
                        "prompt": "slightly more defined lip line, same lip size and shape", "fallback": None},
    "skin_evenness":   {"area": "Skin", "label": "Skin tone evenness & texture", "for": ["men", "women", "neutral"], "class": "A",
                        "prompt": "healthier, more even skin with fewer acne marks; real pores kept; same skin tone (never lighter)", "fallback": "portrait-retouch-fs"},
    "skin_glow":       {"area": "Skin", "label": "Healthy glow", "for": ["women", "neutral"], "class": "A",
                        "prompt": "healthy natural glow from hydration and sleep; same skin tone", "fallback": "portrait-retouch-fs"},
    "double_chin":     {"area": "Jaw & Chin", "label": "Double-chin reduction", "for": ["men", "women", "neutral"], "class": "A",
                        "prompt": "reduced submental fat under the chin as from moderate overall fat loss", "fallback": None},
    "jawline":         {"area": "Jaw & Chin", "label": "Jawline definition", "for": ["men", "women", "neutral"], "class": "A",
                        "prompt": "a more defined jawline as from leaner face and better posture; bone structure unchanged", "fallback": None},
    "beard_shape":     {"area": "Hair", "label": "Beard shape & fullness", "for": ["men", "neutral"], "class": "B",
                        "prompt": "a neatly shaped, evenly groomed beard", "fallback": None},
    "hair_volume":     {"area": "Hair", "label": "Hair volume & frizz control", "for": ["women", "men", "neutral"], "class": "B",
                        "prompt": "healthier hair with more volume and less frizz, same colour and style", "fallback": None},
    "smile_whitening": {"area": "Smile & Teeth", "label": "Natural teeth whitening", "for": ["men", "women", "neutral"], "class": "B",
                        "prompt": "naturally whiter teeth (natural shade, not bright white)", "fallback": None},
    "posture":         {"area": "Posture", "label": "Upright posture & shoulder alignment", "for": ["men", "women", "neutral"], "class": "A",
                        "prompt": "upright posture with level, relaxed shoulders", "fallback": None},
    "core_abs":        {"area": "Torso / Core", "label": "Belly-fat reduction → visible abs", "for": ["men", "neutral"], "class": "A",
                        "prompt": "reduced belly fat with athletic visible abdominal definition that follows torso curvature and lighting",
                        "fallback": None, "levels": {"subtle": "flatter stomach, faint 4-pack outline", "balanced": "lean athletic stomach with a visible 4-6 pack",
                                                     "realistic_max": "defined 6-pack at a healthy athletic body-fat (not stage-lean)"}},
    "waist_toning":    {"area": "Torso / Core", "label": "Waist toning & flat stomach", "for": ["women", "neutral"], "class": "A",
                        "prompt": "a flatter, toned stomach and naturally toned waist (healthy proportions, no extreme waist reduction)", "fallback": None,
                        "levels": {"subtle": "slightly flatter stomach", "balanced": "flat, toned stomach with light core definition",
                                   "realistic_max": "athletic toned core with subtle definition at a healthy body-fat"}},
    "chest":           {"area": "Torso / Core", "label": "Chest definition", "for": ["men", "neutral"], "class": "A",
                        "prompt": "moderately more defined chest musculature, natural", "fallback": None},
    "arms":            {"area": "Arms & Shoulders", "label": "Arm & shoulder tone", "for": ["men", "women", "neutral"], "class": "A",
                        "prompt": "naturally toned arms and shoulders (biceps, triceps, deltoids), not bodybuilder size", "fallback": None},
    "legs_glutes":     {"area": "Legs & Glutes", "label": "Leg & glute tone", "for": ["men", "women", "neutral"], "class": "A",
                        "prompt": "naturally toned legs and glutes", "fallback": None},
    "physique_lean":   {"area": "Overall Physique", "label": "Lean preset", "for": ["men", "women", "neutral"], "class": "A",
                        "prompt": "an overall leaner, healthy physique", "fallback": None},
    "physique_athletic": {"area": "Overall Physique", "label": "Athletic preset", "for": ["men", "women", "neutral"], "class": "A",
                        "prompt": "an athletic, fit, healthy physique", "fallback": None},
}


def catalogue(kind: str) -> list[dict]:
    kind = kind if kind in {"men", "women", "neutral"} else "neutral"
    return [{"id": k, **{x: v[x] for x in ("area", "label", "class")}, "levels": list(LEVELS)} for k, v in FEATURES.items() if kind in v["for"]]


def clamp(features: list[dict]) -> list[dict]:
    out = []
    for f in features:
        if f["id"] not in FEATURES:
            continue
        lvl = f.get("level", "balanced")
        out.append({"id": f["id"], "level": lvl if lvl in LEVELS else "realistic_max"})  # anything beyond cap → cap
    return out[:8]


def transform(img: Image.Image, features: list[dict]) -> tuple[Image.Image, list[dict]]:
    """Apply consented refinements. Returns labelled goal image + per-feature execution log."""
    feats = clamp(features)
    log: list[dict] = []
    parts = []
    for f in feats:
        spec = FEATURES[f["id"]]
        level_desc = spec.get("levels", {}).get(f["level"], {"subtle": "subtle", "balanced": "natural, moderate", "realistic_max": "noticeable but realistic for 6-12 months of healthy effort"}[f["level"]])
        parts.append(f"- {spec['label']}: {spec['prompt']} ({level_desc})")
    result = None
    if parts and gemini.available():
        instruction = (
            "Create a realistic, aspirational 'goal' version of THIS SAME adult person that a healthy adult could reach "
            "in about 6–12 months of consistent training, nutrition, sleep and grooming. Apply only these changes:\n"
            + "\n".join(parts)
            + "\nKeep exact facial identity, ethnicity, skin tone, age, clothing (fully on, same coverage), background, "
            "camera angle and lighting. No extreme thinness, no hyper-muscular look, no body-builder stage leanness."
        )
        result = gemini.edit_image(img, instruction)
        log = [{"id": f["id"], "level": f["level"], "engine": "gemini" if result is not None else None} for f in feats]
    if result is None:  # device fallback: only features with a classical approximation
        rgb = np.asarray(img)
        log = []
        for f in feats:
            fb = FEATURES[f["id"]]["fallback"]
            if fb and fb in classical.HANDLERS:
                rgb = classical.HANDLERS[fb](rgb, LEVELS[f["level"]], {})
                log.append({"id": f["id"], "level": f["level"], "engine": fb})
            else:
                log.append({"id": f["id"], "level": f["level"], "engine": None,
                            "note": "Needs the generative engine (configure GEMINI_API_KEY and allow cloud)."})
        result = Image.fromarray(rgb)
    return label_image(result, "AI-transformed goal image"), log
