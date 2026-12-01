"""Fine-tuning: re-render a round's result with the user's own adjustments.

After a round renders, the user can switch individual steps off, change each step's
strength and move skill-specific controls (skin smoothing, dark circles, background
blur, ...) and see the result before committing. Device steps are simply re-run.
Cloud steps are never re-called while adjusting: the round cached each cloud step's
input and output, and its strength slider blends that change in or out.

Quick previews render at screen size; the final render runs at full resolution and is
checked by the same Critic as any candidate (identity and quality) before it can be kept.
"""
from __future__ import annotations

import cv2
import numpy as np

from app.agents.executor import critique, run_step, what_changed
from app.core.store import get_store
from app.skills import classical
from app.skills.registry import CONTROLS
from app.skills.vision import quality_score

PREVIEW_MAX = 1600


def _fit(img: np.ndarray, limit: int | None) -> np.ndarray:
    if not limit or max(img.shape[:2]) <= limit:
        return img
    k = limit / max(img.shape[:2])
    return cv2.resize(img, (round(img.shape[1] * k), round(img.shape[0] * k)), interpolation=cv2.INTER_AREA)


def _match(img: np.ndarray, like: np.ndarray) -> np.ndarray:
    if img.shape == like.shape:
        return img
    return cv2.resize(img, (like.shape[1], like.shape[0]), interpolation=cv2.INTER_AREA)


def _controls(skill: str, raw: dict | None) -> dict:
    known = {c["id"] for c in CONTROLS.get(skill, [])}
    out = {}
    for k, v in (raw or {}).items():
        if k in known:
            try:
                out[k] = float(np.clip(float(v), 0.0, 2.0))
            except (TypeError, ValueError):
                continue
    return out


def render(session_id: str, state: dict, candidate: int, adjustments: list[dict], final: bool) -> dict:
    store = get_store()
    plan, cands = state["plan"], state["candidates"]
    cand = cands[max(0, min(int(candidate), len(cands) - 1))]
    scale = float(cand.get("scale", 1.0))
    limit = None if final else PREVIEW_MAX
    base = _fit(store.get_np(session_id, state["current_id"]), limit)
    orig = _fit(store.get_np(session_id, state["original_id"]), limit)
    by_index = {int(a.get("index", -1)): a for a in adjustments}

    out, steps, notes = base, [], []
    for i, step in enumerate(plan["steps"]):
        adj = by_index.get(i, {})
        if adj.get("enabled", True) is False:
            continue
        default = float(np.clip(step["strength"] * scale, 0.1, 1.0))
        strength = float(np.clip(float(adj.get("strength", default)), 0.05, 1.0))
        if step["tier"] == "cloud":
            info = cand["steps"][i] if i < len(cand["steps"]) else {}
            cache = info.get("cache")
            if not cache:
                notes.append(f"{step['label']}: not available to adjust (it didn't run this round).")
                continue
            cin = _match(store.get_np(session_id, cache[0]), out)
            cout = _match(store.get_np(session_id, cache[1]), out)
            ratio = float(np.clip(strength / max(default, 1e-3), 0.0, 1.5))
            prev = out
            out = np.clip(out.astype(np.float32) + ratio * (cout.astype(np.float32) - cin.astype(np.float32)), 0, 255).astype(np.uint8)
            out = classical.guard_skin(prev, out)
            steps.append({"task": step["task"], "label": step["label"], "skill": step["skill"]})
            continue
        st = {**step, "strength": strength,
              "params": {**step.get("params", {}), "controls": _controls(step["skill"], adj.get("controls"))}}
        out, info = run_step(out, st)
        steps.append(info)

    skin = classical.skin_mask(base)
    verdict = critique(orig, out, quality_score(base), base, skin if skin.max() > 0 else None)
    summary = "Fine-tuned. " + what_changed(steps, verdict)
    return {"image": out, "critic": verdict, "steps": [{k: s.get(k) for k in ("task", "label", "skill")} for s in steps],
            "summary": summary, "notes": notes}
