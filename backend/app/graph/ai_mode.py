"""AI Mode — stateful LangGraph HITL loop (RFP 7.2, 10.3, FR-AIM-01/02).

    precheck → detect → [HITL select] → plan → execute+critic → [HITL feedback] ─┐
                  ▲                    └─(Done)→ finalize(story) → END            │
                  └──────────────────────── repeat on latest version ─────────────┘

The agent never ends the loop on its own; only the user's "Done/Save/Publish"
does. Checkpoints (SQLite) make sessions resumable after restart/network loss
and contain image *ids* only — pixels live in the encrypted ephemeral store.
"""
from __future__ import annotations

import sqlite3
import time
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from PIL import Image

from app.agents import detector, executor, feedback, planner, safety, story
from app.config import get_settings
from app.core.consent import cloud_scope
from app.core.store import get_store


class AIState(TypedDict, total=False):
    session_id: str
    original_id: str
    current_id: str
    versions: list[dict]
    safety: dict
    report: dict
    selections: list[dict]
    suggested: list[dict]
    protected: list[str]
    params: dict
    cloud_allowed: bool
    plan: dict
    candidates: list[dict]
    best_index: int
    iteration: int
    ended: bool
    feedback_summary: str
    routing_log: list[dict]
    story: dict
    story_context: dict
    dream_applied: bool
    error: str


def _img(state: AIState, image_id: str) -> Image.Image:
    return get_store().get(state["session_id"], image_id)


# ------------------------------------------------------------------ nodes --
def precheck(state: AIState) -> dict:
    verdict = safety.precheck(_img(state, state["original_id"]))
    out: dict[str, Any] = {"safety": verdict}
    if verdict["blocked"]:
        out.update(ended=True, error="This image can't be processed under Lumina's safety policy (RAI-03).")
    return out


def detect(state: AIState) -> dict:
    report = detector.detect(_img(state, state["current_id"]))
    if not state["safety"].get("allow_identity_edits"):
        report["policy_note"] = ("Multiple people, a possible minor or a public figure detected: only technical fixes "
                                 "(light, colour, blur) are offered for this photo (RAI-01/02/04).")
    return {"report": report, "iteration": state.get("iteration", 0) + 1}


def select(state: AIState) -> dict:
    choice = interrupt({
        "stage": "select",
        "report": state["report"],
        "suggested": state.get("suggested") or [{"id": i, "intensity": "balanced"} for i in state["report"]["auto_best"]],
        "protected": state.get("protected", []),
        "iteration": state.get("iteration", 1),
    })
    if choice.get("end_session"):
        return {"ended": True}
    return {
        "selections": choice.get("selections", []),
        "protected": choice.get("protected", state.get("protected", [])),
        "params": {**state.get("params", {}), **choice.get("params", {})},
        "cloud_allowed": choice.get("cloud_allowed", state.get("cloud_allowed", False)),
        "ended": False,
    }


def plan(state: AIState) -> dict:
    params = dict(state.get("params", {}))
    hint = state.get("feedback_summary")
    for sel in state["selections"]:
        if hint:
            params.setdefault(sel["id"], {})["feedback_hint"] = safety.sanitize_user_text(hint, 200)
    p = planner.build_plan(state["selections"], state.get("cloud_allowed", False),
                           state["safety"].get("allow_identity_edits", False), state.get("protected", []), params)
    log = state.get("routing_log", []) + [{"iteration": state.get("iteration"), "t": time.time(),
                                           "steps": [{k: s[k] for k in ("task", "skill", "tier", "score", "reasons")} for s in p["steps"]],
                                           "skipped": p["skipped"]}]
    return {"plan": p, "routing_log": log[-50:]}


def execute(state: AIState) -> dict:
    store = get_store()
    res = executor.execute_and_critique(_img(state, state["original_id"]), _img(state, state["current_id"]), state["plan"])
    cands = []
    for c in res["candidates"]:
        for st in c["steps"]:
            io = st.pop("_io", None)
            if io is not None:
                st["cache"] = [store.put(state["session_id"], Image.fromarray(a), {"kind": "step-cache"}).id for a in io]
        stored = store.put(state["session_id"], Image.fromarray(c["image"]), {"kind": "candidate"})
        cands.append({"image_id": stored.id, "label": c["label"], "critic": c["critic"], "steps": c["steps"], "scale": c["scale"],
                      "what_changed": executor.what_changed(c["steps"], c["critic"])})
    return {"candidates": cands, "best_index": res["best_index"]}


