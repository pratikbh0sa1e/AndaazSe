# Andaaz Se — Progress Tracker

> Updated 2026-12-20 on `dev` with local inference and language checks. See the [progress summary](../docs/progress-tracker.md) and [local measurements](../docs/LOCAL_BENCHMARKS.md).
> Source of truth for architecture: [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md)

## 1. Project Snapshot

**Andaaz Se** converts Hinglish home-cooking videos (e.g., Dadi making *gajar ka halwa*) into structured, beginner-friendly recipes (`recipe.json`, `recipe.html`, and an interactive React UI) while **preserving vague culinary quantities** (`"thoda sa"`, `"andaza se"`, `"chutki bhar"`, `"swad anusar"`) with explicit `Uncertainty` badges instead of inventing gram or milliliter numbers.

### Current status

**Completed** — The full local upload, review and export workflow ran successfully. All 160 backend and 20 frontend tests, lint, type checks and the production build passed.

**Remaining** — Make the sub-60-second runs repeatable, improve noisy Hindi rewrites, measure portion quality, verify GitHub Actions and live cloud providers, and record the demo. See sections 6 and 7.

### Local Setup & Verification Status (This Machine)
| Item | Status | Details |
|---|---|---|
| Repository cloned | Done | `dev` tracks `origin/dev` |
| Prerequisites | Done | `uv`, `python3`, `node`, `npm`, `ffmpeg` available |
| Backend env | Done | Local defaults. Gemini tested with synthetic input. Live AWS credentials unavailable. |
| Backend deps | Done | `uv sync --extra dev --extra local` (CPython 3.11.15, 88 packages installed) |
| Backend checks | Passing | Ruff, mypy and 160 pytest tests passed |
| Frontend deps | Done | `npm install` (346 packages installed) |
| Frontend checks | Passing | ESLint, type checking and 20 Vitest tests passed |
| Frontend build | Passing | Vite production bundle built to `frontend/dist/` |

---

## 2. Architecture & Component Status

### Pipeline Flow
`Video (.mp4/.mov/.mkv/.webm/.wav)`
→ Audio (`16kHz` mono WAV via `ffmpeg` / `imageio-ffmpeg` fallback) → `STTProvider` (`local` faster-whisper | `aws` Transcribe)
→ Frames (scene changes and regular sampling) → `VisionProvider` (`local` stub or Ollama | `gemini` REST | `aws` Bedrock Claude)
→ `AgentProvider` (`local` rules or Ollama | `gemini` REST | `strands` with `BedrockModel` or `GeminiModel`)
→ `repair_uncertainties()` + `Recipe` Pydantic validation
→ `recipe.json` + `recipe.html` → FastAPI → React UI

### Provider Matrix
| Capability | Protocol | Implemented Providers | Env Var(s) | Live Verification |
|---|---|---|---|---|
| `stt` | `STTProvider` | `LocalWhisperSTTProvider` (`local`), `AWSTranscribeProvider` (`aws`) | `STT_PROVIDER` | Local verified; AWS unit-tested only |
| `vision` | `VisionProvider` | `LocalVisionProvider` (`local` stub or Ollama), `GeminiVisionProvider` (`gemini`), `AWSBedrockVisionProvider` (`aws`) | `VISION_PROVIDER` | Local Moondream verified; AWS unit-tested only |
| `storage` | `StorageProvider` | `LocalStorageProvider` (`local`), `S3StorageProvider` (`s3`) | `STORAGE_PROVIDER` | Local verified; S3 unit-tested only |
| `agent` | `AgentProvider` | `LocalAgentProvider` or `OllamaAgentProvider` (`local`), `GeminiAgentProvider` (`gemini`), `StrandsBedrockAgentProvider` (`strands` + `bedrock` or `gemini`) | `AGENT_PROVIDER`, `LLM_PROVIDER` | Local Qwen replay and synthetic Gemini check complete. Live Bedrock verification pending. |

