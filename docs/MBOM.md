# Model bill of materials (MBOM)

Every skill is listed with licence and commercial-use status. The router hard-excludes any manifest with
`commercial_use: false` (tested in `tests/test_router.py`).

| Skill / agent | Model / technique | Provider | Licence | Commercial use | Tier |
|---|---|---|---|---|---|
| lowlight-retinex, tone-hdr, color-auto-wb, color-vibrance-grade, denoise-nlm, sharpen-deblur, superres-lanczos, geometry-straighten, smart-crop-thirds, subject-pop, portrait-retouch-fs, background-bokeh, restoration-classic, classic-dream-composite | Classical CV pipelines (CLAHE, bilateral, NLM, GrabCut, Hough, Lanczos) | OpenCV 4.x | Apache-2.0 | Yes | Device |
| Face detection (identity proxy, region masks) | Haar cascade frontal face | OpenCV 4.x | Apache-2.0 (data: Intel BSD-3) | Yes | Device |
| gen-relight, gen-pose-refine, gen-object-removal, gen-sky-replace, gen-dream-scene, gen-colorize, gen-expression, gen-outpaint, gen-persona-transform | `gemini-2.5-flash-image` (configurable) | Google Gemini API | Gemini API Terms (paid tier: not used for training) | Yes | Cloud (opt-in) |
| Detector, Safety, Likeness, Critic notes, Gap observations, Feedback, Story | `claude-sonnet-5-5` / `claude-haiku-5-5` (configurable) | Anthropic API | Anthropic Commercial Terms | Yes | Cloud (opt-in) |
| Coach and Story agents | Claude Agent SDK + project skills | Anthropic | Anthropic Commercial Terms / SDK licence | Yes | Cloud (opt-in) |

## Recommended production upgrades (licence check required before enabling)
| Capability | Candidate | Licence note |
|---|---|---|
| Restoration | NAFNet (MIT) / Restormer (MIT-like academic, verify) | NAFNet MIT: OK |
| Super-resolution | Real-ESRGAN (BSD-3) | OK |
| Segmentation | SAM 2 (Apache-2.0) | OK |
| Face embedding (identity) | ArcFace-class | Many InsightFace weights are **non-commercial**; use a commercially licensed model |
| Face restoration | GFPGAN / CodeFormer | CodeFormer is **non-commercial (S-Lab)**; GFPGAN Apache-2.0 but check its face model deps |
| Relighting | IC-Light | Check model licence of the base checkpoint |
