# Andaaz Se progress tracker

Updated 2026-12-20 for `dev` with local inference and language checks.

**The local upload, review and export workflow works end to end.** The main gaps are processing time, reliability on noisy Hindi speech and verification of portion estimates. The application defaults to faster-whisper Small on CPU, rule-based instructions and stub vision. Ollama editing and frame analysis are optional.

## Completed

- [x] Transcribe Hindi and Hinglish cooking videos, align steps to source timestamps and flag uncertain quantities. Keep spoken quantities alongside any suggested ranges.
- [x] Save job status and results in SQLite, recover the active job after a browser refresh and support cancellation at pipeline checkpoints.
- [x] Sample scene changes, skip near-duplicate frames and analyze images locally with Moondream. Flag possible ingredients based on repeated visual evidence.
- [x] Capture utensil and fill cues, check their timing against the cooking action and label bounded estimates. Optional culinary priors default to off.
- [x] Offer English, Hindi or Hinglish instructions with Qwen via Ollama. Keep original wording when a rewrite fails validation.
- [x] Let users seek the source video, edit and restore recipes in the browser, scale supported exact amounts and use cook mode. Support copy, JSON, original HTML and saving a PDF through the print dialog.
- [x] Add six labeled text cases, twelve annotated frames and reproducible speech and vision benchmarks. Configure [GitHub Actions](../.github/workflows/check.yml) for tests and a frontend build artifact.
- [x] Added optional batched Whisper decoding, a local vision frame limit, 17 multilingual examples and validated step IDs. CPU speech and unrestricted local frame selection remain the defaults.

## Verification

| Check | Observed result |
|---|---|
| Backend | 160 tests passed. Ruff and mypy passed. |
| Frontend | 20 tests passed. ESLint, TypeScript and the production build passed. |
| Full local upload | The 179-second clip took 98.9 seconds on the CPU baseline. Batched MPS with 12 vision frames took 48.50, 59.45 and 69.31 seconds. With 26 frames it took 156.95 seconds under memory pressure. With 8 it took 70.70 seconds. Source seeking and HTML export worked. |
| Local rewriting | All 36 direct translations passed on 12 simple test cases. On the 15-step batched transcript the model produced 4 accepted English, 2 Hindi and 0 Hinglish outputs. The fallback added 4 Hinglish action cues alongside the source text. |
| Local vision | 9 of 12 captions mentioned an expected term. Portion accuracy and utensil recall remain unmeasured. |
| Cloud providers | Gemini passed a synthetic text check. AWS tests used simulated responses. |

See the [benchmark report](LOCAL_BENCHMARKS.md) for hardware, model comparisons and test limitations.

## Remaining work

### Quality and performance

- [ ] **Reduce processing time.** Two of three 12-frame uploads reached 60 seconds. Verify consistency across devices and recordings. Check for missed measurements before changing defaults.
- [ ] **Improve instructions on noisy speech.** Improve Roman Hindi output and measure translation quality and unsupported details across different videos.
- [ ] **Validate transcription and portion estimates.** Add reference transcripts and timestamped examples of ingredient additions with known utensils, fill levels and quantities. Measure word error rate, utensil recall and how often the known amount falls inside the suggested range. Check for unsupported exact amounts.

### Integration and release

- [ ] Confirm both jobs in the [Recipe checks workflow](../.github/workflows/check.yml) pass on GitHub and the frontend artifact is available.
- [ ] Verify Gemini on an approved cooking clip. Complete the [AWS preflight and staged demo](AWS_SWITCH.md) once credentials, a private S3 bucket and model access are available.
- [ ] Review the placeholder note in [UI research](UI_RESEARCH.md) and record the [three-minute demo](DEMO_SCRIPT.md).
