"""Deficiency Detector + Scene Understanding agent (FR-DET-01..04).

Fuses deterministic CV measurements (always available, explainable) with a
vision-LLM semantic pass (pose, expression, clutter, scene type) when Claude is
configured. Produces the Image Health Report.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from app.llm.claude import ask_json
from app.skills.registry import TAXONOMY, describe, skills_for_task
from app.skills.vision import measure, quality_score

SKILL_PROMPT_PATH = "image-deficiency-detection"


def _heuristics(rgb: np.ndarray) -> tuple[list[dict], dict]:
    m = measure(rgb)
    out: list[dict] = []

    def add(t: str, sev: float, why: str, region: str = "global"):
        sev = int(np.clip(sev, 0, 100))
        if sev >= 15:
            out.append({"type": t, "severity": sev, "explanation": why, "region": region, "source": "cv"})

    if m.brightness < 110:
        add("low_light", (110 - m.brightness) * 1.1, "The photo is darker than ideal; details hide in shadow.")
    if m.shadows_clip > 0.04:
        add("crushed_shadows", m.shadows_clip * 600, "Some shadow areas have turned pure black.")
    if m.brightness > 170 or m.highlights_clip > 0.05:
        add("overexposure", max((m.brightness - 165) * 1.4, m.highlights_clip * 500), "Bright areas look washed out.")
    if m.cast > 0.12 and not m.grayscale:
        add("color_cast", (m.cast - 0.08) * 260, f"There's a {m.cast_dir} tint across the image.")
    if m.colorfulness < 28 and not m.grayscale:
        add("dull_colors", (28 - m.colorfulness) * 3, "Colours look flat and muted.")
    if m.contrast < 42:
        add("washed_out", (42 - m.contrast) * 2.2, "Low contrast makes the photo look hazy.")
    if m.sharpness < 120:
        add("out_of_focus", (120 - m.sharpness) * 0.7, "Fine detail is soft or slightly blurred.")
    if m.noise_sigma > 4:
        add("noise", (m.noise_sigma - 3) * 12, "Visible grain/noise, typical of low-light shots.")
    if abs(m.tilt_deg) > 0.8:
        add("tilted_horizon", abs(m.tilt_deg) * 18, f"The horizon tilts about {abs(m.tilt_deg):.1f}°.")
    if m.megapixels < 1.0:
        add("low_resolution", (1.0 - m.megapixels) * 90, "Resolution is low for sharing or printing.")
    if m.grayscale:
        add("black_and_white", 40, "This is a black-and-white photo — it can be colourised.")
    if m.faces:
        x, y, w, h = m.faces[0]
        face = rgb[y:y + h, x:x + w]
        if face.size and face.mean() < m.brightness * 0.82:
            add("uneven_face_lighting", (m.brightness - face.mean()) * 1.3, "The face is darker than the rest of the scene.", "face")
        fw = w / rgb.shape[1]
        cx = (x + w / 2) / rgb.shape[1]
        if fw < 0.08:
            add("empty_space", (0.08 - fw) * 600, "The subject is small in the frame.", "subject")
        if abs(cx - 0.5) > 0.3:
            add("off_center", abs(cx - 0.5) * 120, "The subject sits awkwardly close to the edge.", "subject")
        add("dull_figure", 30 if m.contrast < 55 else 10, "The subject could stand out more from the background.", "subject")
    scene = "portrait" if len(m.faces) == 1 else "group" if len(m.faces) > 1 else ("night" if m.brightness < 70 else "landscape")
    if m.grayscale:
        scene = "old_photo"
    return out, {"scene_type": scene, "people_count": len(m.faces), "metrics": m.as_dict()}


_SEVERITY_WORDS = {"none": 0, "minimal": 10, "very low": 10, "low": 25, "minor": 25, "mild": 25, "slight": 25,
                   "moderate": 50, "medium": 50, "high": 75, "major": 75, "significant": 75, "severe": 90,
                   "very high": 90, "critical": 95, "extreme": 95}


def _severity(value, default: int = 40) -> int:
    """Coerce an LLM severity (int, float, "70", "70%", 0..1 fraction or a word like "medium") to 0..100."""
    if isinstance(value, bool):
        return default
    if isinstance(value, str):
        s = value.strip().lower().rstrip("%").strip()
        if s in _SEVERITY_WORDS:
            return _SEVERITY_WORDS[s]
        try:
            value = float(s)
        except ValueError:
            return default
    if isinstance(value, int | float):
        v = float(value)
        if 0 < v <= 1 and not float(v).is_integer():
            v *= 100   # 0.7 → 70
        return int(np.clip(round(v), 0, 100))
    return default


def detect(img: Image.Image) -> dict:
    rgb = np.asarray(img)
    found, ctx = _heuristics(rgb)
    llm = ask_json(
        "You are the Deficiency Detector agent. Follow the image-deficiency-detection skill: "
        "be precise, kind and non-judgemental; only report visible issues.",
        "Analyse this photo. Taxonomy ids allowed: " + ", ".join(TAXONOMY) +
        '. Return {"scene_type":..., "people_count":..., "deficiencies":[{"type","severity","region","explanation"}]}. '
        "severity must be an integer from 0 (none) to 100 (severe).",
        [img],
    )
    if isinstance(llm, dict):
        ctx["scene_type"] = llm.get("scene_type", ctx["scene_type"])
        ctx["source"] = "cv+claude-vision"
        by_type = {d["type"]: d for d in found}
        defs = llm.get("deficiencies")
        for d in defs if isinstance(defs, list) else []:
            if not isinstance(d, dict):
                continue
            t = d.get("type")
            if t not in TAXONOMY:
                continue
            d = {"type": t, "severity": _severity(d.get("severity")), "region": str(d.get("region") or "global"),
                 "explanation": str(d.get("explanation", ""))[:160], "source": "vision-llm"}
            if t in by_type:  # fuse: take the max severity, prefer the LLM's wording
                by_type[t]["severity"] = max(by_type[t]["severity"], d["severity"])
                by_type[t]["explanation"] = d["explanation"] or by_type[t]["explanation"]
            else:
                by_type[t] = d
        found = list(by_type.values())
    else:
        ctx["source"] = "cv"

    q = quality_score(rgb)
    items = []
    for d in sorted(found, key=lambda d: -d["severity"]):
        info = describe(d["type"])
        skills = skills_for_task(d["type"])
        items.append({
            **d,
            "id": d["type"],
            "category": info["category"],
            "label": info["label"],
            "suggested_skills": [s.id for s in skills],
            "available": bool(skills),
            "est_gain": round(min(d["severity"] * 0.18, 15), 1),  # est. quality points recovered
        })
    auto_best = [i["id"] for i in items if i["available"] and i["severity"] >= 30][:5]
    return {
        "overall_score": q,
        "scene_type": ctx["scene_type"],
        "people_count": ctx["people_count"],
        "deficiencies": items,
        "top_issues": [i["id"] for i in items[:5]],
        "auto_best": auto_best,
        "source": ctx["source"],
        "metrics": ctx["metrics"],
    }
