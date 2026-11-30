"""One-confirmation publishing (FR-PUB-01..04) + official OAuth connect flows (FR-PUB-02)."""
from __future__ import annotations

import hashlib
import json
import urllib.parse

import httpx
import numpy as np
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from PIL import Image
from pydantic import BaseModel, Field

from app.config import get_settings
from app.core.provenance import build_manifest, label_image
from app.core.security import sign, verify
from app.core.store import get_store, to_bytes
from app.publishers import adapters
from app.skills.classical import smart_crop

router = APIRouter(tags=["publish"])
ASPECT = {"1:1": 1.0, "4:5": 0.8, "9:16": 9 / 16, "1.91:1": 1.91}
DEFAULT_ASPECT = {"instagram": "4:5", "facebook": "1:1", "whatsapp": "9:16", "linkedin": "1:1"}


class PrepareBody(BaseModel):
    session_id: str
    image_id: str
    platforms: list[str] = Field(..., min_length=1)
    captions: dict[str, str]
    aspects: dict[str, str] = Field(default_factory=dict)
    alt_text: str = ""
    label: str = "ai_edited"   # ai_edited | dream_scene | ai_goal
    visible_badge: bool = True


@router.post("/publish/prepare")
def prepare(body: PrepareBody):
    store = get_store()
    if not store.session_exists(body.session_id):
        raise HTTPException(410, "Session expired")
    if body.label == "ai_goal" and not body.visible_badge:
        raise HTTPException(422, "Goal images must keep the visible 'AI-transformed goal image' label when posted (FR-ADV-06).")
    img = store.get(body.session_id, body.image_id)
    variants = {}
    for p in body.platforms:
        if p not in DEFAULT_ASPECT:
            raise HTTPException(422, f"Unsupported platform {p}")
        a = body.aspects.get(p, DEFAULT_ASPECT[p])
        crop = Image.fromarray(smart_crop(np.asarray(img), 0, {"aspect": ASPECT[a]}))
        if body.visible_badge and body.label != "ai_goal":
            crop = label_image(crop, "AI-edited")
        v = store.put(body.session_id, crop, {"kind": f"publish-{p}"})
        variants[p] = {"image_id": v.id, "aspect": a, "caption": body.captions.get(p, "")[:2200]}
    digest = hashlib.sha256(json.dumps(variants, sort_keys=True).encode()).hexdigest()
    token = sign({"sid": body.session_id, "d": digest, "label": body.label}, ttl_s=900)
    return {"variants": variants, "confirmation_token": token, "alt_text": body.alt_text,
            "requires_confirmation": True,
            "notice": "Nothing is posted until you confirm. Each network shows an AI-content label where supported."}


class ConfirmBody(BaseModel):
    confirmation_token: str
    confirmed: bool
    session_id: str
    variants: dict
    alt_text: str = ""
    credentials: dict[str, dict] = Field(default_factory=dict)  # from on-device vault, never stored


@router.post("/publish/confirm")
def confirm(body: ConfirmBody):
    if not body.confirmed:
        raise HTTPException(400, "Explicit confirmation required — Lumina never posts silently.")
    claim = verify(body.confirmation_token)
    digest = hashlib.sha256(json.dumps(body.variants, sort_keys=True).encode()).hexdigest()
    if not claim or claim["sid"] != body.session_id or claim["d"] != digest:
        raise HTTPException(403, "Confirmation expired or content changed after preview. Please review again.")
    s, store = get_settings(), get_store()
    results = {}
    for platform, v in body.variants.items():
        img = store.get(body.session_id, v["image_id"])
        manifest = build_manifest(claim["label"], [f"published to {platform}"])
        data = to_bytes(img, "JPEG", 92, meta_text={"lumina:provenance": json.dumps(manifest)})
        media_tok = sign({"sid": body.session_id, "iid": v["image_id"]}, ttl_s=900)
        url = f"{s.public_base_url}{s.api_prefix}/public-media/{media_tok}.jpg"
        results[platform] = adapters.dispatch(platform, image=data, image_url=url, caption=v["caption"], alt=body.alt_text,
                                              creds=body.credentials.get(platform, {}))
    return {"results": results, "dry_run": s.publish_dry_run}


