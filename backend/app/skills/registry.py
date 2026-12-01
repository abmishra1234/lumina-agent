"""Skill registry: loads skill manifests from `.claude/skills/*/manifest.yaml`.

The same folders are Agent Skills for the Claude Agent SDK (SKILL.md), so the
router and the LLM agents share one source of truth.
"""
from __future__ import annotations

from functools import lru_cache

import yaml
from pydantic import BaseModel, Field

from app.config import get_settings


class SkillManifest(BaseModel):
    id: str
    name: str
    version: str = "1.0.0"
    tasks: list[str]
    tier: str  # device | cloud
    provider: str
    model: str
    licence: str
    commercial_use: bool = True
    cost: float = 0.0
    privacy_risk: float = 0.0
    eval: dict[str, float] = Field(default_factory=dict)
    latency_ms: int = 100
    fallbacks: list[str] = Field(default_factory=list)
    intensities: list[str] = Field(default_factory=lambda: ["subtle", "balanced", "bold"])

    @property
    def quality(self) -> float:
        return self.eval.get("quality", 0.5)

    @property
    def identity(self) -> float:
        return self.eval.get("identity", 0.9)


@lru_cache
def load_skills() -> dict[str, SkillManifest]:
    out: dict[str, SkillManifest] = {}
    for path in sorted(get_settings().skills_dir.glob("*/manifest.yaml")):
        data = yaml.safe_load(path.read_text())
        m = SkillManifest(**data)
        out[m.id] = m
    return out


def skills_for_task(task: str) -> list[SkillManifest]:
    return [m for m in load_skills().values() if task in m.tasks]


# ---------------------------------------------------------------------------
# Deficiency / refinement taxonomy (RFP 7.1.1)
# ---------------------------------------------------------------------------
TAXONOMY: dict[str, dict[str, str]] = {
    # exposure & light
    "low_light": {"category": "Exposure & Light", "label": "Dim / low light"},
    "underexposure": {"category": "Exposure & Light", "label": "Underexposed"},
    "overexposure": {"category": "Exposure & Light", "label": "Overexposed"},
    "blown_highlights": {"category": "Exposure & Light", "label": "Blown highlights"},
    "crushed_shadows": {"category": "Exposure & Light", "label": "Crushed shadows"},
    "harsh_flash": {"category": "Exposure & Light", "label": "Harsh flash"},
    "backlit_subject": {"category": "Exposure & Light", "label": "Backlit subject"},
    "uneven_face_lighting": {"category": "Exposure & Light", "label": "Uneven face lighting"},
    # colour
    "color_cast": {"category": "Colour", "label": "Colour cast / white balance"},
    "dull_colors": {"category": "Colour", "label": "Dull colours"},
    "washed_out": {"category": "Colour", "label": "Washed-out"},
    "unnatural_skin_tone": {"category": "Colour", "label": "Colour cast on skin"},
    "mixed_lighting": {"category": "Colour", "label": "Mixed lighting"},
    # sharpness & noise
    "motion_blur": {"category": "Sharpness & Noise", "label": "Motion blur"},
    "out_of_focus": {"category": "Sharpness & Noise", "label": "Soft focus"},
    "noise": {"category": "Sharpness & Noise", "label": "Sensor noise"},
    "jpeg_artifacts": {"category": "Sharpness & Noise", "label": "Compression artefacts"},
    "low_resolution": {"category": "Sharpness & Noise", "label": "Low resolution"},
    # composition
    "tilted_horizon": {"category": "Composition", "label": "Tilted horizon"},
    "poor_framing": {"category": "Composition", "label": "Framing"},
    "off_center": {"category": "Composition", "label": "Subject off-balance"},
    "cut_limbs": {"category": "Composition", "label": "Cut-off limbs"},
    "empty_space": {"category": "Composition", "label": "Too much empty space"},
    # pose & body language
    "lost_pose": {"category": "Pose & Body Language", "label": "Lost / unsure pose"},
    "slouching": {"category": "Pose & Body Language", "label": "Slouching"},
    "awkward_hands": {"category": "Pose & Body Language", "label": "Awkward hands"},
    "closed_eyes": {"category": "Pose & Body Language", "label": "Closed eyes"},
    "looking_away": {"category": "Pose & Body Language", "label": "Looking away"},
    "stiff_stance": {"category": "Pose & Body Language", "label": "Stiff stance"},
    # subject presence
    "dull_figure": {"category": "Subject Presence", "label": "Dull figure"},
    "low_subject_contrast": {"category": "Subject Presence", "label": "Subject blends into background"},
    "flat_expression": {"category": "Subject Presence", "label": "Flat expression"},
    "tired_look": {"category": "Subject Presence", "label": "Tired look"},
    # portrait detail
    "blemishes": {"category": "Portrait Detail", "label": "Blemishes"},
    "uneven_skin": {"category": "Portrait Detail", "label": "Uneven skin texture"},
    "under_eye": {"category": "Portrait Detail", "label": "Under-eye shadows"},
    # background & scene
    "clutter": {"category": "Background & Scene", "label": "Cluttered background"},
    "photobombers": {"category": "Background & Scene", "label": "Photobombers"},
    "unwanted_objects": {"category": "Background & Scene", "label": "Unwanted objects"},
    "boring_sky": {"category": "Background & Scene", "label": "Boring sky"},
    "ugly_backdrop": {"category": "Background & Scene", "label": "Unflattering backdrop"},
    # restoration
    "scratches": {"category": "Restoration", "label": "Scratches"},
    "fading": {"category": "Restoration", "label": "Faded colours"},
    "black_and_white": {"category": "Restoration", "label": "Black & white"},
}

