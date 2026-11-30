# Requirement compliance matrix (Appendix B)

C = Comply · P = Partial (reference implementation; production upgrade path noted) · A = Alternative

| ID | Status | Response and evidence |
|---|---|---|
| FR-ING-01 | P | JPEG/PNG/WEBP/HEIC (pillow-heif) via upload and camera capture (`Dropzone`, `capture`). DNG RAW and share-intent need the native apps. `core/store.load_upload` |
| FR-ING-02 | C | EXIF/GPS stripped by default, opt-in keep toggle. `load_upload`, Studio toggle |
| FR-DET-01 | C | 44-type taxonomy (`registry.TAXONOMY`), severity 0–100, region, plain-language explanation. `agents/detector.py` |
| FR-DET-02 | C | Image Health Report: score, grouped issues, severity meters, est. gain per fix. `Studio.tsx::SelectStage` |
| FR-DET-03 | C | Auto-best bundle (`report.auto_best`) and Auto-best button |
| FR-DET-04 | C | Scene type: portrait, group, landscape, night, old_photo (CV) plus vision LLM types |
| FR-DET-05 | P | ~0.6 s analysis at 1 MP on 2 vCPU server; on-device target needs ONNX packs |
| FR-AIM-01 | C | LangGraph StateGraph + SQLite checkpointer; sessions resume after reload (`sessionStorage` id) |
| FR-AIM-02 | C | Version tree (`max_versions=40`), branch from any version, compare slider |
| FR-AIM-03 | P | Text + voice (Web Speech API, browser language). Feedback LLM handles Indian languages; rule fallback is English |
| FR-AIM-04 | P | Intensity and protected-region preferences persist per session; cross-session style learning is roadmap |
| FR-AIM-05 | C | `executor.what_changed` per candidate |
| FR-AIM-06 | C | Critic blocks identity < 0.85 and is enforced server-side (`review` node), tested |
| FR-AIM-07 | C | Export JPEG/PNG/WEBP, 1×/2×/4×, provenance manifest, optional visible badge |
| 7.3 Router | C | Weighted score, licence/consent/provider constraints, device-first with cloud gain threshold, fallbacks, logged reasons |
| FR-DS-01 | C | Curated scene gallery + free-text prompt |
| FR-DS-02/03 | C/P | Gemini scene composite with light, perspective, shadow and light-wrap instructions; offline fallback does matte, harmonisation, light wrap and contact shadow |
| FR-DS-04 | P | Re-prompting via feedback; drag-to-reposition is roadmap |
| FR-DS-05 | C | Optional `outfit` param in the dream-scene prompt |
| FR-DS-06 | C | AI-edited label + provenance; sensitive-location blocklist (`safety.check_scene_prompt`) |
| FR-ADV-01 | C | Declared 18+ gate + vision age estimate; minors block Advance Mode |
| FR-ADV-02 | C | Per-session consent; exactly one person; likeness check against enrolled selfie (vault) |
| FR-ADV-03 | C | Levels subtle / balanced / realistic max; no extreme presets exist |
| FR-ADV-04 | P | Generative prompt enforces torso curvature, light and clothing; SMPL-class body model is roadmap |
| FR-ADV-05 | C | Men / Women / Everyone catalogues, user-chosen |
| FR-ADV-06 | C | Visible "AI-transformed goal image" label burned in; posting without it rejected (422) |
| FR-ADV-07 | C | Side-by-side slider, timeline (today → month 3 → 6 → goal), change map |
| FR-GAP-01..03 | C | `agents/gap.py`: magnitude ranges, confidence, classes A/B/C, evidence-based time ranges |
| FR-GAP-04 | C | Heat-map overlay; print/save as PDF |
| FR-GAP-05 | C | Optional metrics (field-level consent) refine estimates; disclosure shown |
| FR-COA-01 | C | 12-week plan with weekly milestones mapped to gap items |
| FR-COA-02 | C | ICS calendar export with reminders |
| FR-COA-03/04 | C | Weekly check-ins (photo stays in vault), trend chart, adherence, gap closure %, wins, adaptive next action |
| FR-COA-05 | P | Roadmap: Health Connect / HealthKit in native apps |
| FR-COA-06 | C | PAR-Q+ style screening, doctor guidance, gentle plans |
| FR-COA-07 | C | Calorie floors, ≤1% body weight/week, no fasting, pills or steroids (tested) |
| 7.7.3 Marketplace | C | Plan-relevance ranking, Sponsored/Affiliate/Own-brand labels, banned categories, FSSAI check |
| FR-STY-01/02 | C | 3 tone variants, platform-native captions, hashtags, alt-text, aspect presets |
| FR-STY-03 | P | Language parameter supported via LLM; UI language picker is roadmap |
| FR-STY-04 | C | Honesty guard + skill rules; Dream Scenes framed as imagination |
| FR-PUB-01 | C | Prepare → single review screen → confirm; digest-bound signed token |
| FR-PUB-02 | C | Official OAuth (Meta, LinkedIn); tokens stored only in the vault |
| FR-PUB-03 | P | Retry ×3 and status per network; scheduling is roadmap |
| FR-PUB-04 | C | Visible label + provenance on every published variant |
| FR-PRV-01 | C | WebCrypto AES-256-GCM vault, PBKDF2 310k, key only in memory |
| FR-PRV-02 | C | `cloud_ok()` gate on every model call; per-action consent logged and revocable |
| FR-PRV-03 | C | E2E links (key in fragment), expiry, view-once, watermark, revoke |
| FR-PRV-04 | C | Field-level keep-local / allow-cloud toggles |
| FR-PRV-05 | C | Stateless coach APIs, encrypted ephemeral store, 15-min purge, no content logging |
| RAI-01..10 | C | See `.claude/skills/lumina-privacy-rai-review/SKILL.md`; red-teaming and audits are process items |
| NFR Security | P | Non-root read-only containers, CSP, signed tokens, no-new-privileges. Pen test and MASVS are delivery items |
| NFR Accessibility | C | Semantic roles, focus rings, reduced motion, mobile tab bar |
