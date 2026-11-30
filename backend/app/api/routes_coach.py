"""Transformation Coach + Marketplace API. Stateless: plans live in the user's on-device vault."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.agents import coach
from app.core.consent import cloud_scope

router = APIRouter(prefix="/coach", tags=["coach"])
PRODUCTS = json.loads((Path(__file__).resolve().parents[1] / "data" / "products.json").read_text())
BANNED_CATEGORIES = {"supplement_banned", "prescription", "weight_loss_pill", "steroid"}


@router.get("/screening")
def screening_questions():
    return {"questions": coach.PARQ, "disclaimer": "Wellness guidance only — not medical advice."}


class PlanBody(BaseModel):
    profile: dict                     # age, sex, height_cm, weight_kg, waist_cm?, activity
    answers: dict[str, bool] = Field(default_factory=dict)
    gap_report: dict = Field(default_factory=dict)
    equipment: str = "home"
    diet: str = "veg"
    days_per_week: int = 4
    allow_ai_narrative: bool = False  # per-action consent to send the (minimised) gap summary to Claude


@router.post("/plan")
def plan(body: PlanBody):
    sc = coach.screen(body.answers, body.profile.get("age"))
    if not sc["allowed"]:
        raise HTTPException(403, sc["message"])
    p = coach.build_plan(body.profile, sc, body.gap_report, body.equipment, body.diet, body.days_per_week)
    with cloud_scope(body.allow_ai_narrative):
        p["narrative"] = coach.narrative(p, body.gap_report)
    return p


class ProgressBody(BaseModel):
    plan: dict
    checkins: list[dict]
    gap_report: dict = Field(default_factory=dict)


@router.post("/progress")
def progress(body: ProgressBody):
    return coach.progress_report(body.plan, body.checkins, body.gap_report)


@router.post("/ics")
def ics(body: dict):
    return Response(coach.to_ics(body["plan"], int(body.get("hour", 7))), media_type="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="lumina-plan.ics"'})


class ProductQuery(BaseModel):
    features: list[str] = Field(default_factory=list)
    equipment: str = "home"
    diet: str = "veg"
    budget_inr: int = 5000


@router.post("/products")
def products(q: ProductQuery):
    want = set(q.features) | {q.equipment, q.diet}
    ranked = []
    for p in PRODUCTS:
        if p["category"] in BANNED_CATEGORIES:
            continue  # never promote pills, steroids or unverified supplements
        if p["category"] in {"protein_food"} and not p.get("fssai"):
            continue
        if p["price_inr"] > q.budget_inr:
            continue
        relevance = len(want & set(p["tags"]))
        if relevance:
            ranked.append({**p, "relevance": relevance})
    ranked.sort(key=lambda p: (-p["relevance"], p["price_inr"]))  # plan relevance first, never commission
    return {"products": ranked[:8],
            "disclosure": "Labels show Sponsored / Affiliate / Own brand. Ranking is by plan relevance, then price. "
                          "No personal or body data is shared with sellers unless you consent per order."}