### Backend Modules (`backend/andaaz/`)
- **Core:** `__init__.py`, `config.py` (typed `Settings` + `load_dotenv`), `errors.py` (typed hierarchy + `botocore` mapping), `logging_conf.py` (rotating JSON logs + `stage_listener_context`), `schemas.py` (Pydantic v2 contracts + `repair_uncertainties`), `render.py` (self-contained `recipe.html`), `pipeline.py` (orchestrator), `cli.py` (`uv run andaaz-*` entrypoints).
- **Agent & Grounding:** `agent_strands.py` (isolated `strands-agents==1.70.0` wrapper supporting `BedrockModel` and `GeminiModel`, wired to 3-stage grounded pipeline with full sentence coverage), `agent_stages.py` (normalization, segmentation, ingredients schemas + post-LLM validators).
- **Utilities (`andaaz/utils/`):** `alignment.py` (`build_sentences` + timing validators), `audio.py` (`imageio-ffmpeg` fallback), `correlation.py`, `frames.py`, `quantities.py` (Hinglish/Devanagari extraction, no unit conversion, verbatim grounding guard), `vague.py` (single source of truth for vague terms).
- **API (`andaaz/api/`):** `main.py` (FastAPI routes, upload validation, error mapping, static `frontend/dist` mount), `jobs.py` (SQLite-backed `JobStore`).
- **Providers (`andaaz/providers/`):** `base.py`, `factory.py`, `storage_local.py`, `storage_s3.py`, `stt_local.py`, `stt_aws.py`, `vision_local.py`, `vision_gemini.py`, `vision_aws.py`, `agent_local.py`, `agent_gemini.py`, `agent_ollama.py`, `commands.py`, `ollama.py`.
- **Scripts (`backend/scripts/`):** `run_pipeline.py`, `preflight.py` (`--i-want-aws`), `aws_evidence.py`, `eval_pipeline.py`, `benchmark.py`.
- **Backend tests** cover 160 cases, including local model fallbacks and source access.

### Frontend (`frontend/src/`)
- **State machine & API:** `App.tsx` (`landing` → `processing` → `recipe`), `api.ts` (single fetch/XHR boundary with runtime adapters `adaptRecipe`, `adaptJobStatus`, `adaptHealth`, client-side validation `.mp4/.mov/.mkv/.webm/.wav` `<= 200 MB`), `types.ts`, `lib/formatRecipe.ts`, `lib/utils.ts`.
- **Hooks:** `useJob.ts` (upload progress + `2s` polling, `10m` timeout), `useTheme.ts` (light/dark in `localStorage`), `useRecentRecipes.ts` (client-side history in `localStorage`, hydrated via `GET /api/recipes/{job_id}`).
- **Components:** `AppHeader`, `ProvidersBanner`, `UploadDropzone`, `HowItWorks`, `RecentRecipes`, `StageStepper`, `RecipeView`, `RecipeEditor`, `PrintRecipe`, `IngredientList`, `StepCard`, `UncertaintyBadge`, `CookMode` (counter-readable steps + Screen Wake Lock), `Footer`, plus adapted React Bits `BlurText`, `SpotlightCard`, and lazy-loaded `AmbientBackdrop`.
- **UI Primitives (`components/ui/`):** Tailwind v4 + Radix shadcn/ui (`badge`, `button`, `card`, `dialog`, `popover`, `skeleton`, `tabs`, `toast`, `tooltip`).
- **Design System (`styles.css`, `index.html`):** Warm kitchen light/dark palette (`#FAF7F2` / `#141210`, terracotta `#C2410C` / `#FB923C`, amber uncertainty `--warn-*`), bilingual `Mukta` + `Plus Jakarta Sans` + `JetBrains Mono`, WCAG AA focus rings, `prefers-reduced-motion` support, print styles.
- **Frontend tests** cover 20 cases, including editing, batch scaling and export.

---

## 3. API Contract Status (Observed 2026-12-20)

Checks include local server requests and a full upload via FastAPI TestClient. See the [API contract](../docs/API_CONTRACT.md).

| Route | Status | Notes |
|---|---|---|
| `GET /api/health` | Verified | Returns `{status: "ok", providers: {stt, vision, llm, storage, agent}}` |
| `POST /api/process` | Verified | Multipart `file` (`.mkv/.mov/.mp4/.wav/.webm`, max `200 MB`); returns `{job_id}` + `X-Job-Id` header; `400 InputError` on invalid upload |
| `GET /api/jobs/{job_id}` | Verified | Status `queued\|running\|done\|failed`, stage `queued → frames → stt → vision → agent → done`, `recipe?`, `error?`; `404 NotFoundError` |
| `GET /api/jobs/{job_id}/source` | Verified | Upload cookie required. Byte ranges supported. |
| `POST /api/jobs/{job_id}/cancel` | Implemented | Cancels at a pipeline checkpoint. |
| `GET /api/recipes/{job_id}` | Verified | Validated `Recipe` JSON (includes optional `intro`, `quantity_kind`, `quantity_text`, `source_span`) |
| `GET /api/recipes/{job_id}/html` | Verified | Self-contained printable `recipe.html` |
| `GET /` | Verified | Serves built `frontend/dist` |
| `GET /api/jobs` | Not exposed | Returns `404`; recent recipes tracked in client `localStorage` |