@router.get("/public-media/{token}.jpg")
def public_media(token: str):
    claim = verify(token)
    if not claim:
        raise HTTPException(404)
    img = get_store().get(claim["sid"], claim["iid"])
    return Response(to_bytes(img, "JPEG", 92), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- OAuth ----
@router.get("/oauth/{platform}/start")
def oauth_start(platform: str):
    s = get_settings()
    state = sign({"p": platform}, ttl_s=600)
    redirect = f"{s.public_base_url}{s.api_prefix}/oauth/{platform}/callback"
    if platform in {"instagram", "facebook"}:
        if not s.meta_app_id:
            raise HTTPException(501, "Meta app not configured (META_APP_ID).")
        scopes = "pages_show_list,pages_manage_posts,pages_read_engagement,instagram_basic,instagram_content_publish,business_management"
        url = f"https://www.facebook.com/{s.meta_graph_version}/dialog/oauth?" + urllib.parse.urlencode(
            {"client_id": s.meta_app_id, "redirect_uri": redirect, "state": state, "scope": scopes})
    elif platform == "linkedin":
        if not s.linkedin_client_id:
            raise HTTPException(501, "LinkedIn app not configured (LINKEDIN_CLIENT_ID).")
        url = "https://www.linkedin.com/oauth/v2/authorization?" + urllib.parse.urlencode(
            {"response_type": "code", "client_id": s.linkedin_client_id, "redirect_uri": redirect, "state": state,
             "scope": "openid profile w_member_social"})
    else:
        raise HTTPException(404, "WhatsApp uses the share sheet — no account connection needed.")
    return {"url": url}


@router.get("/oauth/{platform}/callback", response_class=HTMLResponse)
def oauth_callback(platform: str, code: str = Query(...), state: str = Query(...)):
    s = get_settings()
    if not verify(state):
        raise HTTPException(400, "Invalid OAuth state")
    redirect = f"{s.public_base_url}{s.api_prefix}/oauth/{platform}/callback"
    creds: dict = {}
    with httpx.Client(timeout=30) as c:
        if platform in {"instagram", "facebook"}:
            tok = c.get(adapters._graph("oauth/access_token"), params={"client_id": s.meta_app_id, "client_secret": s.meta_app_secret,
                                                                        "redirect_uri": redirect, "code": code}).json()
            user_token = tok.get("access_token")
            pages = c.get(adapters._graph("me/accounts"), params={"access_token": user_token,
                                                                 "fields": "id,name,access_token,instagram_business_account"}).json().get("data", [])
            if pages:
                pg = pages[0]
                creds = {"facebook": {"page_id": pg["id"], "page_name": pg.get("name"), "page_access_token": pg["access_token"]},
                         "instagram": {"ig_user_id": (pg.get("instagram_business_account") or {}).get("id"), "access_token": pg["access_token"]}}
        elif platform == "linkedin":
            tok = c.post("https://www.linkedin.com/oauth/v2/accessToken", data={
                "grant_type": "authorization_code", "code": code, "redirect_uri": redirect,
                "client_id": s.linkedin_client_id, "client_secret": s.linkedin_client_secret}).json()
            at = tok.get("access_token")
            me = c.get("https://api.linkedin.com/v2/userinfo", headers={"Authorization": f"Bearer {at}"}).json()
            creds = {"linkedin": {"access_token": at, "person_urn": f"urn:li:person:{me.get('sub')}", "name": me.get("name")}}
    origin = s.frontend_base_url
    # Hand tokens straight to the opener window → stored in the encrypted on-device vault. Not persisted here.
    return f"""<!doctype html><meta charset=utf-8><body style="font-family:system-ui;background:#0b0b12;color:#fff">
<p>Connected. You can close this window.</p><script>
window.opener && window.opener.postMessage({{type:'lumina-oauth', creds:{json.dumps(creds)}}}, {json.dumps(origin)});
setTimeout(()=>window.close(), 600);</script>"""
