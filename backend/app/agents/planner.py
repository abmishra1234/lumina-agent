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
from app.skills.registry import IDENTITY_SENSITIVE, SkillManifest, describe, load_skills, skills_for_task, stage_of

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


def build_plan(selections: list[dict], cloud_allowed: bool, allow_identity: bool, protected: list[str], params: dict | None = None) -> dict:
    steps, skipped = [], []
    seen: set[str] = set()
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
        steps.append({
            "task": task,
            "label": info["label"],
            "intensity": sel.get("intensity", "balanced"),
            "strength": INTENSITY.get(sel.get("intensity", "balanced"), 0.65),
            "params": {"task": task, **(params or {}).get(task, {}), **sel.get("params", {})},
            "protected": protected,
            **decision,
        })
    total = sum(s["est_latency_ms"] for s in steps)
    return {"steps": steps, "skipped": skipped, "est_total_ms": total,
            "uses_cloud": any(s["tier"] == "cloud" for s in steps)}
