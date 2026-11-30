"""Approval-based E2E-encrypted sharing (FR-PRV-03).

The browser encrypts the item (AES-GCM) with a random key that lives only in
the URL fragment (`#k=...`), which browsers never send to servers. We store
ciphertext only, with expiry, view-once and one-tap revoke.
"""
from __future__ import annotations

import json
import secrets
import time

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app.config import get_settings

router = APIRouter(prefix="/share", tags=["vault-share"])


def _dir():
    d = get_settings().data_dir / "shares"
    d.mkdir(parents=True, exist_ok=True)
    return d


class ShareBody(BaseModel):
    ciphertext: str = Field(..., max_length=15_000_000)  # base64 AES-GCM blob
    iv: str
    kind: str = "image"           # image | report | plan
    recipient_label: str = ""     # "Trainer Rahul" (display only)
    expires_hours: int = Field(24, ge=1, le=24 * 7)
    view_once: bool = False


@router.post("")
def create(body: ShareBody):
    sid = secrets.token_urlsafe(12)
    revoke = secrets.token_urlsafe(18)
    rec = {**body.model_dump(), "created": time.time(), "expires": time.time() + body.expires_hours * 3600,
           "revoke_key": revoke, "views": 0}
    (_dir() / f"{sid}.json").write_text(json.dumps(rec))
    return {"share_id": sid, "revoke_key": revoke, "expires": rec["expires"]}


@router.get("/{sid}")
def fetch(sid: str):
    p = _dir() / f"{sid}.json"
    if not p.exists():
        raise HTTPException(404, "This link was revoked or has expired.")
    rec = json.loads(p.read_text())
    if time.time() > rec["expires"] or (rec["view_once"] and rec["views"] >= 1):
        p.unlink(missing_ok=True)
        raise HTTPException(404, "This link was revoked or has expired.")
    rec["views"] += 1
    p.write_text(json.dumps(rec))
    return {k: rec[k] for k in ("ciphertext", "iv", "kind", "recipient_label", "expires", "view_once")}


@router.delete("/{sid}")
def revoke(sid: str, x_revoke_key: str = Header(...)):
    p = _dir() / f"{sid}.json"
    if p.exists():
        rec = json.loads(p.read_text())
        if not secrets.compare_digest(rec["revoke_key"], x_revoke_key):
            raise HTTPException(403, "Wrong revoke key")
        p.unlink()
    return {"revoked": True}
