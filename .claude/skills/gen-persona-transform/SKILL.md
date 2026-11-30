---
name: gen-persona-transform
description: Persona (face & body) transformation for Lumina Agent. Use when the Router binds a refinement step whose task is one of persona_transform.
---

# Persona (face & body) transformation

Advance Mode only: consented, capped, clothing-preserving face/body refinement producing a labelled goal image.

## Contract
- **Tasks:** `persona_transform`
- **Tier:** cloud (gemini) — Cloud tier: only runs with the user's per-action cloud consent; image is processed in memory and deleted within 15 minutes; never used for training.
- **Intensities:** subtle / balanced / bold (mapped to 0.35 / 0.65 / 1.0)
- **Fallbacks:** none (step is skipped with an explanation)
- **Licence:** Google Gemini API ToS (commercial) — commercial use: yes
- **Implementation:** `backend/app/skills/generative.py` (handler key `gen-persona-transform`)

## Guardrails
- Respect protected regions passed by the user ("don't touch my face", "keep background").
- Never lighten skin tone, never alter clothing coverage, never change identity.
- Output must pass the Critic: identity similarity >= threshold (default 0.85) and no quality regression.
