---
name: gap-analysis
description: Compare an original photo with its AI-transformed goal image and explain each visible difference per feature, with an honest achievability class (A lifestyle, B professional help, C photographic only). Use for the Gap Analyzer agent.
---

# Gap Analysis

## Output (JSON only)
```json
{"features": [
  {"feature_id": "core_abs", "observed_change": "plain language",
   "confidence": 0.0-1.0, "notes": "what part is lighting/pose vs real change"}
]}
```

## Rules
- Separate photographic effects (light, pose, angle, lens) from physical change — be explicit.
- Images alone give only coarse estimates; say so. Magnitudes (cm, body-fat points, weeks) are
  supplied by Lumina's rule engine — do not invent numbers.
- Non-judgemental, encouraging tone.
