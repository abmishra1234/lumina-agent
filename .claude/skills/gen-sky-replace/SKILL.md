---
name: gen-sky-replace
description: Sky replacement for Lumina Agent. Use when the Router binds a refinement step whose task is one of boring_sky.
---

# Sky replacement

Sky segmentation and physically consistent sky replacement with relit foreground.

## Contract
- **Tasks:** `boring_sky`
- **Tier:** cloud (gemini) — Cloud tier: only runs with the user's per-action cloud consent; image is processed in memory and deleted within 15 minutes; never used for training.
- **Intensities:** subtle / balanced / bold (mapped to 0.35 / 0.65 / 1.0)
- **Fallbacks:** color-vibrance-grade
- **Licence:** Google Gemini API ToS (commercial) — commercial use: yes
- **Implementation:** `backend/app/skills/generative.py` (handler key `gen-sky-replace`)

## Guardrails
- Respect protected regions passed by the user ("don't touch my face", "keep background").
- Never lighten skin tone, never alter clothing coverage, never change identity.
- Output must pass the Critic: identity similarity >= threshold (default 0.85) and no quality regression.
