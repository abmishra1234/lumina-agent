"""Executor + Critic agents (RFP 7.2 step 4, FR-AIM-05/06).

Executor renders 1–3 candidates by running the plan through bound skills with
fallback chains; Critic scores quality gain, identity similarity and realism
and auto-retries weak outputs (max `critic_max_retries`).
"""
from __future__ import annotations

import logging
import time

import cv2  # noqa: E402
import numpy as np
from PIL import Image

from app.config import get_settings
from app.skills import classical, generative
from app.skills.classical import apply_protection
from app.skills.vision import identity_similarity, quality_score

# Candidates render in parallel threads; one OpenCV thread each avoids oversubscription.
cv2.setNumThreads(1)
log = logging.getLogger("lumina.executor")
HANDLERS = {**classical.HANDLERS, **generative.HANDLERS}


def run_step(rgb: np.ndarray, step: dict) -> tuple[np.ndarray, dict]:
    chain = [step["skill"], *step.get("fallbacks", [])]
    for skill_id in chain:
        fn = HANDLERS.get(skill_id)
        if fn is None:
            continue
        t0 = time.perf_counter()
        try:
            out = fn(rgb, step["strength"], step.get("params", {}))
        except Exception as exc:  # a skill must never take the session down
            log.warning("skill %s failed: %s", skill_id, exc)
            out = None
        if out is not None:
            out = apply_protection(rgb, out, step.get("protected", [])) if out.shape == rgb.shape else out
            out = classical.guard_skin(rgb, out)   # no step may make skin texture harsher
            return out, {"task": step["task"], "label": step["label"], "skill": skill_id,
                         "fallback_used": skill_id != step["skill"], "ms": int((time.perf_counter() - t0) * 1000)}
    return rgb, {"task": step["task"], "label": step["label"], "skill": None, "fallback_used": True, "ms": 0,
                 "note": "All skills in the chain were unavailable; step skipped."}


def run_plan(rgb: np.ndarray, plan: dict, strength_scale: float = 1.0) -> tuple[np.ndarray, list[dict]]:
    log_steps = []
    cur = rgb
    for step in plan["steps"]:
        st = {**step, "strength": float(np.clip(step["strength"] * strength_scale, 0.1, 1.0))}
        before = cur
        cur, info = run_step(cur, st)
        if st["tier"] == "cloud" and info.get("skill"):
            info["_io"] = (before, cur)       # cached so fine-tuning can re-blend it without another cloud call
        log_steps.append(info)
    return cur, log_steps


def _skin_detail(rgb: np.ndarray, mask: np.ndarray) -> float:
    """Mean high-frequency energy on skin: what the eye reads as pores, lines and wrinkles."""
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    return float((np.abs(g - cv2.GaussianBlur(g, (0, 0), 2)) * mask).sum() / (mask.sum() + 1e-6))


def critique(original: np.ndarray, cand: np.ndarray, base_quality: float,
             base: np.ndarray | None = None, skin: np.ndarray | None = None) -> dict:
    s = get_settings()
    q = quality_score(cand)
    ident = identity_similarity(original, cand)
    passes_identity = ident is None or ident >= s.identity_threshold
    gain = round(q - base_quality, 1)
    reasons = []
    if not passes_identity:
        reasons.append(f"Identity similarity {ident:.2f} below {s.identity_threshold} — rejected (FR-AIM-06).")
    if gain < -2:
        reasons.append(f"Quality regressed by {abs(gain)} points.")
    ok = passes_identity and gain >= -2
    rank = gain + (0 if ident is None else 20 * (ident - s.identity_threshold))
    # The global score rewards sharpness and contrast, which on a face means harsher skin.
    # Rank candidates down when skin texture grows, so the most flattering version wins.
    texture = None
    if base is not None and skin is not None and skin.sum() > 500:
        c = cand if cand.shape == base.shape else cv2.resize(cand, (base.shape[1], base.shape[0]), interpolation=cv2.INTER_AREA)
        texture = round(_skin_detail(c, skin) / max(_skin_detail(base, skin), 1e-3), 2)
        rank -= max(0.0, texture - 1.1) * 30
        if texture > 1.25:
            reasons.append(f"Skin texture looks {int((texture - 1) * 100)}% harsher than before.")
    return {"quality": q, "quality_gain": gain, "identity": ident, "passes": ok, "rank": round(rank, 2),
            "skin_texture": texture, "reasons": reasons}


def execute_and_critique(original: Image.Image, current: Image.Image, plan: dict) -> dict:
    s = get_settings()
    orig_np, cur_np = np.asarray(original), np.asarray(current)
    base_q = quality_score(cur_np)
    skin = classical.skin_mask(cur_np)
    skin = skin if skin.max() > 0 else None
    all_device = all(st["tier"] == "device" for st in plan["steps"])
    scales = [1.0, 0.7, 1.25] if all_device else [1.0]
    labels = {1.0: "Your choice", 0.7: "Softer", 1.25: "Stronger"}
    from concurrent.futures import ThreadPoolExecutor

    def render(sc: float) -> dict:
        """Render one candidate; auto-retry weaker if the Critic rejects it (max N retries)."""
        img, steps = run_plan(cur_np, plan, sc)
        verdict = critique(orig_np, img, base_q, cur_np, skin)
        scale, tries = sc, 0
        while not verdict["passes"] and tries < s.critic_max_retries:
            tries += 1
            scale *= 0.6
            img, steps = run_plan(cur_np, plan, scale)
            verdict = critique(orig_np, img, base_q, cur_np, skin)
            verdict["reasons"].append(f"Auto-retried at {int(scale * 100)}% strength.")
        return {"label": labels.get(sc, "Variant"), "scale": scale, "image": img, "steps": steps, "critic": verdict, "tries": tries}

    # Candidates render in parallel (OpenCV releases the GIL; cloud calls are I/O bound)
    with ThreadPoolExecutor(max_workers=len(scales)) as pool:
        candidates = list(pool.map(render, scales))
    attempts = sum(c.pop("tries") for c in candidates)
    passing = [c for c in candidates if c["critic"]["passes"]]
    ranked = sorted(passing or candidates, key=lambda c: -c["critic"]["rank"])
    best = ranked[0]
    return {"candidates": candidates, "best_index": candidates.index(best), "base_quality": base_q,
            "retries": attempts, "all_rejected": not passing}


def what_changed(steps: list[dict], critic: dict) -> str:
    done = [st["label"] for st in steps if st.get("skill")]
    skipped = [st["label"] for st in steps if not st.get("skill")]
    parts = []
    if done:
        parts.append("Applied: " + ", ".join(done) + ".")
    if any(st.get("fallback_used") and st.get("skill") for st in steps):
        parts.append("Some steps used an on-device fallback skill.")
    if skipped:
        parts.append("Skipped (unavailable): " + ", ".join(skipped) + ".")
    g = critic["quality_gain"]
    parts.append(f"Quality score {'+' if g >= 0 else ''}{g} points" + (f", identity {critic['identity']:.2f}." if critic["identity"] is not None else "."))
    return " ".join(parts)
