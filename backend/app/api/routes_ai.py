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

from app.agents import safety
from app.config import get_settings
from app.core.provenance import build_manifest, label_image
from app.core.store import get_store, load_upload, to_bytes
from app.graph.ai_mode import get_graph
from app.skills import classical
from app.skills.classical import SCENES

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
async def create_session(file: UploadFile = File(...), keep_exif: bool = Form(False), cloud_allowed: bool = Form(False)):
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
        "versions": [{"id": orig.id, "parent": None, "label": "Original", "summary": "Imported photo (metadata stripped)" if not keep_exif else "Imported photo", "t": time.time()}],
        "protected": [], "params": {}, "iteration": 0,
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
        params["dream_scene"] = {"scene_prompt": safety.sanitize_user_text(body.scene_prompt or SCENE_PROMPTS.get(body.scene_key or "", "golden-hour beach"), 200),
                                 "scene_key": body.scene_key or "golden_hour_beach"}
    payload = {"selections": [s.model_dump() for s in body.selections], "protected": body.protected,
               "cloud_allowed": body.cloud_allowed, "end_session": body.end_session, "params": params}
    get_graph().invoke(Command(resume=payload), _cfg(sid))
    return _view(sid)


class FeedbackBody(BaseModel):
    choose_candidate: int | None = None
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


SCENE_PROMPTS = {
    "golden_hour_beach": "a serene tropical beach at golden hour, warm low sun behind the camera",
    "santorini": "white-washed Santorini terrace with blue domes over the Aegean sea, bright afternoon",
    "swiss_alps": "snowy Swiss Alps viewpoint, crisp clear morning light",
    "tokyo_night": "neon-lit Tokyo street at night after rain, reflections on the ground",
    "studio_grey": "professional photo studio with seamless grey backdrop and soft key light",
    "taj_mahal_dawn": "gardens in front of a grand Mughal-style marble monument at dawn, soft pink light",
    "diwali_festival": "festive courtyard lit with diyas and fairy lights during Diwali night",
}


@router.get("/meta/scenes", tags=["dream-scene"])
def scenes():
    return [{"key": k, "prompt": v, "palette": SCENES.get(k)} for k, v in SCENE_PROMPTS.items()]
