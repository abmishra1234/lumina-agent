"""Refinement Planner + Skill & Model Router (RFP 6.1, 7.3).

Router score = w1·Quality + w2·Identity − w3·Latency − w4·Cost − w5·PrivacyRisk
with hard constraints: commercial licence, provider availability, user cloud
consent, identity-edit permission. Cloud is preferred only when its quality
gain over the best device skill beats `router_cloud_gain_threshold`.
"""
from __future__ import annotations

import logging

from app.config import get_settings
from app.llm import gemini
from app.skills.registry import IDENTITY_SENSITIVE, LOOKS, SkillManifest, describe, load_skills, skills_for_task, stage_of

log = logging.getLogger("lumina.router")
INTENSITY = {"subtle": 0.35, "balanced": 0.65, "bold": 1.0}


def _available(m: SkillManifest) -> bool:
    if m.provider == "gemini":
        return gemini.available()
    return True


def score(m: SkillManifest) -> float:
    w = get_settings().weights()
    latency = min(m.latency_ms / 12000, 1)
    return round(
        w["quality"] * m.quality + w["identity"] * m.identity - w["latency"] * latency - w["cost"] * m.cost - w["privacy"] * m.privacy_risk,
        4,
    )


def route(task: str, cloud_allowed: bool, allow_identity: bool) -> dict:
    """Return a binding {skill, fallbacks, reasons, tier} or an unavailable verdict."""
    s = get_settings()
    reasons: list[str] = []
    if task in IDENTITY_SENSITIVE and not allow_identity:
        return {"skill": None, "reasons": ["Blocked by Trust & Safety: identity-changing edits need a single, adult, consenting subject (RAI-01)."]}
    cands = []
    for m in skills_for_task(task):
        if not m.commercial_use:
            reasons.append(f"{m.id}: excluded (licence not cleared for commercial use)")
            continue
        if m.tier == "cloud" and not cloud_allowed:
            reasons.append(f"{m.id}: excluded (cloud processing not permitted by you)")
            continue
        if not _available(m):
            reasons.append(f"{m.id}: excluded (provider not configured)")
            continue
        cands.append((score(m), m))
    if not cands:
        return {"skill": None, "reasons": reasons or ["No skill available for this refinement."]}
    cands.sort(key=lambda x: -x[0])
    device = [c for c in cands if c[1].tier == "device"]
    cloud = [c for c in cands if c[1].tier == "cloud"]
    chosen = cands[0]
    if device and cloud:
        gain = cloud[0][1].quality - device[0][1].quality
        if gain < s.router_cloud_gain_threshold:
            chosen = device[0]
            reasons.append(f"Prefer on-device: cloud gain {gain:.2f} below threshold")
        else:
            chosen = cloud[0]
            reasons.append(f"Cloud escalation justified: +{gain:.2f} quality with your consent")
    m = chosen[1]
    reasons.append(f"Selected {m.id} (score {chosen[0]}) q={m.quality} id={m.identity} {m.latency_ms}ms {m.tier}")
    fallbacks = [f for f in m.fallbacks if f in load_skills()] + [c[1].id for c in cands if c[1].id != m.id and c[1].id not in m.fallbacks]
    decision = {"skill": m.id, "skill_name": m.name, "tier": m.tier, "model": m.model, "score": chosen[0],
                "est_latency_ms": m.latency_ms, "fallbacks": fallbacks, "reasons": reasons}
    log.info("route task=%s -> %s reasons=%s", task, m.id, reasons)
    return decision


_RANK = {"subtle": 0, "balanced": 1, "bold": 2}
# Tasks that switch a skill into a distinct style (see classical.vibrance); these get their own pass.
_STYLE_TASKS = {"color-vibrance-grade": {"warmth", "cinematic_grade"}}


def _merge_key(skill: str, task: str) -> str:
    return f"{skill}:{task}" if task in _STYLE_TASKS.get(skill, ()) else skill
# Portrait touch-ups gentle enough for one-tap auto-correct; pose/expression edits stay opt-in.
_AUTO_IDENTITY_OK = {"blemishes", "uneven_skin", "under_eye", "beauty_retouch"}
# Recomposing (cropping) changes what the photo shows: offered, never done automatically.
_AUTO_NEVER = {"poor_framing", "off_center", "empty_space", "cut_limbs", "outpaint"}
AUTO_MAX_FIXES = 6