Common error envelope (`400`, `404`, `502`, `500`): `{"error": {"type", "message", "job_id"}}` + `X-Job-Id` header.

---

## 4. Docs Inventory (`docs/`)

| Document | Status | Summary |
|---|---|---|
| `progress-tracker.md` | Updated | Public checklist and verified results |
| `LOCAL_BENCHMARKS.md` | Updated | Local speech, vision and upload results |
| `ARCHITECTURE.md` | Updated | Single source of truth: data flow, component table, provider matrix, API routes, env vars, vague-term policy, 16 ADRs (2026-12-18 to 2026-12-20), frontend overview, known limitations |
| `API_CONTRACT.md` | Verified 2026-12-20 | Observed request/response shapes, headers, error envelope, and missing `GET /api/jobs` note |
| `AWS_SWITCH.md` | Ready for execution | Checklist for Bedrock model access (`ap-south-1` inference profiles), private S3 bucket, least-privilege IAM policy JSON, `.env` setup, `andaaz-preflight --i-want-aws`, staged provider flip (Stage A → Stage B) |
| `DEMO_SCRIPT.md` | Ready | 3-minute demo shot list (`0:00–3:00`): problem, raw clip, upload + `andaaz-tail-logs`, optional AWS evidence, `RecipeView` + `UncertaintyBadge` popover + `CookMode` |
| `UI_RESEARCH.md` | Complete | Problem requirements, cited UX/a11y/typography best practices, component sources & bundle budget (`shadcn/ui`, `React Bits`, `Magic UI`), design direction |
| `screenshots/` | Captured (13 PNGs) | Legacy (`01_upload`, `02_progress`, `03_recipe`) + responsive light/dark E2E (`landing` 1440 light/dark & 390 light, `processing` 1440 light, `recipe` 1440 light/dark & 768/390 light, `recipe-popover` 1440 light, `cookmode` 1440 dark) |

---

## 5. Completed Milestones (Recent Git History)

- **2026-12-20** — `67e3f0f` added optional local rewrites, editing, playback, scaling, print layout, benchmark tools and CI.
- **2026-12-20** — `7284503` improved Hindi extraction, added optional Ollama vision and introduced SQLite persistence and cancellation.

- **2026-12-18 — Core backend, guards & local STT tuning:** Isolated `strands-agents==1.70.0`, two-layer `DraftRecipe` → `repair_uncertainties()` → `Recipe` guard, `imageio-ffmpeg` fallback, explicit `load_dotenv`, in-memory `JobStore` + `stage_listener_context`, ruff (`C901 <= 10`) & `mypy --strict`, Strands retry (up to 3 attempts), `faster-whisper` `small` + `int8` + `vad_filter=True` defaults, rejected clip-specific ASR-repair dicts.
- **2026-12-19 — Whisper revert & Gemini non-AWS path:** Reverted local Whisper to `beam_size=1`, default VAD, `word_timestamps=False` after `sample60.mp4` bake-off; updated default Gemini model to `gemini-3.5-flash-lite`; saved `transcript.txt` with coverage retry; required `null` interpretation when visual evidence is `null`; fixed `StageStepper` jump bug; added `tenacity` retry (4 attempts, 2s–10s backoff) on Gemini 429/5xx.
- **2026-12-20 — AWS-free Strands+Gemini, full frontend polish & 3-stage agent:**
  - `023551b` — Added `GeminiModel` in Strands agent and `GeminiVisionProvider`.
  - `b501e93` — Added `docs/UI_RESEARCH.md`.
  - `47ae07e` — Set up Tailwind v4 design tokens, fonts, and shadcn/ui primitives.
  - `831ca6a` — Added React Bits `BlurText`, `SpotlightCard`, `AmbientBackdrop`, and `THIRD_PARTY_NOTICES.md`.
  - `98f0f8f` — Verified backend API contract, added boundary adapters and real fixtures.
  - `0d01fd2` — Polished landing, processing stepper, recipe view, uncertainty popover, and cook mode.
  - `9e2bf36` — Added 10 responsive light/dark E2E screenshots.
  - `e433e1c` — Updated docs (`ARCHITECTURE.md`, `DEMO_SCRIPT.md`, `README.md`).
  - `cc320c2` — Committed shadcn `@react-bits` registry entry in `components.json`.
  - `8e660b4` — Wired Strands agent to 3-stage grounded pipeline (`agent_stages.py`) with full sentence coverage.

