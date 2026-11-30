# Architecture

## Components
```
Browser (React PWA) ──────────────── nginx (CSP, /api proxy) ──── FastAPI (uvicorn)
 ├─ Studio / Advance / Coach / Vault                              ├─ LangGraph AI Mode graph ── SQLite checkpointer (ids only)
 ├─ WebCrypto vault (IndexedDB, AES-GCM)                          ├─ Agents: safety · detector · planner/router · executor/critic
 ├─ Consent log, social tokens, plans                             │          feedback · story · persona · gap · coach
 └─ E2E share encrypt/decrypt                                     ├─ Skills: classical (device) · generative (cloud) · vision
                                                                  ├─ LLM gateways (consent-gated): Claude · Gemini · Agent SDK
                                                                  ├─ EphemeralStore (AES-GCM at rest, 15-min TTL purge)
                                                                  └─ Publishers: Instagram · Facebook · LinkedIn · WhatsApp intent
```

## Agent catalogue → code
| RFP agent | Implementation |
|---|---|
| Supervisor / Orchestrator | `graph/ai_mode.py` (StateGraph, conditional edges, `interrupt()`, `_consented` wrapper) |
| Deficiency Detector + Scene Understanding | `agents/detector.py` + `skills/vision.py` + skill `image-deficiency-detection` |
| Refinement Planner | `agents/planner.py::build_plan` (stage order in `registry.STAGE_ORDER`) |
| Skill & Model Router | `agents/planner.py::route/score` (weighted score, licence/consent/provider constraints, fallbacks, logged reasons) |
| Executor | `agents/executor.py::run_plan/run_step` (fallback chain, protected regions, parallel candidates) |
| Critic / QA | `agents/executor.py::critique` (NR-IQA proxy, identity ≥ threshold, auto-retry, server-side block) |
| Dream-Scene Composer | skills `gen-dream-scene` → fallback `classic-dream-composite` (matte, harmonisation, light wrap, contact shadow) |
| Feedback Interpreter | `agents/feedback.py` (Claude JSON deltas → rule fallback; voice via Web Speech API) |
| Persona Transformation | `agents/persona.py` (catalogue, caps, consent-gated generation, labelled output) |
| Gap Analyzer | `agents/gap.py` (rule engine for magnitudes/time + vision observations + heat-map) |
| Transformation Coach | `agents/coach.py` (PAR-Q, Mifflin-St Jeor, floors, 12-week plan, progress, ICS) + Agent SDK skill `transformation-coach` with MCP tools |
| Story Generator | `agents/story.py` + skill `story-writer` + honesty guard |
| Social Publisher | `api/routes_publish.py` + `publishers/adapters.py` |
| Privacy Guardian | `core/consent.py`, `core/store.py`, frontend `lib/vault.ts` |
| Trust & Safety | `agents/safety.py` (vision classifier, scene blocklist, injection sanitiser) |

## Claude usage
- **Messages API** (`llm/claude.py`): vision JSON for detection, safety, likeness and gap observations; fast model for feedback and captions.
- **Claude Agent SDK** (`llm/agent_sdk.py`): runs with `setting_sources=["project"]` so the repo's `.claude/skills`
  load; an explicit `skills=[...]` allow-list; least-privilege tools; an in-process MCP server
  (`create_sdk_mcp_server`) exposing deterministic `safe_targets` / `exercise_library` tools to the Coach agent.
- **Gemini** (`llm/gemini.py`): instruction-based image edits with a hard guardrail suffix; returns `None` on refusal so the router falls back.

## Data objects (RFP §10.2)
Session (`AIState`), DeficiencyReport (`detector.detect`), RefinementPlan (`planner.build_plan`), SkillManifest
(`registry.SkillManifest`), GapReport (`gap.analyse`), CoachPlan (`coach.build_plan`), ConsentRecord
(`vault.logConsent`), PublishJob (`/publish/prepare` + `/confirm`).

## Provenance
Exports embed a C2PA-shaped manifest (actions, AI label, skills used) in PNG text chunks / JPEG EXIF
`ImageDescription`, and return it in `X-Lumina-Provenance`. For signed C2PA credentials, add `c2pa-python`
with the organisation's certificate in KMS inside `core/provenance.py` (`signature` field).

## Scaling path
SQLite checkpointer → `langgraph-checkpoint-postgres`; `EphemeralStore` → S3 (SSE-KMS + lifecycle);
generative tier → self-hosted diffusion on Triton behind a new `llm/` gateway (same consent gate);
device tier → ONNX Runtime Web/Mobile packs executed client-side for true on-device processing.
