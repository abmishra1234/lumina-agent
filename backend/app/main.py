"""Lumina Agent — FastAPI entrypoint."""
from __future__ import annotations

import asyncio
import contextlib
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import routes_advance, routes_ai, routes_backgrounds, routes_coach, routes_meta, routes_publish, routes_share
from app.config import get_settings
from app.core.store import get_store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("lumina")


async def _purger():
    while True:
        with contextlib.suppress(Exception):
            n = get_store().purge_expired()
            if n:
                log.info("privacy purge: deleted %d expired sessions", n)
            import json
            import time

            for p in (get_settings().data_dir / "shares").glob("*.json"):
                if json.loads(p.read_text()).get("expires", 0) < time.time():
                    p.unlink(missing_ok=True)
        await asyncio.sleep(60)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_purger())
    s = get_settings()
    log.info("Lumina up | claude=%s gemini=%s dry_run=%s", s.has_claude, s.has_gemini, s.publish_dry_run)
    yield
    task.cancel()


settings = get_settings()
app = FastAPI(title="Lumina Agent API", version="1.0.0", lifespan=lifespan,
              description="Agentic image refinement, Advance Mode, Coach, Social Publisher and Privacy Vault.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=False, allow_methods=["*"], allow_headers=["*"],
    expose_headers=["X-Lumina-Provenance", "Content-Disposition"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Permissions-Policy", "camera=(self), geolocation=()")
    return resp


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):  # never leak internals / image content
    log.exception("unhandled error on %s", request.url.path)
    return JSONResponse({"detail": "Something went wrong. Your images were not shared anywhere."}, status_code=500)


for r in (routes_meta, routes_ai, routes_backgrounds, routes_advance, routes_coach, routes_publish, routes_share):
    app.include_router(r.router, prefix=settings.api_prefix)
