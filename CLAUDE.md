# Lumina Agent — working agreement for Claude Code

Lumina is a privacy-first, human-in-the-loop image refinement platform (RFP SMAI/RFP/LUMINA/2026-01):
AI Mode loop, Dream Scene, Advance Mode (face/body goal image) → Gap Analysis → Transformation Coach,
one-confirmation social publishing, and an on-device Privacy Vault.

## Map
- `backend/app/graph/ai_mode.py`: LangGraph HITL loop (interrupts + SQLite checkpoints)
- `backend/app/agents/`: detector, planner (router), executor (+critic), feedback, story, safety, persona, gap, coach
- `backend/app/skills/`: registry (taxonomy, manifests), classical (device tier), generative (cloud tier), vision (metrics/identity)
- `backend/app/llm/`: Claude, Gemini, Claude Agent SDK wrappers. **All gated by `core/consent.cloud_ok()`**
- `backend/app/api/`: FastAPI routers; `backend/app/core/`: store (encrypted, TTL), consent, provenance, security
- `frontend/src/`: React 19 + Tailwind v4 + motion. `lib/vault.ts` = on-device encrypted vault
- `.claude/skills/`: runtime refinement skills (`manifest.yaml` + `SKILL.md`), agent skills
  (story-writer, transformation-coach, gap-analysis, image-deficiency-detection) and **developer skills** (`lumina-*`)
- `.claude/agents/`: `rai-reviewer`, `ui-critic` subagents

## Always use the developer skills
| When you… | Load skill |
|---|---|
| touch any UI | `lumina-ui-design-system` |
| add/upgrade a refinement capability or model | `lumina-add-refinement-skill` |
| edit graph, agents or llm wrappers | `lumina-agent-graph` |
| add/change an endpoint or client call | `lumina-api-contract` |
| touch images, personal data, publishing, Advance, Coach | `lumina-privacy-rai-review` (then run the `rai-reviewer` subagent) |
| write or fix tests, verify end to end | `lumina-testing` |
| prepare a release or change Docker/CI | `lumina-production-readiness`, `lumina-release-deploy` |

## Non-negotiables
1. Nothing leaves the user's control without per-action consent. New model calls go through `llm/*` only.
2. The AI Mode loop ends only on an explicit user action. The Critic's identity block is enforced server-side.
3. No nudity, undressing, identity swaps, minors in Advance Mode, public-figure edits, or extreme body presets.
4. Safety numbers (calories, loss rate, timelines) are deterministic code with tests, never LLM output.
5. Captions never invent facts; Dream Scenes never claim a real visit; goal images stay labelled.
6. The app must run with **zero API keys** (device skills + templates). Keep every fallback path working.

## Commands
```bash
cd backend && python -m pytest -q && ruff check app tests
cd frontend && npm run build
node frontend/e2e/smoke.mjs http://localhost:5173 ./shots   # then look at the screenshots
make up | make dev
```
