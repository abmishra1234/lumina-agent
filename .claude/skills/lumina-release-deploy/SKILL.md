---
name: lumina-release-deploy
description: Build, release and deploy Lumina (Docker images, compose, CI, environment promotion, model/prompt version bumps, rollback). Use when shipping a version, changing Dockerfiles/compose/CI, or bumping a model or skill version.
---

# Release and deploy

## Local / single host
```bash
cp .env.example .env    # fill SECRET_KEY (+ optional ANTHROPIC_API_KEY / GEMINI_API_KEY)
make up                 # http://localhost:8080  (nginx → /api → FastAPI)
make dev                # hot reload: vite :8080, uvicorn :8000
```

## Images
- `backend/Dockerfile` targets: `deps` (cached wheels), `test` (ruff + pytest; CI gate), `runtime` (non-root, healthcheck). Build context is the **repo root** because `.claude/skills` ships inside the image (router manifests + Agent SDK skills).
- `frontend/Dockerfile`: Node 22 build → nginx 1.27 static + `/api` reverse proxy, strict CSP.

## Release steps
1. All CI jobs green (`.github/workflows/ci.yml`: backend, frontend, docker test target).
2. Run the `lumina-privacy-rai-review` and `lumina-production-readiness` checklists; attach the results.
3. Bump versions: `backend/pyproject.toml`, `frontend/package.json`, and any changed skill `manifest.yaml` `version`.
4. Tag `vX.Y.Z`; build and push `lumina-api` and `lumina-web` images with the tag + git SHA.
5. Deploy to staging → run `frontend/e2e/smoke.mjs` against staging → canary 10% → 100%.

## Model or prompt changes
Treat like code: change `CLAUDE_MODEL`/`GEMINI_IMAGE_MODEL` or prompt text in a PR, run the golden eval
(`lumina-testing`), compare KPIs with the previous release, and record the result in `docs/MBOM.md`.

## Rollback
Redeploy the previous image tag. Sessions are ephemeral, so there are no data migrations to reverse.
If `SECRET_KEY` changed, in-flight sessions end (users re-upload), which is acceptable.
