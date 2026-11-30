---
name: lumina-api-contract
description: Conventions for Lumina's FastAPI endpoints and the typed frontend client — request/response models, errors, privacy-safe logging, and keeping api.ts/types.ts in sync. Use when adding or changing any route under backend/app/api or any call in frontend/src/lib/api.ts.
---

# API contract conventions

- Routers live in `backend/app/api/routes_*.py`, mounted under `/api` in `main.py`. One router per capability (ai-mode, advance-mode, coach, publish, vault-share, meta).
- **Bodies are Pydantic models** with bounds (`Field(ge=, le=, max_length=)`). File uploads use `UploadFile` + `Form` and must pass `core/store.load_upload` (size cap, EXIF strip, orientation).
- **Errors:** `HTTPException(status, "<what happened. how to fix>")`. Use 400 (missing consent/confirmation), 403 (policy: age, likeness, minors, public figures, tampered token), 410 (session expired/purged), 413/415 (upload), 422 (invalid choice, e.g. blocked scene). The global handler never leaks internals.
- **Never log** image bytes, captions, profile metrics, tokens or LLM prompts containing user text.
- **Stateless personal data:** coach/plan endpoints compute and return; they don't persist. Persistence of personal data happens in the browser vault only.
- **Side effects need a signed confirmation** (`core/security.sign/verify`, ≤15 min TTL, bound to a digest of exactly what was previewed), e.g. `/publish/confirm`.
- **Long-running work** runs in sync endpoints (FastAPI threadpool) or `run_in_threadpool`; don't block the event loop with OpenCV/LLM calls inside `async def`.

## Frontend sync
1. Add/adjust the TypeScript shape in `frontend/src/lib/types.ts`.
2. Add a typed method in `frontend/src/lib/api.ts` (`req<T>`, `json(body)` helper). Never call `fetch` directly from components except for blob downloads.
3. Surface `ApiError.message` via `useToast()(msg, "error")`, since backend messages are user-facing.
4. `npm run build` must pass with `strict` TS.

## Versioning
Breaking changes → add `/api/v2/...` routes; keep v1 until the mobile apps migrate.
