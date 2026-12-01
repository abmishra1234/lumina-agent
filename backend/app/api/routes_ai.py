"""AI Mode + Dream-Scene HTTP API (resumable HITL sessions)."""
from __future__ import annotations

import json
import time

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from langgraph.types import Command
from PIL import Image
from pydantic import BaseModel, Field

from app.agents import planner, safety
from app.config import get_settings
from app.core.provenance import build_manifest, label_image
from app.core.store import get_store, load_upload, to_bytes
from app.graph.ai_mode import get_graph
from app.skills import classical
from app.skills import scenes as scene_lib

router = APIRouter(prefix="/sessions", tags=["ai-mode"])


def _cfg(sid: str) -> dict:
    return {"configurable": {"thread_id": sid}}


def _view(sid: str) -> dict:
    g = get_graph()
    snap = g.get_state(_cfg(sid))
    if not snap or not snap.values:
        raise HTTPException(404, "Session not found")
    v = snap.values
    pending = [i.value for t in snap.tasks for i in (t.interrupts or [])]
    return {
        "session_id": sid,
        "stage": pending[0]["stage"] if pending else ("done" if not snap.next else "running"),
        "interrupt": pending[0] if pending else None,
        "original_id": v.get("original_id"),
        "current_id": v.get("current_id"),
        "versions": v.get("versions", []),
        "iteration": v.get("iteration", 0),
        "safety": v.get("safety"),
        "selections": v.get("selections", []),
        "protected": v.get("protected", []),
        "cloud_allowed": bool(v.get("cloud_allowed", False)),
        "feedback_summary": v.get("feedback_summary", ""),
        "suggest_finish": v.get("params", {}).get("_ui", {}).get("suggest_finish", False),
        "story": v.get("story"),
        "routing_log": v.get("routing_log", [])[-5:],
        "error": v.get("error"),
        "ttl_minutes": get_settings().ephemeral_ttl_minutes,
    }


def _ensure_alive(sid: str) -> None:
    if not get_store().session_exists(sid):
        raise HTTPException(410, "Session expired — images are deleted after inactivity for your privacy.")


@router.post("")
async def create_session(file: UploadFile = File(...), keep_exif: bool = Form(False), cloud_allowed: bool = Form(False),
                         dream_scene: bool = Form(False)):
    s = get_settings()
    data = await file.read()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Max upload is {s.max_upload_mb} MB")
    try:
        img, meta = load_upload(data, keep_exif)
    except Exception as exc:
        raise HTTPException(415, f"Unsupported image: {exc}") from exc
    store = get_store()
    sid = store.new_session()
    orig = store.put(sid, img, {"kind": "original", **meta})
    state = {
        "session_id": sid, "original_id": orig.id, "current_id": orig.id, "cloud_allowed": cloud_allowed,
        "versions": [{"id": orig.id, "parent": None, "label": "Original", "t": time.time(),
                      "summary": "Captured with a Dream Scene background (AI-edited)" if dream_scene
                      else "Imported photo (metadata stripped)" if not keep_exif else "Imported photo"}],
        "protected": [], "params": {}, "iteration": 0,
        # a background added at capture is still an AI edit: labels and honest captions apply
        "dream_applied": dream_scene,
    }
    from starlette.concurrency import run_in_threadpool

    await run_in_threadpool(get_graph().invoke, state, _cfg(sid))
    return _view(sid)


@router.get("/{sid}")
def get_session(sid: str):
    _ensure_alive(sid)
    return _view(sid)


class Selection(BaseModel):
    id: str
    intensity: str = "balanced"
    params: dict = Field(default_factory=dict)


class SelectBody(BaseModel):
    selections: list[Selection] = Field(default_factory=list)
    auto: bool = False                                      # one-tap AI auto-correct
    looks: list[str] = Field(default_factory=list)          # any number of LOOKS presets
    protected: list[str] = Field(default_factory=list)
    cloud_allowed: bool = False
    end_session: bool = False
    scene_prompt: str | None = None
    scene_key: str | None = None


@router.post("/{sid}/select")
def select(sid: str, body: SelectBody):
    _ensure_alive(sid)
    params: dict = {}
    if any(s.id == "dream_scene" for s in body.selections):
        ok, why = safety.check_scene_prompt(body.scene_prompt or "")
        if not ok:
            raise HTTPException(422, why)
        key = body.scene_key or ""
        template = scene_lib.entry(key) if key else None
        if key and template is None:
            raise HTTPException(422, "That background template doesn't exist (it may have been deleted).")
        if template and not template["ready"] and not body.cloud_allowed:
            raise HTTPException(422, f"Create the {template['name']} background first, or allow cloud models for this round.")
        prompt = body.scene_prompt or (template["prompt"] + (f", {template['place']}" if template["place"] else "") if template else "")
        params["dream_scene"] = {"scene_prompt": safety.sanitize_user_text(prompt or "a golden-hour beach", 200),
                                 "scene_key": key if template and template["ready"] else "studio_grey"}
    selections = [s.model_dump() for s in body.selections]
    if (body.auto or body.looks) and not body.end_session:
        snap = get_graph().get_state(_cfg(sid))
        report = next((i.value.get("report") for t in snap.tasks for i in (t.interrupts or []) if i.value.get("stage") == "select"), None)
        if report is None:
            raise HTTPException(409, "This photo isn't waiting for a selection right now.")
        allow_identity = bool((snap.values.get("safety") or {}).get("allow_identity_edits"))
        auto = planner.auto_selections(report, body.cloud_allowed, allow_identity) if body.auto else []
        # Auto-correct and looks combine at the stronger intensity; the user's own picks override both.
        selections = planner.merge_selections(auto + planner.expand_looks(body.looks), selections)
        if not selections:
            raise HTTPException(422, "Nothing to fix automatically on this photo. Pick a look or a fix instead.")
    payload = {"selections": selections, "protected": body.protected,
               "cloud_allowed": body.cloud_allowed, "end_session": body.end_session, "params": params}
    get_graph().invoke(Command(resume=payload), _cfg(sid))
    return _view(sid)


