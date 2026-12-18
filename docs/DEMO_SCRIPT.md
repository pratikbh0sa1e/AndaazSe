# Andaaz Se — 3-Minute Demo Script (Draft)

1. **0:00 – 0:30 | The Problem (30s)**
   - Show why generic recipe extractors fail on home cooking: they hallucinate exact grams/ml for Dadi's `"thoda sa ghee"` or `"andaza se cheeni"`, losing both authenticity and safety for beginners.

2. **0:30 – 0:50 | Raw Video & Vague Quote (20s)**
   - Play a 10–15s clip of Dadi cooking gajar ka halwa in Hinglish.
   - Highlight the exact Hinglish line containing vague quantities and sensory cues (e.g., `"jab tak gajar gehre laal na ho jaye"`).

3. **0:50 – 1:30 | Terminal Run & Structured Logs (40s)**
   - Run `uv run andaaz-pipeline --video data/sample.mp4 --out out/demo` (or `[PLACEHOLDER: uv run andaaz-demo-aws]`).
   - Run `uv run andaaz-tail-logs` to show `job_id` correlation across `stt`, `frames`, `vision`, `agent`, and `recipe` stages with provider metadata.

4. **1:30 – 2:10 | AWS Console Evidence (40s — PLACEHOLDER)**
   - `[PLACEHOLDER: S3 bucket jobs/<job_id>/audio.wav, frames/, recipe.json]`
   - `[PLACEHOLDER: Amazon Transcribe job status & Hinglish transcript]`
   - `[PLACEHOLDER: Amazon Bedrock / Strands invocation & token usage]`

5. **2:10 – 2:50 | Hero Visual: `recipe.html` (40s)**
   - Open `out/<job_id>/recipe.html` in the browser.
   - Point out the **Providers banner**, **uncertainty badges** (`~ thoda (low)` / `(medium)`), **sensory cues** pills, and collapsible **Original speech (Dadi)** quotes.

6. **2:50 – 3:00 | Why Preserving Vagueness Matters & What's Next (10s)**
   - Summarize: Andaaz Se respects culinary intuition while giving beginners honest confidence signals and sensory checkpoints.
