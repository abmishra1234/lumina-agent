---
name: lumina-production-readiness
description: Production-readiness gate for Lumina — security hardening (OWASP ASVS/MASVS L2), configuration, observability, performance, scalability and operations. Use before a release, when deploying to a new environment, or when asked "is this production ready?".
---

# Production readiness gate

## Configuration
- [ ] `SECRET_KEY` is ≥48 random chars from a secret manager (it derives the at-rest image key and signs tokens). Rotating it invalidates in-flight sessions, which is acceptable.
- [ ] `PUBLISH_DRY_RUN=false` only after Meta and LinkedIn app review is approved; `PUBLIC_BASE_URL` is public HTTPS.
- [ ] `CORS_ORIGINS` lists exact origins (no `*`). `EPHEMERAL_TTL_MINUTES ≤ 15`.
- [ ] API keys only via env/secret manager; `.env` never committed.

## Security
- [ ] Containers run as non-root, `read_only: true`, `no-new-privileges` (docker-compose.yml). Keep it.
- [ ] TLS terminates at the edge (ingress/ALB); HSTS enabled there. nginx CSP stays strict (`connect-src 'self'`).
- [ ] Rate limits at the edge for `/api/sessions`, `/api/advance/*`, `/api/publish/*`, `/api/share` (e.g. 30/min/IP) and request body caps (45 MB).
- [ ] Dependency scan (pip-audit, npm audit) and SBOM (syft) in CI; MBOM in `docs/MBOM.md` current.
- [ ] Pen-test findings: zero open critical or high.

## Observability
- [ ] Structured logs without content (see `lumina-api-contract`). Router decisions are logged by `lumina.router` with reasons only.
- [ ] Tracing: set `LANGSMITH_TRACING=true` + `LANGSMITH_API_KEY` **only** with redaction of inputs/outputs (`LANGSMITH_HIDE_INPUTS=true`, `LANGSMITH_HIDE_OUTPUTS=true`), or OpenTelemetry with attribute filtering.
- [ ] Metrics: time-to-first-preview, render latency per skill, critic reject rate, HITL iterations to acceptance, publish success rate, purge count.
- [ ] Health: `/api/health` (liveness), `/api/capabilities` (readiness: providers configured).

## Performance and scale
- [ ] Working images are capped at 2048px; exports up to 4× run on demand.
- [ ] API workers: start at `2 × vCPU`; OpenCV releases the GIL. Generative calls are I/O bound.
- [ ] Multi-replica: switch to the Postgres checkpointer and an S3-backed `EphemeralStore` (SSE-KMS, 1-day lifecycle rule plus the app's TTL purge), with sticky sessions not required.
- [ ] GPU tier (optional self-hosted diffusion): Triton/vLLM behind a new provider in `llm/`, same `cloud_ok()` gate.

## Frontend
- [ ] `npm run build` green; main bundle < 450 KB gzip-friendly; pages lazy-loaded.
- [ ] Lighthouse ≥ 90 for performance and accessibility on mobile.
- [ ] PWA manifest present; service worker optional (don't cache API responses).

## Operations
- [ ] Runbook: provider outage → app keeps working on device skills (verify by unsetting keys).
- [ ] Backups: **none** for ephemeral data by design; document this in the DPIA.
- [ ] Incident: a privacy incident (unconsented egress) is Sev-1.