class FeedbackBody(BaseModel):
    choose_candidate: int | None = None
    use_preview: str | None = None          # keep a fine-tuned version (from /preview with final=true)
    rating: int | None = Field(None, ge=1, le=5)
    text: str = ""
    reject: bool = False
    checkout_version: str | None = None
    end_session: bool = False
    story_context: dict = Field(default_factory=dict)


@router.post("/{sid}/feedback")
def feedback(sid: str, body: FeedbackBody):
    _ensure_alive(sid)
    get_graph().invoke(Command(resume=body.model_dump()), _cfg(sid))
    return _view(sid)


class StepAdjustment(BaseModel):
    index: int
    enabled: bool = True
    strength: float | None = Field(None, ge=0.0, le=1.0)
    controls: dict[str, float] = Field(default_factory=dict)


class PreviewBody(BaseModel):
    candidate: int = 0
    steps: list[StepAdjustment] = Field(default_factory=list)
    final: bool = False                      # full resolution, ready to keep


@router.post("/{sid}/preview")
async def preview(sid: str, body: PreviewBody):
    """Re-render this round with the user's adjustments, without committing anything."""
    from starlette.concurrency import run_in_threadpool

    from app.agents import tuner

    _ensure_alive(sid)
    snap = get_graph().get_state(_cfg(sid))
    waiting = any(i.value.get("stage") == "feedback" for t in snap.tasks for i in (t.interrupts or []))
    if not waiting or not snap.values.get("candidates"):
        raise HTTPException(409, "There's no rendered round to adjust right now.")
    adjustments = [a.model_dump(exclude_none=True) for a in body.steps]
    res = await run_in_threadpool(tuner.render, sid, snap.values, body.candidate, adjustments, body.final)
    stored = get_store().put(sid, Image.fromarray(res["image"]), {
        "kind": "preview", "final": body.final, "base": snap.values["current_id"], "critic": res["critic"],
        "summary": res["summary"], "steps": res["steps"]})
    return {"image_id": stored.id, "critic": res["critic"], "what_changed": res["summary"], "notes": res["notes"], "final": body.final}


@router.get("/{sid}/images/{iid}")
def image(sid: str, iid: str, w: int | None = Query(None, ge=64, le=4096)):
    _ensure_alive(sid)
    try:
        img = get_store().get(sid, iid)
    except FileNotFoundError:
        raise HTTPException(404, "Image not found") from None
    if w and img.width > w:
        img.thumbnail((w, w * 4))
    return Response(to_bytes(img, "JPEG", 88), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=600"})


@router.get("/{sid}/export")
def export(sid: str, image_id: str | None = None, fmt: str = Query("JPEG", pattern="^(JPEG|PNG|WEBP)$"),
           upscale: int = Query(1, ge=1, le=4), badge: bool = False):
    _ensure_alive(sid)
    view = _view(sid)
    iid = image_id or view["current_id"]
    img = get_store().get(sid, iid)
    if upscale > 1:
        img = Image.fromarray(classical.superres(np.asarray(img), 0.5, {"factor": upscale, "export": True}))
    edits = [v["summary"] for v in view["versions"][1:]]
    manifest = build_manifest(kind="ai_edited", edits=edits, models=[s["skill"] for r in view["routing_log"] for s in r["steps"]])
    if badge:
        img = label_image(img, "AI-edited · Lumina")
    data = to_bytes(img, fmt, 94, meta_text={"lumina:provenance": json.dumps(manifest), "Description": "AI-edited with Lumina Agent"})
    return Response(data, media_type=f"image/{fmt.lower()}",
                    headers={"Content-Disposition": f'attachment; filename="lumina-{iid}.{fmt.lower().replace("jpeg","jpg")}"',
                             "X-Lumina-Provenance": json.dumps(manifest)[:900]})


@router.delete("/{sid}")
def delete(sid: str):
    get_store().delete_session(sid)
    return {"deleted": True}


@router.get("/meta/scenes", tags=["dream-scene"])
def scenes():
    """Kept for older clients; the full template library lives at /backgrounds."""
    return [{"key": e["key"], "prompt": e["prompt"], "palette": e["palette"]} for e in scene_lib.list_templates()]