# Creative refinements the user can add even if not detected as a deficiency
CREATIVE: dict[str, dict[str, str]] = {
    "relight": {"category": "Creative", "label": "Studio relight"},
    "cinematic_grade": {"category": "Creative", "label": "Cinematic colour grade"},
    "warmth": {"category": "Creative", "label": "Warm golden tones"},
    "background_blur": {"category": "Creative", "label": "Portrait bokeh"},
    "super_resolution": {"category": "Creative", "label": "Upscale 2x"},
    "subject_pop": {"category": "Creative", "label": "Subject pop"},
    "beauty_retouch": {"category": "Creative", "label": "Beauty retouch"},
    "beauty_glow": {"category": "Creative", "label": "Soft glow beauty filter"},
    "dream_scene": {"category": "Dream Scene", "label": "Embed in dream scene"},
    "colorize": {"category": "Restoration", "label": "Colourise"},
    "outpaint": {"category": "Composition", "label": "Extend canvas"},
}

# Fine-tune controls per skill: 0..2 multipliers on one aspect (1 = as designed), shown as
# sliders after a round renders so the user can adjust before committing.
CONTROLS: dict[str, list[dict[str, str]]] = {
    "portrait-retouch-fs": [{"id": "smooth", "label": "Skin smoothing"}, {"id": "under_eye", "label": "Dark circles & puffiness"},
                            {"id": "spots", "label": "Spot removal"}],
    "beauty-glow": [{"id": "glow", "label": "Glow"}, {"id": "warmth", "label": "Warmth"}, {"id": "vignette", "label": "Vignette"}],
    "classic-dream-composite": [{"id": "bg_blur", "label": "Background blur"}, {"id": "match", "label": "Match scene light"}],
}

