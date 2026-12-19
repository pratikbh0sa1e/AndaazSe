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
   - Open `http://localhost:8000`, point at **ProvidersBanner** (`stt: local`, `vision: gemini`, `llm: gemini`, `agent: strands`), drop the clip into **UploadDropzone**, and watch **StageStepper** (`Preparing frames` → `Transcribing speech` → `Analysing frames` → `Writing recipe`) with live elapsed timer.
   - Terminal 2 (`backend/`):
     ```powershell
     uv run andaaz-tail-logs
     ```
     Point to `job_id`, `stage`, `provider`, and token counts matching the UI footer.

4. **1:30 – 2:10 | AWS Console Evidence (40s — optional/when AWS enabled)**
   - **Amazon S3 / Transcribe / Bedrock tabs** (or `uv run andaaz-evidence <job_id>` when AWS providers are active).

5. **2:10 – 2:50 | Recipe with Uncertainty Badges & Cook Mode (40s)**
   - On the rendered **RecipeView**:
     - Point at **ProvidersBanner** and the summary pill (`"X steps · Y estimates Dadi left to your judgement"`).
     - Click a yellow **Dadi's estimate** badge to open the **UncertaintyBadge** popover (`term`, `Possible interpretation`, `Evidence`, `confidence`).
     - Toggle **Show Dadi's original words** and expand **Original spoken quote (Dadi)** + **Cue** pills.
     - Click **Cook Mode** to show full-screen counter-readable steps + Wake Lock badge, then point at **Footer** `Job ID` matching the terminal log.

6. **2:50 – 3:00 | Why Preserving Vagueness Matters & What's Next (10s)**
   - Recap: Andaaz Se preserves Dadi's culinary intuition while giving beginners honest confidence signals and sensory checkpoints.