def _intensity_for(severity: float) -> str:
    # Auto-correct aims for natural: "bold" stacks into harsh, over-processed faces, so it stays a manual choice.
    return "balanced" if severity >= 55 else "subtle"


def auto_selections(report: dict, cloud_allowed: bool, allow_identity: bool) -> list[dict]:
    """Auto-correct: pick the fixes worth making, scaled to how bad each problem is."""
    picks: list[dict] = []
    for d in report.get("deficiencies", []):          # already sorted by severity
        task, sev = d["id"], float(d.get("severity", 0))
        if not d.get("available") or sev < 25 or task in _AUTO_NEVER:
            continue
        if task in IDENTITY_SENSITIVE and (not allow_identity or task not in _AUTO_IDENTITY_OK):
            continue
        if not route(task, cloud_allowed, allow_identity)["skill"]:   # skip what can't run right now
            continue
        intensity = _intensity_for(sev)
        if task in _AUTO_IDENTITY_OK:
            intensity = "subtle"
        picks.append({"id": task, "intensity": intensity})
        if len(picks) >= AUTO_MAX_FIXES:
            break
    # Portrait finish: a gentle, texture-keeping beauty retouch on single-person photos
    # (it also softens any skin texture other fixes bring out).
    if allow_identity and report.get("people_count") == 1 and not any(p["id"] in _AUTO_IDENTITY_OK for p in picks):
        picks.append({"id": "beauty_retouch", "intensity": "balanced"})
    # Any photo of people: a light soft-glow finish (a lens-style filter, fine for groups too).
    if (report.get("people_count") or 0) >= 1:
        picks.append({"id": "beauty_glow", "intensity": "subtle"})
    return picks


def expand_looks(looks: list[str]) -> list[dict]:
    return [{"id": t, "intensity": i} for key in looks if key in LOOKS for t, i in LOOKS[key]["tasks"].items()]


def merge_selections(*groups: list[dict]) -> list[dict]:
    """Later groups override earlier ones per task; within a group the strongest intensity wins."""
    out: dict[str, dict] = {}
    for group in groups:
        mine: dict[str, dict] = {}
        for sel in group:
            prev = mine.get(sel["id"])
            if prev is None or _RANK.get(sel.get("intensity", "balanced"), 1) > _RANK.get(prev.get("intensity", "balanced"), 1):
                mine[sel["id"]] = sel
        out.update(mine)
    return list(out.values())


def build_plan(selections: list[dict], cloud_allowed: bool, allow_identity: bool, protected: list[str], params: dict | None = None) -> dict:
    steps, skipped = [], []
    seen: set[str] = set()
    merged_steps: dict[str, dict] = {}
    for sel in sorted(selections, key=lambda s: stage_of(s["id"])):
        task = sel["id"]
        if task in seen:
            continue
        seen.add(task)
        decision = route(task, cloud_allowed, allow_identity)
        info = describe(task)
        if not decision["skill"]:
            skipped.append({"task": task, "label": info["label"], "reasons": decision["reasons"]})
            continue
        strength = INTENSITY.get(sel.get("intensity", "balanced"), 0.65)
        # Run each skill once: it already covers every task it serves, and repeating it
        # (another Gemini generation, another blur pass) compounds artefacts and cost.
        key = _merge_key(decision["skill"], task)
        if key in merged_steps:
            prev = merged_steps[key]
            prev["strength"] = max(prev["strength"], strength)
            prev["label"] = f"{prev['label']} + {info['label']}"
            prev["reasons"] = [*prev["reasons"], f"Also covers {info['label']} (merged into one {decision['skill']} pass)"]
            continue
        steps.append({
            "task": task,
            "label": info["label"],
            "intensity": sel.get("intensity", "balanced"),
            "strength": strength,
            "params": {"task": task, **(params or {}).get(task, {}), **sel.get("params", {})},
            "protected": protected,
            **decision,
        })
        merged_steps[key] = steps[-1]
    total =sum(s["est_latency_ms"] for s in steps)
    return {"steps": steps, "skipped": skipped, "est_total_ms": total,
            "uses_cloud": any(s["tier"] == "cloud" for s in steps)}