# "Looks": one-tap presets that bundle several refinements. Users can combine
# any number of them; overlapping tasks keep the strongest intensity.
LOOKS: dict[str, dict] = {
    "beauty_filter": {"label": "Beauty filter", "description": "Soft-glow lens look, warm flattering light and smoother skin",
                      "tasks": {"beauty_glow": "balanced", "beauty_retouch": "balanced", "warmth": "subtle"}},
    "studio_portrait": {"label": "Studio portrait", "description": "Soft key light on your face, background gently blurred",
                        "tasks": {"relight": "balanced", "background_blur": "balanced", "subject_pop": "subtle", "beauty_retouch": "subtle"}},
    "clean_background": {"label": "Clean background", "description": "Removes clutter and mess behind you",
                         "tasks": {"clutter": "bold", "background_blur": "subtle"}},
    "pro_headshot": {"label": "Pro headshot", "description": "LinkedIn-ready: even light, smooth skin, tidy framing",
                     "tasks": {"relight": "balanced", "background_blur": "bold", "beauty_retouch": "balanced", "poor_framing": "subtle"}},
    "natural_glow": {"label": "Natural glow", "description": "True skin tones, softer skin, fresher eyes",
                     "tasks": {"color_cast": "subtle", "beauty_retouch": "balanced", "warmth": "subtle"}},
    "golden_hour": {"label": "Golden hour", "description": "Warm, sunset-style light",
                    "tasks": {"warmth": "bold", "relight": "subtle"}},
    "cinematic": {"label": "Cinematic", "description": "Film-style colour grade with a subject that pops",
                  "tasks": {"cinematic_grade": "balanced", "subject_pop": "balanced", "background_blur": "subtle"}},
    "vivid": {"label": "Vivid colour", "description": "Richer, livelier colours",
              "tasks": {"dull_colors": "balanced", "subject_pop": "subtle"}},
    "crisp_hd": {"label": "Crisp HD", "description": "Less noise, sharper detail, 2x resolution",
                 "tasks": {"noise": "subtle", "out_of_focus": "subtle", "super_resolution": "balanced"}},
    "confident_pose": {"label": "Confident pose", "description": "Upright posture and a fresher expression",
                       "tasks": {"stiff_stance": "balanced", "flat_expression": "subtle"}},
}

# Execution order to keep the plan conflict-free (RFP 6.1 Planner)
STAGE_ORDER = [
    ("restore", {"scratches", "fading", "black_and_white", "colorize"}),
    ("geometry", {"tilted_horizon"}),
    ("denoise", {"noise", "jpeg_artifacts"}),
    ("deblur", {"motion_blur", "out_of_focus"}),
    ("generative", {"lost_pose", "slouching", "awkward_hands", "closed_eyes", "looking_away", "stiff_stance",
                    "flat_expression", "photobombers", "unwanted_objects", "clutter", "boring_sky", "outpaint", "cut_limbs"}),
    ("scene", {"dream_scene", "ugly_backdrop"}),
    ("light", {"low_light", "underexposure", "crushed_shadows", "overexposure", "blown_highlights", "harsh_flash",
               "backlit_subject", "uneven_face_lighting", "relight"}),
    ("colour", {"color_cast", "unnatural_skin_tone", "mixed_lighting", "dull_colors", "washed_out", "cinematic_grade", "warmth"}),
    ("portrait", {"blemishes", "uneven_skin", "under_eye", "tired_look", "beauty_retouch"}),
    ("subject", {"dull_figure", "low_subject_contrast", "subject_pop"}),
    ("finish", {"beauty_glow"}),
    ("background", {"background_blur"}),
    ("framing", {"poor_framing", "off_center", "empty_space"}),
    ("upscale", {"low_resolution", "super_resolution"}),
]

# Refinements that change a person's identity-bearing appearance (RAI-01)
IDENTITY_SENSITIVE = {"lost_pose", "slouching", "awkward_hands", "closed_eyes", "looking_away", "stiff_stance",
                      "flat_expression", "tired_look", "blemishes", "uneven_skin", "under_eye", "beauty_retouch"}


def stage_of(task: str) -> int:
    for i, (_, tasks) in enumerate(STAGE_ORDER):
        if task in tasks:
            return i
    return len(STAGE_ORDER)


def has_device_skill(task: str) -> bool:
    return any(m.tier == "device" for m in skills_for_task(task))


def looks_catalogue() -> list[dict]:
    """Looks with the flags the UI needs to warn about cloud / identity limits."""
    out = []
    for key, look in LOOKS.items():
        tasks = look["tasks"]
        out.append({
            "id": key, "label": look["label"], "description": look["description"], "tasks": list(tasks),
            "needs_cloud": any(not has_device_skill(t) for t in tasks),
            "cloud_boost": any(m.tier == "cloud" for t in tasks for m in skills_for_task(t)),
            "identity": any(t in IDENTITY_SENSITIVE for t in tasks),
        })
    return out


def describe(task: str) -> dict[str, str]:
    return TAXONOMY.get(task) or CREATIVE.get(task) or {"category": "Other", "label": task.replace("_", " ").title()}
