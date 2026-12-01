---
name: portrait-retouch-fs
description: Texture-preserving portrait retouch for Lumina Agent. Use when the Router binds a refinement step whose task is one of blemishes, uneven_skin, under_eye, tired_look, beauty_retouch.
---

# Texture-preserving portrait retouch

Covers the face and the neck/upper chest (only skin connected to the face). Small dark spots, acne marks and
grain specks are healed first (morphological black-hat; larger marks such as moles stay). Then three-band
frequency separation on skin only (eyes, brows, lips and hair are masked out using the person's own
cheek colour, so it works for every skin tone). Softens wrinkles, fine lines and blotchy tone while keeping pores and
facial structure; under the eyes it softens puffy shading and brings dark circles' brightness and tint toward the person's own
cheek. No overall skin lightening.

Other device skills (sharpen, low-light, subject pop) use the same skin mask via `skin_safe()` so they never dig
texture into skin, and the Critic ranks candidates down when skin texture gets harsher.

## Contract
- **Tasks:** `blemishes`, `uneven_skin`, `under_eye`, `tired_look`, `beauty_retouch`
- **Tier:** device (opencv) — Runs on-device / in-process; no data leaves the user's control.
- **Intensities:** subtle / balanced / bold (mapped to 0.35 / 0.65 / 1.0)
- **Fallbacks:** none (step is skipped with an explanation)
- **Licence:** Apache-2.0 — commercial use: yes
- **Implementation:** `backend/app/skills/classical.py` (handler key `portrait-retouch-fs`)

## Guardrails
- Respect protected regions passed by the user ("don't touch my face", "keep background").
- Never lighten skin tone, never alter clothing coverage, never change identity.
- Output must pass the Critic: identity similarity >= threshold (default 0.85) and no quality regression.
