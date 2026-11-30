---
name: lumina-agent-graph
description: Rules for changing Lumina's LangGraph agent loop (AI Mode HITL graph), agents and the Claude/Gemini/Agent SDK wrappers safely. Use when editing backend/app/graph, backend/app/agents or backend/app/llm.
---

# Working on the agent graph

`backend/app/graph/ai_mode.py`:
`precheck → detect → [select interrupt] → plan → execute(+critic) → [review interrupt] → detect …` and `→ finalize → END`.

## Invariants (tests enforce most)
1. **The agent never ends the loop.** Only `end_session: true` from the user exits (`select` or `review`). Text like "looks great" only sets `suggest_finish`.
2. **Interrupt nodes are idempotent before `interrupt()`**: LangGraph re-runs the node on resume. Put nothing expensive or side-effecting before the `interrupt(...)` call.
3. **Checkpoints hold ids, never pixels or personal data.** Images go through `core/store.py` (AES-GCM, TTL purge). Don't put base64 images, profile metrics or tokens in state.
4. **Consent scope.** Every node runs inside `_consented()` → `cloud_scope(state.cloud_allowed)`. Any new LLM/model call must go through `llm/claude.py`, `llm/gemini.py` or `llm/agent_sdk.py` (they check `cloud_ok()`). Never instantiate SDK clients elsewhere.
5. **Critic is enforced server-side.** A candidate with `critic.passes == False` can never become a version (`review` node). Keep this.
6. **Deterministic safety numbers.** Calories, loss rates, magnitudes and timelines come from `agents/coach.py` / `agents/gap.py`. LLMs only explain or personalise; never parse numbers out of LLM text.
7. **Fallbacks everywhere.** Each LLM call returns `None` on any failure and the caller has a heuristic/template path. The app must work with zero API keys.
8. **Untrusted text** (feedback, scene prompts, story context) goes through `agents/safety.sanitize_user_text` and is wrapped as data in prompts.

## Adding a node
- Add the function, register in `build_graph()` (wrapped by `_consented`), wire edges, add the state keys to `AIState`.
- Expose new state in `routes_ai._view` and `frontend/src/lib/types.ts::SessionView`.
- Add an API test that drives the loop through the new node.

## Models
Model ids come from settings (`CLAUDE_MODEL`, `CLAUDE_FAST_MODEL`, `GEMINI_IMAGE_MODEL`). Don't hard-code ids in agents.
Agent SDK runs use `setting_sources=["project"]`, an explicit `skills=[...]` allow-list, `disallowed_tools` for Bash/Write/Edit/Web, and in-process MCP tools for deterministic data.

## Persistence at scale
SQLite checkpointer is fine for single-node. For multi-replica, swap to `langgraph-checkpoint-postgres` in `get_graph()` (same interface); the image store needs shared storage (S3 with lifecycle deletion + SSE-KMS) behind the same `EphemeralStore` API.
