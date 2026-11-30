---
name: lumina-add-refinement-skill
description: Step-by-step procedure to add or upgrade an image refinement skill (manifest, SKILL.md, handler, taxonomy, routing, tests, MBOM). Use when adding a new deficiency type, a new model/provider, or swapping a classical skill for an ONNX/diffusion model.
---

# Add or upgrade a refinement skill

Runtime skills live in `.claude/skills/<skill-id>/` and are **both** router metadata
(`manifest.yaml`) and Agent-SDK-readable docs (`SKILL.md`). Keep them in sync.

## 1. Taxonomy
If it's a new task id, add it to `backend/app/skills/registry.py`:
- `TAXONOMY` (detectable deficiency) or `CREATIVE` (user-chosen effect), with `category` + plain `label`.
- Place it in `STAGE_ORDER` so plans stay conflict-free (restore → geometry → denoise → deblur → generative → scene → light → colour → portrait → subject → background → framing → upscale).
- If it changes how a person looks, add it to `IDENTITY_SENSITIVE` (RAI-01 gate).

## 2. Manifest (`manifest.yaml`)
```yaml
id: my-skill            # kebab-case, matches folder
name: Human name
version: 1.0.0          # bump on any behaviour change
tasks: [task_id]
tier: device | cloud
provider: opencv | onnx | gemini | claude
model: "<family + exact version>"
licence: "<SPDX or ToS>"
commercial_use: true    # MUST be true; non-commercial weights are rejected by the router & tests
cost: 0.0–1.0           # relative
privacy_risk: 0.0–1.0   # 0 for in-process
eval: {quality: 0–1, identity: 0–1}   # from the golden eval set, not guesses
latency_ms: 120
fallbacks: [device-skill-id]          # cloud skills need a device fallback where one exists
```

## 3. Handler
- Device: add `def my_handler(rgb, t, p) -> np.ndarray` in `backend/app/skills/classical.py` and register in `HANDLERS`.
  Never change skin tone; respect `p` keys; return same dtype (uint8 RGB).
- Cloud: add a prompt builder in `backend/app/skills/generative.py` `PROMPTS`. Prompts are instructions only; the guardrail suffix in `llm/gemini.py` is appended automatically. Return `None` on failure so the fallback chain runs.
- All third-party calls must sit behind `cloud_ok()` (already true for `llm/*`).

## 4. Detector (optional)
If it's detectable, add a CV heuristic in `agents/detector.py::_heuristics` and/or rely on the vision LLM (ids listed in the `image-deficiency-detection` skill, so update that SKILL.md too).

## 5. Tests (required)
- `tests/test_router.py::test_every_manifest_is_commercial_and_has_handler` must pass.
- Add a routing test (device preferred without consent; cloud only with consent).
- Add an identity test on a real face if `identity < 0.95`.

## 6. Docs
Add a row to `docs/MBOM.md` (model, licence, source, version, commercial-use confirmation).
