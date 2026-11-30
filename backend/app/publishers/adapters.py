"""Social Publisher adapters (RFP 7.8, 7.8.1) — official APIs only.

* Instagram: Graph API content publishing (Business/Creator account linked to a FB Page).
  Needs a publicly reachable image URL → we mint a short-lived signed media URL.
* Facebook: Pages API `/{page-id}/photos`. Personal timelines → share dialog fallback.
* LinkedIn: Posts API (images initializeUpload → PUT → /rest/posts), scope w_member_social.
* WhatsApp: no public API for personal Status/chats → OS share sheet / wa.me intent;
  the user completes the final tap inside WhatsApp.

Tokens are supplied per request from the user's on-device vault and never stored server-side.
`publish_dry_run=true` (default) simulates every call.
"""
from __future__ import annotations

import logging
import urllib.parse
import uuid

import httpx

from app.config import get_settings

log = logging.getLogger("lumina.publisher")


class PublishError(Exception):
    pass


def _graph(path: str) -> str:
    return f"https://graph.facebook.com/{get_settings().meta_graph_version}/{path.lstrip('/')}"


def instagram(image_url: str, caption: str, creds: dict) -> dict:
    ig_user, token = creds.get("ig_user_id"), creds.get("access_token")
    if not (ig_user and token):
        return {"status": "needs_share_sheet", "reason": "No Instagram Business/Creator account connected — use the share sheet.",
                "fallback": "share_sheet"}
    with httpx.Client(timeout=60) as c:
        r = c.post(_graph(f"{ig_user}/media"), data={"image_url": image_url, "caption": caption, "access_token": token})
        if r.status_code >= 400:
            raise PublishError(f"instagram container: {r.text[:200]}")
        creation = r.json()["id"]
        r = c.post(_graph(f"{ig_user}/media_publish"), data={"creation_id": creation, "access_token": token})
        if r.status_code >= 400:
            raise PublishError(f"instagram publish: {r.text[:200]}")
        return {"status": "posted", "post_id": r.json().get("id")}


def facebook(image: bytes, caption: str, creds: dict) -> dict:
    page, token = creds.get("page_id"), creds.get("page_access_token")
    if not (page and token):
        return {"status": "needs_share_sheet", "reason": "Direct posting to personal profiles is restricted by Meta — use the share dialog.",
                "fallback": "share_sheet"}
    with httpx.Client(timeout=60) as c:
        r = c.post(_graph(f"{page}/photos"), data={"caption": caption, "access_token": token, "published": "true"},
                   files={"source": ("lumina.jpg", image, "image/jpeg")})
        if r.status_code >= 400:
            raise PublishError(f"facebook: {r.text[:200]}")
        return {"status": "posted", "post_id": r.json().get("post_id") or r.json().get("id")}


def linkedin(image: bytes, caption: str, alt: str, creds: dict) -> dict:
    s = get_settings()
    token, person = creds.get("access_token"), creds.get("person_urn")
    if not (token and person):
        return {"status": "needs_connection", "reason": "Connect LinkedIn to post directly.", "fallback": "share_sheet"}
    h = {"Authorization": f"Bearer {token}", "LinkedIn-Version": s.linkedin_api_version, "X-Restli-Protocol-Version": "2.0.0"}
    with httpx.Client(timeout=60) as c:
        r = c.post("https://api.linkedin.com/rest/images?action=initializeUpload", headers=h,
                   json={"initializeUploadRequest": {"owner": person}})
        if r.status_code >= 400:
            raise PublishError(f"linkedin init: {r.text[:200]}")
        v = r.json()["value"]
        up = c.put(v["uploadUrl"], content=image, headers={"Authorization": f"Bearer {token}"})
        if up.status_code >= 400:
            raise PublishError(f"linkedin upload: {up.status_code}")
        body = {"author": person, "commentary": caption, "visibility": "PUBLIC",
                "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
                "content": {"media": {"id": v["image"], "altText": alt[:300]}}, "lifecycleState": "PUBLISHED",
                "isReshareDisabledByAuthor": False}
        r = c.post("https://api.linkedin.com/rest/posts", headers=h, json=body)
        if r.status_code >= 400:
            raise PublishError(f"linkedin post: {r.text[:200]}")
        return {"status": "posted", "post_id": r.headers.get("x-restli-id")}


def whatsapp(caption: str) -> dict:
    return {"status": "share_intent", "intent_url": "https://wa.me/?text=" + urllib.parse.quote(caption),
            "reason": "WhatsApp has no public API for personal Status — finish with one tap in WhatsApp (share sheet attaches the image)."}


def dispatch(platform: str, *, image: bytes, image_url: str, caption: str, alt: str, creds: dict) -> dict:
    s = get_settings()
    if platform == "whatsapp":
        return whatsapp(caption)
    if s.publish_dry_run:
        return {"status": "posted", "post_id": f"dryrun_{platform}_{uuid.uuid4().hex[:8]}", "dry_run": True}
    for attempt in range(3):  # FR-PUB-03 retry on failure
        try:
            if platform == "instagram":
                return instagram(image_url, caption, creds)
            if platform == "facebook":
                return facebook(image, caption, creds)
            if platform == "linkedin":
                return linkedin(image, caption, alt, creds)
            return {"status": "unsupported"}
        except (PublishError, httpx.HTTPError) as exc:
            log.warning("publish %s attempt %d failed: %s", platform, attempt + 1, exc)
            last = str(exc)
    return {"status": "failed", "error": last[:300]}
