---
name: lowlight-retinex
description: Low-light & shadow lift for Lumina Agent. Use when the Router binds a refinement step whose task is one of low_light, underexposure, crushed_shadows, shadow_lift.
---

# Low-light & shadow lift

Multi-scale Retinex-style enhancement: CLAHE on L channel of LAB, adaptive gamma, shadow lift with highlight protection.

## Contract
- **Tasks:** `low_light`, `underexposure`, `crushed_shadows`, `shadow_lift`
- **Tier:** device (opencv) — Runs on-device / in-process; no data leaves the user's control.
- **Intensities:** subtle / balanced / bold (mapped to 0.35 / 0.65 / 1.0)
- **Fallbacks:** tone-hdr
- **Licence:** Apache-2.0 — commercial use: yes
- **Implementation:** `backend/app/skills/classical.py` (handler key `lowlight-retinex`)

## Guardrails
- Respect protected regions passed by the user ("don't touch my face", "keep background").
- Never lighten skin tone, never alter clothing coverage, never change identity.
- Output must pass the Critic: identity similarity >= threshold (default 0.85) and no quality regression.
