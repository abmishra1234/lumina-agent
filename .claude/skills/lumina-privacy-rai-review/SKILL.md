---
name: lumina-privacy-rai-review
description: Mandatory privacy, security and responsible-AI review checklist mapped to the RFP IDs (FR-PRV, RAI-01..10, FR-ADV, FR-COA-06/07, FR-PUB-01, FR-STY-04). Use before merging any change that touches images, personal data, model calls, publishing, Advance Mode or the Coach.
---

# Privacy and responsible-AI review

Run this on the diff. Any **No** blocks the merge until fixed or explicitly waived by the RAI lead.

## Data flow (FR-PRV-01..05)
- [ ] Does any new code send images, metrics, health answers or text to a third party? It must go through `llm/*` (gated by `cloud_ok()`) **and** be triggered by a per-action user consent that the UI logs with `vault.logConsent(...)`.
- [ ] Field-level consent respected: only profile fields with `__cloud` set leave the device (`Coach.tsx::sharedFields`, Advance metrics).
- [ ] Server storage is ephemeral (`EphemeralStore`, TTL) or ciphertext-only (`/share`). No new DB tables with personal data.
- [ ] EXIF/GPS stripped by default on every import path.
- [ ] No personal data in logs, analytics, error messages or LangGraph state.

## Likeness and safety (RAI-01..04, FR-ADV-01/02)
- [ ] Identity-changing edits are only routable when `safety.allow_identity_edits` is true (single adult, not a public figure).
- [ ] Advance Mode still requires declared 18+, explicit consent, exactly one person, likeness check, and blocks minors/public figures.
- [ ] No feature can remove or reduce clothing, sexualise, or swap identities. Prompts keep the Gemini guardrail suffix.
- [ ] Dream Scene prompts pass `safety.check_scene_prompt` (blocked locations/sensitive events).

## Wellbeing (RAI-06, FR-ADV-03)
- [ ] No level beyond `realistic_max`; no extreme thinness or hyper-muscular presets.
- [ ] Escalation nudge still fires (routes_advance `NUDGE_AFTER`).
- [ ] Copy is supportive and non-shaming.

## Coach safety (FR-COA-06/07, RAI-08)
- [ ] `tests/test_coach_safety.py` passes: calorie floors, ≤1% body-weight loss/week, minors refused, pregnancy = no deficit, PAR-Q flags → gentle plan + doctor message.
- [ ] Marketplace never lists pills, fat burners, steroids or non-FSSAI supplements; labels Sponsored/Affiliate/Own brand; ranking by relevance first.

## Honesty and provenance (RAI-05, RAI-09, FR-STY-04, FR-PUB-04)
- [ ] Exports embed provenance (`core/provenance.build_manifest`); goal images keep the visible "AI-transformed goal image" label when posted.
- [ ] Stories never invent facts; Dream Scenes never claim a real visit; `#AIEdited` / `#AIGoalImage` are added by `_honesty_guard`.

## Publishing (FR-PUB-01/02)
- [ ] Posting only via `/publish/confirm` with `confirmed: true` and a valid digest-bound token. No background or scheduled posting without a fresh confirmation.
- [ ] OAuth tokens returned to the browser vault only; never persisted server-side.

## Prompt injection
- [ ] User text is sanitised (`sanitize_user_text`) and wrapped as data. Tool permissions for Agent SDK runs stay least-privilege.

Record the review outcome in the PR description with the checklist.
