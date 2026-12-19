# Andaaz Se progress tracker

Updated 2026-12-20 for `dev` through `67e3f0f`.

**The local upload, review and export workflow works end to end.** The main gaps are processing time, reliability on noisy Hindi speech and verification of portion estimates. The application defaults to faster-whisper Small on CPU, rule-based instructions and stub vision. Ollama editing and frame analysis are optional.

## Completed

- [x] Transcribe Hindi and Hinglish cooking videos, align steps to source timestamps and flag uncertain quantities. Keep spoken quantities alongside any suggested ranges.
- [x] Save job status and results in SQLite, recover the active job after a browser refresh and support cancellation at pipeline checkpoints.
- [x] Sample scene changes, skip near-duplicate frames and analyze images locally with Moondream. Flag possible ingredients based on repeated visual evidence.
- [x] Capture utensil and fill cues, check their timing against the cooking action and label bounded estimates. Optional culinary priors default to off.
- [x] Offer English, Hindi or Hinglish instructions with Qwen via Ollama. Keep original wording when a rewrite fails validation.
- [x] Let users seek the source video, edit and restore recipes in the browser, scale supported exact amounts and use cook mode. Support copy, JSON, original HTML and saving a PDF through the print dialog.
- [x] Add six labeled text cases, twelve annotated frames and reproducible speech and vision benchmarks. Configure [GitHub Actions](../.github/workflows/check.yml) for tests and a frontend build artifact.

## Verification

| Check | Observed result |
|---|---|
| Backend | 93 tests passed. Ruff and mypy passed. |
| Frontend | 20 tests passed. ESLint, TypeScript and the production build passed. |
| Full local upload | A 179-second video took 98.9 seconds with Small, Moondream and Qwen. The recipe had 10 steps, including 4 flagged for review. Source seeking and HTML export worked. |
| Local rewriting | A separate replay accepted 2 of 10 rewrites. The other 8 steps kept their original wording. |
| Local vision | 9 of 12 captions mentioned an expected term. Portion accuracy and utensil recall remain unmeasured. |
| Cloud providers | Gemini passed a synthetic text check. AWS tests used simulated responses. |

See the [benchmark report](LOCAL_BENCHMARKS.md) for hardware, model comparisons and test limitations.

## Remaining work

### Quality and performance

- [ ] **Reduce processing time.** Profile each stage and repeat the full 179-second sample with the same models. The target is 60 seconds or less, currently 38.9 seconds over budget.
- [ ] **Improve instructions on noisy speech.** Review the eight rejected rewrites. Test all three languages against labeled examples and count unsupported ingredients, actions and quantities as well as accepted rewrites.
- [ ] **Validate transcription and portion estimates.** Add reference transcripts and timestamped examples of ingredient additions with known utensils, fill levels and quantities. Measure word error rate, utensil recall and how often the known amount falls inside the suggested range. Check for unsupported exact amounts.

### Integration and release

- [ ] Confirm both jobs in the [Recipe checks workflow](../.github/workflows/check.yml) pass on GitHub and the frontend artifact is available.
- [ ] Verify Gemini on an approved cooking clip. Complete the [AWS preflight and staged demo](AWS_SWITCH.md) once credentials, a private S3 bucket and model access are available.
- [ ] Review the placeholder note in [UI research](UI_RESEARCH.md) and record the [three-minute demo](DEMO_SCRIPT.md).
