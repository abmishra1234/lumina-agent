---
name: lumina-testing
description: How to test Lumina — backend pytest suites, safety/RAI tests, frontend type/build checks, Playwright UI smoke screenshots and the golden image evaluation harness. Use when writing tests, fixing failures, or verifying a change end to end.
---

# Testing Lumina

## Fast loop
```bash
cd backend && python -m pytest -q          # 20+ tests, ~6 s, no network (keys blanked in conftest)
cd backend && ruff check app tests
cd frontend && npm run build               # strict TS + production bundle
```

## Suites
| File | Guards |
|---|---|
| `tests/test_router.py` | MBOM commercial-use, handlers exist, device-first routing, identity gate, plan ordering, fallbacks |
| `tests/test_api.py` | HITL loop never self-terminates, versions, publish confirmation + tamper, goal-label rule, Advance gates, blocked scenes, marketplace, E2E share, consent gate, critic enforcement |
| `tests/test_coach_safety.py` | calorie floors, ≤1%/week, minors, pregnancy, PAR-Q, banned protocols, ICS |
| `tests/test_feedback.py` | NL feedback → deltas, prompt-injection neutralisation |

New behaviour needs a test in the matching file. Safety rules get a **negative** test (prove the bad thing is blocked).

## UI smoke (Playwright)
With the stack running (`make dev` or vite + uvicorn):
```bash
node frontend/e2e/smoke.mjs http://localhost:5173 ./shots
```
It uploads `frontend/e2e/fixtures/portrait.jpg`, runs one AI Mode round, finishes, opens the publish sheet and the Coach (creating a test vault), then captures desktop and mobile screenshots. **Open the screenshots and look at them.** Layout bugs don't show up in DOM asserts.

## Golden evaluation (quality KPIs, RFP §11)
`backend/scripts/eval_golden.py <dir-of-images>` runs auto-best on every image and reports
mean quality gain (target ≥ +25%), identity similarity (≥ 0.85), critic reject rate and latency.
Run it per release on the licensed golden set; segment results by skin tone, age and gender
(fairness: within ±5%).

## Never
- Never call real model APIs or social networks in tests (dry-run default; keys blanked).
- Never commit real people's photos without a model release; use the fixture or synthetic images.
