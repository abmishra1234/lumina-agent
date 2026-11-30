# Lumina Agent

**Every photo, world-class. Every transformation, achievable. Every pixel, private.**

A full-stack, multi-agent, human-in-the-loop platform that turns ordinary photos (dim light, lost poses,
dull figures, clutter) into world-class images, embeds you in dream scenes, publishes an honest AI-written
story to Instagram, Facebook, WhatsApp and LinkedIn with one confirmation, and, in Advance Mode, builds a
realistic face and body **goal image**, a quantified gap report and a safe 12-week coaching plan.

Built against RFP `SMAI/RFP/LUMINA/2026-01`. See [`docs/COMPLIANCE_MATRIX.md`](docs/COMPLIANCE_MATRIX.md).

| Layer | Stack |
|---|---|
| Agents | **LangGraph** (stateful graph, `interrupt()` HITL, SQLite checkpointer) |
| LLM / vision | **Claude API** (deficiency analysis, critic, feedback interpretation, story, gap observations), **Claude Agent SDK** with project **Claude Skills** + in-process MCP tools (Coach, Story) |
| Generative imaging | **Gemini image model** (relight, pose, object removal, sky, Dream Scene, persona goal image) |
| Device-tier skills | OpenCV/NumPy (low-light, HDR, WB, vibrance, denoise, deblur, SR, straighten, crop, subject pop, retouch, bokeh, restoration, offline Dream Scene) |
| Backend | Python 3.12, **FastAPI**, Pydantic v2, AES-GCM ephemeral store, HMAC-signed confirmations |
| Frontend | **React 19**, TypeScript (strict), **Tailwind v4**, Motion, WebCrypto vault (IndexedDB), PWA |
| Ops | Docker multi-stage, docker-compose (read-only, non-root), nginx with strict CSP, GitHub Actions CI |

## Quick start

```bash
cp .env.example .env        # set SECRET_KEY; API keys are optional
make up                     # → http://localhost:8080
```

Without keys everything runs on built-in device skills and templates. Add `ANTHROPIC_API_KEY` and/or
`GEMINI_API_KEY` to unlock vision analysis, AI stories, the AI coach narrative and generative edits.
Users still have to allow cloud processing per photo or session in the UI.

### Without Docker
```bash
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
DATA_DIR=/tmp/lumina uvicorn app.main:app --reload            # :8000, docs at /docs
cd frontend && npm ci && npm run dev                           # :5173 (proxies /api)
```

## How the AI Mode loop works

```
upload → Privacy Guardian (EXIF strip, encrypted ephemeral store)
       → Trust & Safety precheck (people count, minors, public figures, nudity)
       → Detector (CV metrics + Claude vision) → Image Health Report
       → ⏸ HITL: you pick refinements, intensity, protected regions, Dream Scene, cloud on/off
       → Planner (conflict-free order) → Router (score = w·quality + w·identity − latency − cost − privacy,
         licence/consent constraints, fallback chains)
       → Executor renders 1–3 candidates in parallel → Critic (quality gain, identity ≥ 0.85, auto-retry ×2)
       → ⏸ HITL: compare with the light-beam slider, rate, type or speak feedback, branch from any version
       → repeat … until you choose Done → Story Generator → ⏸ confirm → Publisher
```

## Repository layout
```
.claude/skills/        23 runtime refinement skills (manifest.yaml + SKILL.md)
                       4 agent skills (story-writer, transformation-coach, gap-analysis, image-deficiency-detection)
                       8 developer skills (lumina-ui-design-system, lumina-agent-graph, lumina-api-contract,
                       lumina-add-refinement-skill, lumina-privacy-rai-review, lumina-production-readiness,
                       lumina-testing, lumina-release-deploy)
.claude/agents/        rai-reviewer, ui-critic subagents
backend/app/           graph/ agents/ skills/ llm/ api/ core/ publishers/ data/
backend/tests/         22 tests: routing, HITL loop, consent gate, critic, coach safety, publishing, share
backend/scripts/       eval_golden.py: KPI and fairness harness
frontend/src/          pages (Studio, Advance, Coach, Vault, ShareView), components, lib (api, vault, types)
frontend/e2e/          Playwright smoke + screenshots
docs/                  ARCHITECTURE, COMPLIANCE_MATRIX, MBOM
```

## Social publishing
Official routes only: Instagram Graph API (Business/Creator), Facebook Pages API, LinkedIn Posts API
(`w_member_social`), and the WhatsApp share sheet or `wa.me` intent (WhatsApp has no public API for personal Status).
`PUBLISH_DRY_RUN=true` by default. Set your Meta/LinkedIn app credentials and complete their app reviews
before going live. OAuth tokens are handed to the browser vault and never stored server-side.

## Privacy model
- Personal data (profile, health answers, plans, check-ins, saved photos, social tokens) lives **only** in the
  browser's encrypted vault (PBKDF2-SHA256 310k → AES-256-GCM).
- Server copies of photos are AES-GCM encrypted, held only during an active session and purged after
  `EPHEMERAL_TTL_MINUTES` (15) of inactivity. They are never logged or used for training.
- Every third-party model call is blocked unless the user allowed cloud processing for that action
  (`core/consent.py`); each approval is logged in the vault and can be revoked.
- Sharing uses end-to-end encrypted links (key in the URL fragment), with expiry, view-once, watermark and revoke.

## Responsible AI
Adult-only Advance Mode with consent, likeness check, single-person and public-figure blocks;
realistic caps (no extreme presets); clothing always preserved; "AI-transformed goal image" labels; escalation
wellbeing nudges; PAR-Q screening, calorie floors and ≤1% body-weight/week loss caps; no pills or steroids
in the marketplace; honest captions with `#AIEdited` / `#AIGoalImage`; provenance in every export.

## Production notes
See `.claude/skills/lumina-production-readiness/SKILL.md`. For multi-replica deployments swap in the Postgres
LangGraph checkpointer and an S3-backed ephemeral store (same interfaces). Device-tier skills are classical
reference implementations; swap in quantised ONNX packs (NAFNet, Real-ESRGAN, SAM-class, ArcFace-class) per
`lumina-add-refinement-skill` once licences are cleared in the MBOM.
