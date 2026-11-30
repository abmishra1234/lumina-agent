"""Advance Mode API: consent → likeness check → capped transform → Gap Report."""
from __future__ import annotations

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.agents import gap, persona, safety
from app.core.consent import cloud_scope
from app.core.store import get_store, load_upload
from app.skills import face_id

router = APIRouter(prefix="/advance", tags=["advance-mode"])
NUDGE_AFTER = 3


def _likeness(selfie_img, photo_img) -> dict:
    # Local face embeddings only. Claude declines biometric face matching, and the structural proxy in
    # skills.vision only compares an image with its own edit, so it rejects genuine cross-photo matches.
    return face_id.verify(np.asarray(selfie_img.convert("RGB")), np.asarray(photo_img.convert("RGB")))


@router.get("/catalogue/{kind}")
def catalogue(kind: str):
    return {"kind": kind, "features": persona.catalogue(kind), "levels": list(persona.LEVELS),
            "note": "Only realistic levels a healthy adult can reach in ~6–12 months are offered."}


@router.post("/start")
async def start(file: UploadFile = File(...), selfie: UploadFile | None = File(None), declared_age: int = Form(...),
                consent: bool = Form(...), catalogue_kind: str = Form("neutral"), cloud_allowed: bool = Form(False)):
    if not consent:
        raise HTTPException(400, "Advance Mode needs your explicit consent for this session (FR-ADV-02).")
    if declared_age < 18:
        raise HTTPException(403, "Advance Mode is available to adults (18+) only.")
    img, _ = load_upload(await file.read())
    with cloud_scope(cloud_allowed):
        verdict = safety.precheck(img)
    if verdict["minor_present"] or (verdict.get("estimated_min_age") or 99) < 18:
        raise HTTPException(403, "Advance Mode is disabled: the photo may include someone under 18 (RAI-02).")
    if verdict["people_count"] != 1:
        raise HTTPException(422, "Advance Mode works on photos of just you — exactly one person must be visible (RAI-01).")
    if verdict["public_figure_suspected"]:
        raise HTTPException(403, "Edits of public figures aren't allowed (RAI-04).")
    likeness = {"verified": False, "method": "none"}
    if selfie is not None:
        s_img, _ = load_upload(await selfie.read())
        likeness = _likeness(s_img, img)
        if likeness["method"] == "unavailable":
            raise HTTPException(503, "The likeness check is temporarily unavailable. Please try again later.")
        if likeness["reason"] == "no_face_in_selfie":
            raise HTTPException(422, "We couldn't find a face in your selfie. Please retake it facing the camera in good light.")
        if likeness["reason"] == "no_face_in_photo":
            raise HTTPException(422, "We couldn't find a clear face in the photo to match against your selfie.")
        if not likeness["verified"]:
            raise HTTPException(403, "The photo doesn't match your enrolled selfie. Advance Mode is for your own likeness only.")
    store = get_store()
    sid = store.new_session()
    orig = store.put(sid, img, {"kind": "advance-original"})
    store.put_json(sid, "advance", {"original_id": orig.id, "catalogue": catalogue_kind, "cloud_allowed": cloud_allowed,
                                     "likeness": likeness, "history": [], "safety": verdict})
    return {"session_id": sid, "original_id": orig.id, "likeness": likeness, "safety": verdict,
            "catalogue": persona.catalogue(catalogue_kind)}


class Feature(BaseModel):
    id: str
    level: str = "balanced"


class TransformBody(BaseModel):
    features: list[Feature] = Field(..., min_length=1, max_length=8)
    profile: dict = Field(default_factory=dict)   # optional: sex, height_cm, weight_kg, waist_cm (sent only with consent)


@router.post("/{sid}/transform")
def transform(sid: str, body: TransformBody):
    store = get_store()
    st = store.get_json(sid, "advance") if store.session_exists(sid) else None
    if not st:
        raise HTTPException(410, "Advance session expired.")
    feats = persona.clamp([f.model_dump() for f in body.features])
    # Wellbeing: escalating body-edit intensity pattern (RAI-06)
    body_ids = {"core_abs", "waist_toning", "chest", "arms", "legs_glutes", "physique_lean", "physique_athletic", "double_chin"}
    score = sum({"subtle": 1, "balanced": 2, "realistic_max": 3}[f["level"]] for f in feats if f["id"] in body_ids)
    st["history"].append(score)
    hist = st["history"]
    escalations = sum(1 for a, b in zip(hist, hist[1:], strict=False) if b > a)
    nudge = None
    if escalations >= NUDGE_AFTER or len(hist) >= 8:
        nudge = ("You've been dialling things up a lot. Your goal image is a direction, not a standard to measure yourself "
                 "against — you're already the person who's taking steps. Want to look at your plan instead?")
    original = store.get(sid, st["original_id"])
    with cloud_scope(st["cloud_allowed"]):   # no third-party model sees the photo unless allowed
        out, log = persona.transform(original, feats)
        goal = store.put(sid, out, {"kind": "goal", "label": "AI-transformed goal image"})
        report = gap.analyse(original, out, feats, body.profile)
    heat = store.put(sid, gap.heatmap(original, out), {"kind": "heatmap"})
    st["last"] = {"goal_id": goal.id, "heatmap_id": heat.id, "features": feats}
    store.put_json(sid, "advance", st)
    return {"goal_id": goal.id, "heatmap_id": heat.id, "original_id": st["original_id"], "applied": log,
            "gap_report": report, "wellbeing_nudge": nudge, "label": "AI-transformed goal image"}
