---
name: beauty-glow
description: Soft-glow beauty filter for Lumina Agent. Use when the Router binds a refinement step whose task is beauty_glow.
---

# Soft-glow beauty filter

The digital cousin of a Pro-Mist diffusion lens filter: highlights bloom softly, micro-contrast eases (a little more on
faces), shadows open up, highlights roll off, colour warms slightly and the frame gets a gentle vignette.

It acts on the whole picture like a lens filter and never reshapes or retouches an individual face, so it is offered for
group photos as well (unlike `portrait-retouch-fs`, which needs a single adult subject).

## Contract
- **Tasks:** `beauty_glow`
- **Tier:** device (opencv) — runs in-process; no data leaves the user's control.
- **Intensities:** subtle / balanced / bold (mapped to 0.35 / 0.65 / 1.0)
- **Fallbacks:** none (step is skipped with an explanation)
- **Licence:** Apache-2.0 — commercial use: yes
- **Implementation:** `backend/app/skills/classical.py` (handler key `beauty-glow`)

## Guardrails
- Respect protected regions passed by the user.
- Never lighten skin tone selectively, never reshape faces or bodies.
- Output must pass the Critic: identity similarity >= threshold (default 0.85) and no quality regression.
