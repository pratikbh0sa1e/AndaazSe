# Andaaz Se — 3-Minute Demo Shot List

1. **0:00 – 0:30 | The Problem (30s)**
   - Show why generic recipe extractors fail on Indian home cooking: they hallucinate exact grams/ml for Dadi's `"thoda sa ghee"` or `"andaza se cheeni"`, destroying authenticity and misleading beginners.

2. **0:30 – 0:50 | Raw Clip & Vague Quote (20s)**
   - Play 10–15s of Dadi cooking *gajar ka halwa* in Hinglish.
   - Call out the exact Hinglish line with a vague quantity and sensory cue (e.g. `"jab tak gajar gehre laal na ho jaye"`).

3. **0:50 – 1:30 | UI Upload & Structured Logs (40s)**
   - Terminal 1 (`backend/`):
     ```powershell
     uv run andaaz-serve
     ```
   - Open `http://localhost:8000` (or `http://localhost:5173` during `npm run dev`), drop the clip into **UploadDropzone**, and watch **StageStepper** (`Transcribing` -> `Analysing frames` -> `Writing recipe`).
   - Terminal 2 (`backend/`):
     ```powershell
     uv run andaaz-tail-logs
     ```
     Point to `job_id`, `stage`, `provider`, and Bedrock `input_tokens`/`output_tokens`.
   - Evidence command:
     ```powershell
     uv run andaaz-evidence <job_id>
     ```

4. **1:30 – 2:10 | AWS Console Evidence (40s — PLACEHOLDER until AWS switch)**
   - **Amazon S3 tab:** `s3://<ANDAAZ_BUCKET>/jobs/<job_id>/` showing private `audio.wav`, `frames/0001.jpg...`, and `recipe.json` (`Block all public access: On`).
   - **Amazon Transcribe tab:** job `andaaz-<job_id>` (`COMPLETED`, `LanguageCode: hi-IN`).
   - **Amazon Bedrock tab:** Model invocation / CloudWatch metrics for `<verified BEDROCK_VISION_MODEL_ID>` and `<verified BEDROCK_LLM_MODEL_ID>` via Strands Agents SDK.

5. **2:10 – 2:50 | Recipe with Uncertainty Badges (40s)**
   - On the rendered **RecipeView** (and `recipe.html`):
     - Point at **ProvidersBanner** (`stt`, `vision`, `llm`, `storage`, `agent`).
     - Point at yellow **Dadi's estimate** badges (`~ "thoda"`, `interpretation`, `evidence`, `confidence`).
     - Expand `<details>` **Original spoken quote (Dadi)** and highlight **Cue** pills.

6. **2:50 – 3:00 | Why Preserving Vagueness Matters & What's Next (10s)**
   - Recap: Andaaz Se preserves Dadi's culinary intuition while giving beginners honest confidence signals and sensory checkpoints.
