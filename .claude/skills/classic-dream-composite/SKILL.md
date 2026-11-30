---
name: classic-dream-composite
description: Dream-Scene (offline preview) for Lumina Agent. Use when the Router binds a refinement step whose task is one of dream_scene.
---

# Dream-Scene (offline preview)

Offline fallback: subject matte composited onto a procedurally generated scene backdrop with colour harmonisation. Labelled AI-edited.

## Contract
- **Tasks:** `dream_scene`
- **Tier:** device (opencv) — Runs on-device / in-process; no data leaves the user's control.
- **Intensities:** subtle / balanced / bold (mapped to 0.35 / 0.65 / 1.0)
- **Fallbacks:** none (step is skipped with an explanation)
- **Licence:** Apache-2.0 — commercial use: yes
- **Implementation:** `backend/app/skills/classical.py` (handler key `classic-dream-composite`)

## Guardrails
- Respect protected regions passed by the user ("don't touch my face", "keep background").
- Never lighten skin tone, never alter clothing coverage, never change identity.
- Output must pass the Critic: identity similarity >= threshold (default 0.85) and no quality regression.