---

## 6. Pending Work, Known Limitations & Risks

### Pending / Not Yet Done
- [ ] **Live AWS verification (`docs/AWS_SWITCH.md`):** Configure AWS credentials, `ANDAAZ_BUCKET` (private, `ap-south-1`), and Bedrock inference-profile IDs (`BEDROCK_LLM_MODEL_ID`, `BEDROCK_VISION_MODEL_ID`), then run:
  - `cd backend && uv run andaaz-preflight --i-want-aws` (verify STS, Bedrock models, Bedrock vision, S3, Transcribe)
  - Stage A: `VISION_PROVIDER=aws`, `LLM_PROVIDER=bedrock`, `AGENT_PROVIDER=strands`
  - Stage B: `STT_PROVIDER=aws`, `STORAGE_PROVIDER=s3`
  - `uv run andaaz-demo-aws` and `uv run andaaz-evidence <job_id>`
- [ ] Verify Gemini on an approved cooking clip. Only synthetic text was checked in the latest run.
- [ ] **Minor note in `docs/UI_RESEARCH.md`:** Line 4 still notes the problem-statement slot was originally a placeholder.
- [ ] **3-minute demo recording:** Shot list ready in `docs/DEMO_SCRIPT.md`; not yet recorded.

### Known Limitations (By Design)
- **Vague quantities are preserved, not resolved:** `"thoda sa"`, `"andaza se"`, etc. remain qualitative unless visual evidence supports a bounded estimate (`confidence <= "medium"`).
- **Local vision** defaults to stub mode. Ollama is optional. Misidentified objects remain a risk.
- **Live AWS path is currently unverified:** All AWS code paths are unit-tested with stubs/fixtures and gated behind `--i-want-aws` / explicit provider env vars.


---

## 7. Local processing progress

### Phase 1 — Local vision via Ollama

- [x] Optional local vision, availability checks, frame resizing, duplicate skipping, source timestamps and provider labels.
- [x] Added Moondream caption parsing, structured output for compatible models, scene sampling and fallback to zero-confidence events.

### Phase 2 — Bounded estimates for vague quantities

- [x] Added utensil and portion cues, time-aligned evidence, verbatim quantities, bounded estimates and optional culinary priors disabled by default.
- [x] Added evaluation checks for utensil cues and bounded ranges.
- [ ] Measure utensil recall and range calibration on more hand-labeled addition events. Caption matches alone cannot establish either metric.

### Phase 3 — Verification and documentation

- [x] Added local speech and visual benchmarks, six text cases, 12 annotated frames and GitHub Actions checks. See [results](../docs/LOCAL_BENCHMARKS.md).
- [x] Verified a full 179-second upload via FastAPI TestClient, including source seeking and HTML export. Tested Gemini with synthetic input.
- [x] Added optional Qwen instructions in English, Hindi or Hinglish with validation and fallback. Added visual ingredient suggestions, editable recipes, batch scaling, source timestamps and printing to PDF.
- [x] Persisted jobs in SQLite and implemented cancellation. Updated README, architecture and API documentation.
- [x] Expanded the multilingual set to 17 examples. All 36 direct translations of 12 simple commands matched their references. Step IDs now preserve alignment. The batched 15-step replay accepted 4 English, 2 Hindi and 0 Hinglish edits. Four partial Hinglish cues kept the original speech visible.
- [ ] Evaluate translation quality on more noisy recordings and check for invented details.
- [ ] Add reference transcripts and measure word error rate. The fastest windowed MLX run still repeated words.
- [x] Profiled the 179-second upload. Concurrent CPU speech and Ollama vision took 126.4 seconds and preserved transcript and ingredient evidence. Sequential processing remains the default.
- [x] Benchmarked optional MPS with batches of eight and beam size two. Processing 12 vision frames took 48.50, 59.45 and 69.31 seconds. Processing 26 frames under memory pressure took 156.95 seconds. Processing eight took 70.70 seconds.
- [x] Checked all five batched transcripts, ingredient names and amounts, spoken steps, timestamps and step cues against each other. The batched decoder kept 1 kg of carrots but lost the tentative milk amount from the CPU run. See [measurements](../docs/LOCAL_BENCHMARKS.md).
- [ ] Reach 60 seconds consistently on repeat uploads and verify quality against additional videos before changing defaults.
- [ ] Verify the workflow on GitHub and run live AWS checks when credentials and a bucket are available.
