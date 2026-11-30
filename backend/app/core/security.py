"""HMAC-signed short-lived tokens (publish confirmation, public media URLs, OAuth state)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from app.config import get_settings


def _key() -> bytes:
    return hashlib.sha256(get_settings().secret_key.encode()).digest()


def sign(payload: dict, ttl_s: int) -> str:
    body = {**payload, "exp": int(time.time()) + ttl_s}
    raw = base64.urlsafe_b64encode(json.dumps(body, separators=(",", ":"), sort_keys=True).encode()).decode().rstrip("=")
    mac = hmac.new(_key(), raw.encode(), hashlib.sha256).hexdigest()[:40]
    return f"{raw}.{mac}"


def verify(token: str) -> dict | None:
    try:
        raw, mac = token.rsplit(".", 1)
        if not hmac.compare_digest(mac, hmac.new(_key(), raw.encode(), hashlib.sha256).hexdigest()[:40]):
            return None
        body = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
        return body if body.get("exp", 0) >= time.time() else None
    except Exception:
        return None