def review(state: AIState) -> dict:
    fb = interrupt({
        "stage": "feedback",
        "candidates": state["candidates"],
        "best_index": state["best_index"],
        "plan": state["plan"],
        "versions": state.get("versions", []),
    })
    s = get_settings()
    versions = list(state.get("versions", []))
    current = state["current_id"]
    dream_applied = state.get("dream_applied", False)
    cand = None
    if fb.get("checkout_version"):                       # undo / branch from history
        if any(v["id"] == fb["checkout_version"] for v in versions):
            current = fb["checkout_version"]
    elif fb.get("use_preview"):                          # the user's fine-tuned version
        meta = get_store().meta(state["session_id"], str(fb["use_preview"]))
        if meta.get("kind") == "preview" and meta.get("final") and meta.get("base") == current:
            cand = {"image_id": fb["use_preview"], "critic": meta["critic"], "what_changed": meta.get("summary", "Fine-tuned"),
                    "steps": meta.get("steps", [])}
    elif not fb.get("reject"):
        idx = fb.get("choose_candidate")
        idx = state["best_index"] if idx is None else int(idx)
        cand = state["candidates"][max(0, min(idx, len(state["candidates"]) - 1))]
    if cand is not None and not cand["critic"]["passes"]:
        cand = None   # FR-AIM-06: the Critic's block is enforced server-side, not just in the UI
    if cand is not None:
        versions.append({"id": cand["image_id"], "parent": current, "label": f"v{len(versions)}",
                         "summary": cand["what_changed"], "quality": cand["critic"]["quality"], "t": time.time(),
                         "rating": fb.get("rating")})
        versions = versions[-s.max_versions:]
        current = cand["image_id"]
        if any(st.get("task") == "dream_scene" and st.get("skill") for st in cand["steps"]):
            dream_applied = True
    interp = feedback.interpret(fb.get("text", ""), fb.get("rating"), state.get("selections", []), state.get("protected", []))
    # Only an explicit user action ends the loop; "looks great" in text only triggers a finish *suggestion*.
    ended = bool(fb.get("end_session"))
    report_hint = {"suggest_finish": interp["end_session"]}
    return {"current_id": current, "versions": versions, "suggested": interp["selections"], "protected": interp["protected"],
            "params": {**state.get("params", {}), "_ui": report_hint},
            "feedback_summary": interp["summary"] if fb.get("text") else "", "ended": ended,
            "story_context": fb.get("story_context", state.get("story_context", {})), "dream_applied": dream_applied}


def finalize(state: AIState) -> dict:
    if state.get("error"):
        return {}
    ctx = state.get("story_context") or {}
    dream = state.get("dream_applied", False)
    st = story.generate(_img(state, state["current_id"]), ctx.get("context", ""), ctx.get("tone", "inspiring"),
                        ctx.get("language", "English"), dream=dream)
    return {"story": st}


# ------------------------------------------------------------------ graph --
def _consented(fn):
    """Run each node inside the user's cloud-consent scope (Privacy Guardian)."""
    def wrapper(state: AIState):
        with cloud_scope(state.get("cloud_allowed", False)):
            return fn(state)
    wrapper.__name__ = fn.__name__
    return wrapper


def _after_select(state: AIState) -> str:
    return "finalize" if state.get("ended") else "plan"


def _after_review(state: AIState) -> str:
    return "finalize" if state.get("ended") else "detect"


def _after_precheck(state: AIState) -> str:
    return "finalize" if state.get("ended") else "detect"


def build_graph(checkpointer=None):
    g = StateGraph(AIState)
    for name, fn in [("precheck", precheck), ("detect", detect), ("select", select), ("plan", plan),
                     ("execute", execute), ("review", review), ("finalize", finalize)]:
        g.add_node(name, _consented(fn))
    g.add_edge(START, "precheck")
    g.add_conditional_edges("precheck", _after_precheck, ["detect", "finalize"])
    g.add_edge("detect", "select")
    g.add_conditional_edges("select", _after_select, ["plan", "finalize"])
    g.add_edge("plan", "execute")
    g.add_edge("execute", "review")
    g.add_conditional_edges("review", _after_review, ["detect", "finalize"])
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer)


_graph = None


def get_graph():
    global _graph
    if _graph is None:
        db = get_settings().data_dir / "checkpoints.sqlite"
        conn = sqlite3.connect(db, check_same_thread=False)
        _graph = build_graph(SqliteSaver(conn))
    return _graph
