"""Gap Analyzer (RFP 7.6, FR-GAP-01..05).

Magnitudes and timelines come from a transparent, evidence-informed rule engine
(not the LLM). Vision-LLM adds per-feature observations and separates
photographic effects from physical change.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from app.agents.persona import FEATURES
from app.llm.claude import ask_json
from app.skills.vision import change_heatmap

LEVEL_FACTOR = {"subtle": 0.4, "balanced": 0.7, "realistic_max": 1.0}
CLASS_TEXT = {"A": "Lifestyle-achievable", "B": "Partly achievable — may need a professional", "C": "Photographic only (light, pose, camera)"}
PROFESSIONAL = {"under_eye": "dermatologist", "lip_hydration": "dermatologist", "lip_definition": "dermatologist / makeup artist",
                "beard_shape": "barber / dermatologist", "hair_volume": "dermatologist / trichologist", "smile_whitening": "dentist"}

# Evidence-informed rates (conservative): fat loss 0.5–1.0 % body weight / week;
# beginner lean mass +0.25–0.5 kg / month; skin turnover ~4–6 weeks.
def _fat_points(level: str, sex: str) -> tuple[float, float]:
    f = LEVEL_FACTOR[level]
    return round(2 * f + 1, 1), round(5 * f + 1, 1)  # body-fat percentage points (lo, hi)


def _weeks_for_fat(points: tuple[float, float], weight: float | None) -> tuple[int, int]:
    # ≈ 1 BF point ≈ 1–1.3 % body weight of fat; at 0.5–1 %/week
    lo = int(np.ceil(points[0] * 1.0 / 1.0))
    hi = int(np.ceil(points[1] * 1.3 / 0.5))
    return max(4, lo), max(8, hi)


def analyse(original: Image.Image, transformed: Image.Image, features: list[dict], profile: dict | None = None) -> dict:
    profile = profile or {}
    sex = profile.get("sex", "neutral")
    weight = profile.get("weight_kg")
    waist = profile.get("waist_cm")
    has_metrics = bool(weight and profile.get("height_cm"))
    items = []
    for f in features:
        fid, level = f["id"], f.get("level", "balanced")
        spec = FEATURES.get(fid)
        if not spec:
            continue
        cls = spec["class"]
        item = {"feature_id": fid, "feature": spec["label"], "area": spec["area"], "level": level,
                "achievability": cls, "achievability_text": CLASS_TEXT[cls], "change": spec["prompt"],
                "confidence": 0.55 if has_metrics else 0.35}
        if fid in {"core_abs", "waist_toning", "double_chin", "jawline", "physique_lean"}:
            pts = _fat_points(level, sex)
            wk = _weeks_for_fat(pts, weight)
            item["magnitude"] = {"body_fat_points": [-pts[1], -pts[0]],
                                 "waist_cm": [-round(pts[1] * 1.1, 1), -round(pts[0] * 0.8, 1)]}
            if weight:
                item["magnitude"]["weight_kg"] = [-round(weight * pts[1] * 0.011, 1), -round(weight * pts[0] * 0.009, 1)]
            if waist:
                item["magnitude"]["target_waist_cm"] = [round(waist - pts[1] * 1.1, 1), round(waist - pts[0] * 0.8, 1)]
            item["time_weeks"] = list(wk)
        elif fid in {"arms", "chest", "legs_glutes", "physique_athletic"}:
            f_ = LEVEL_FACTOR[level]
            item["magnitude"] = {"lean_mass_kg": [round(0.8 * f_, 1), round(2.5 * f_, 1)]}
            item["time_weeks"] = [int(10 + 10 * f_), int(20 + 30 * f_)]
        elif fid in {"skin_evenness", "skin_glow"}:
            item["time_weeks"] = [6, 12]
        elif fid == "posture":
            item["time_weeks"] = [4, 12]
        elif fid in {"eyebrow_shape", "eyebrow_arch"}:
            item["time_weeks"] = [0, 8]
        elif cls == "B":
            item["time_weeks"] = [4, 16]
            item["professional"] = PROFESSIONAL.get(fid, "professional")
        else:
            item["time_weeks"] = [0, 0]
        if cls == "B":
            item["professional"] = PROFESSIONAL.get(fid, "professional")
        items.append(item)
    # Always disclose the photographic component (lighting/pose/lens)
    items.append({"feature_id": "photographic", "feature": "Lighting, pose & camera", "area": "Photography",
                  "achievability": "C", "achievability_text": CLASS_TEXT["C"], "level": "-",
                  "change": "Part of the visual difference comes from light, angle and pose — reproducible with the same photo setup.",
                  "confidence": 0.8, "time_weeks": [0, 0]})

    obs = ask_json(
        "You are the Gap Analyzer. Follow the gap-analysis skill. Do not invent numbers.",
        "Image 1 is the original, image 2 the AI goal image. For each feature id "
        f"{[i['feature_id'] for i in items]} describe the observed change and confidence. "
        'JSON {"features":[{"feature_id","observed_change","confidence","notes"}]}',
        [original, transformed], max_tokens=1500,
    )
    if isinstance(obs, dict):
        by = {o.get("feature_id"): o for o in obs.get("features", [])}
        for it in items:
            o = by.get(it["feature_id"])
            if o:
                it["observed_change"] = str(o.get("observed_change", ""))[:240]
                it["notes"] = str(o.get("notes", ""))[:240]
    a_weeks = [i["time_weeks"][1] for i in items if i["achievability"] == "A" and i["time_weeks"][1]]
    return {
        "features": items,
        "overall_weeks": [min([i["time_weeks"][0] for i in items if i["achievability"] == "A"] or [0]), max(a_weeks or [0])],
        "disclosure": ("Estimates are coarse: images alone can't measure body composition. "
                       + ("Your entered metrics were used to refine them." if has_metrics else "Add height, weight and waist for better estimates.")),
        "class_legend": CLASS_TEXT,
    }


def heatmap(original: Image.Image, transformed: Image.Image) -> Image.Image:
    return Image.fromarray(change_heatmap(np.asarray(original), np.asarray(transformed)))
