"""Health, capabilities, skill catalogue (MBOM view)."""
from __future__ import annotations

from fastapi import APIRouter

from app.agents.planner import score
from app.config import get_settings
from app.skills.registry import CONTROLS, CREATIVE, TAXONOMY, load_skills, looks_catalogue

router = APIRouter(tags=["meta"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/capabilities")
def capabilities():
    s = get_settings()
    return {
        "claude": s.has_claude, "gemini": s.has_gemini, "agent_sdk": s.has_claude and s.use_agent_sdk,
        "publish_dry_run": s.publish_dry_run,
        "meta_oauth": bool(s.meta_app_id), "linkedin_oauth": bool(s.linkedin_client_id),
        "identity_threshold": s.identity_threshold, "ephemeral_ttl_minutes": s.ephemeral_ttl_minutes,
        "taxonomy": TAXONOMY, "creative": CREATIVE, "looks": looks_catalogue(), "controls": CONTROLS,
    }


@router.get("/skills")
def skills():
    """Model/skill bill of materials with routing scores."""
    return [{**m.model_dump(), "route_score": score(m)} for m in load_skills().values()]
