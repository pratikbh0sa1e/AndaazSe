# Andaaz Se — Architecture

> Single source of truth for the system design. Update this document in the same commit as any change to pipeline stages, providers, modules, API routes, env vars, or architectural decisions.

## Overview

**Andaaz Se** converts Hinglish home-cooking videos (e.g., Dadi making *gajar ka halwa*) into structured, beginner-friendly recipes (`recipe.json`, `recipe.html`, and an interactive React UI) while **preserving vague culinary quantities** (`"thoda sa"`, `"andaza se"`, `"chutki bhar"`) with explicit `Uncertainty` badges instead of inventing gram or milliliter numbers.

## Data-flow diagram

```
  Video (.mp4/.mov/.mkv/.webm)
     │
     ├──► Audio (16kHz mono WAV, ffmpeg) ──► STTProvider (local: Whisper | aws: Transcribe) ──┐
     │                                                                                         ▼
     └──► Frames (1/8s, <=1024px JPEG)   ──► VisionProvider (local: stub/Ollama | aws: Bedrock | gemini) ──► AgentProvider
                                                                                               │
                                                                                               ▼
                                                                               repair_uncertainties() + Recipe
                                                                                               │
                                                                                               ▼
                                                                         recipe.json + recipe.html ──► FastAPI ──► React UI
```

## Components

| Component | File | Responsibility |
|---|---|---|
| Package root | `andaaz/__init__.py` | Package version metadata |
| Configuration | `andaaz/config.py` | Typed `Settings`, `.env` loading into `os.environ`, and startup credential check |
| Error hierarchy | `andaaz/errors.py` | Typed `AndaazError`, `ConfigError`, `InputError`, `NotFoundError`, `ProviderError`, `botocore` mapping |
| Structured logging | `andaaz/logging_conf.py` | Rotating JSON logs (`ts`, `job_id`, `stage`, `provider`, `duration_ms`), `log_stage`, `configure_logging` |
| Data contracts | `andaaz/schemas.py` | Pydantic v2 models (`Word`, `Segment`, `VisualEvent`, `Uncertainty`, `Recipe`) and `repair_uncertainties` |
| Word alignment | `andaaz/utils/alignment.py` | Word-level sentence splitting (`build_sentences`) and step-timing validators |
| Quantity parsing | `andaaz/utils/quantities.py` | Hinglish/Devanagari quantity extraction (no unit conversion) and verbatim grounding guard |
| HTML renderer | `andaaz/render.py` | Self-contained `recipe.html` generator with uncertainty badges and providers banner |
| Strands wrapper | `andaaz/agent_strands.py` | Isolated `strands-agents` + `BedrockModel` integration with transcript/visual/uncertainty tools |
| LLM stage contracts | `andaaz/agent_stages.py` | 3-stage extraction schemas (normalization, segmentation, ingredients) and post-LLM validators |
| Recipe review | `andaaz/review.py` | Checks step timing, word confidence and unmatched amounts after synthesis, before export |
| Pipeline | `andaaz/pipeline.py` | Table-of-contents orchestrator (`sample_frames`, `transcribe`, `describe_frames`, `build_recipe`, `write_outputs`) |
| API server | `andaaz/api/main.py` | FastAPI endpoints, upload validation, error mapping, and optional static UI mount |
| API job store | `andaaz/api/jobs.py` | SQLite-backed `JobStore` tracking job status, stage, recipe, and error |
| API rate limiter | `andaaz/api/limits.py` | Thread-safe sliding-window per-IP rate limiter for public uploads |
| React UI | `frontend/src/App.tsx` | React 18 + Vite + TypeScript SPA polling `/api/jobs/{id}` and rendering recipes |
| CLI entrypoints | `andaaz/cli.py` | Cross-platform `uv run andaaz-*` commands (`check`, `lint`, `test`, `serve`, `pipeline`, `tail-logs`) |
| Provider protocols | `andaaz/providers/base.py` | `StorageProvider`, `STTProvider`, `VisionProvider`, `AgentProvider` Protocols |
| Provider factory | `andaaz/providers/factory.py` | Env-driven selector for `local` vs `aws`/`s3`/`strands` implementations |
| S3 storage | `andaaz/providers/storage_s3.py` | Private S3 artifact uploads with `tenacity` retries |
| Local storage | `andaaz/providers/storage_local.py` | Local filesystem artifact storage under `DATA_DIR/storage` |
| AWS Transcribe STT | `andaaz/providers/stt_aws.py` | Amazon Transcribe (`hi`/`multi`/`auto`) and word-to-segment grouping |
| Local Whisper STT | `andaaz/providers/stt_local.py` | Cached `faster-whisper` model with optional per-job batch decoding and an unbatched CPU retry on MPS failure |
| Bedrock vision | `andaaz/providers/vision_aws.py` | Concurrent Bedrock `converse` frame analysis with per-frame error isolation |
| Gemini vision | `andaaz/providers/vision_gemini.py` | Concurrent Gemini REST frame analysis with `tenacity` retries and per-frame isolation |
| Local command translation | `andaaz/providers/commands.py` | Matches entire single-ingredient commands and translates them into English, Hindi or Hinglish while copying measurements verbatim |
| Local instruction editor | `andaaz/providers/agent_ollama.py` | Applies direct translations first and sends other eligible steps to Ollama in batches of eight. Matches responses by step ID and checks quantities, qualifiers, known ingredients, language and action order. A rejected action-only edit can retain the full quote with a short local cue. |
| Local inference transport | `andaaz/providers/ollama.py` | Loopback HTTP client shared by text and vision. |
| Local vision | `andaaz/providers/vision_local.py` | Optional frame limit with preference for spoken additions, 512 px maximum edge, histogram filtering and zero-confidence stub fallback |
| Local rule agent | `andaaz/providers/agent_local.py` | Deterministic pause grouping, sensory cue extraction, and vague-term preservation |
| Gemini agent | `andaaz/providers/agent_gemini.py` | Non-AWS Google Gemini REST synthesizer using `x-goog-api-key` header and JSON mode |

### Where do I look?

| Task | File(s) |
|---|---|
| Change vague Hinglish/Devanagari matching | `backend/andaaz/utils/vague.py`, `backend/tests/test_vague.py` |
| Change `Recipe` schema or repair guard | `backend/andaaz/schemas.py`, `backend/tests/test_schemas.py`, `backend/tests/test_repair.py` |
| Add/edit a pipeline stage | `backend/andaaz/pipeline.py`, `docs/ARCHITECTURE.md` |
| Add/switch a provider | `backend/andaaz/providers/base.py`, `backend/andaaz/providers/factory.py` |
| Modify HTTP routes or upload limits | `backend/andaaz/api/main.py`, `backend/andaaz/api/jobs.py`, `backend/tests/test_api.py` |
| Edit React UI components | `frontend/src/components/*.tsx`, `frontend/src/hooks/useJob.ts` |

## Providers and stores

```python
# Provider switch (~10 lines in andaaz/providers/factory.py)
storage = S3StorageProvider(...) if cfg.storage_provider == "s3" else LocalStorageProvider(...)
stt     = AWSTranscribeProvider(...) if cfg.stt_provider == "aws" else LocalWhisperSTTProvider(...)
vision  = get_vision_provider(cfg)  # local, Gemini or Bedrock
agent   = get_agent_provider(cfg)   # rules, Ollama, Gemini or Strands
```

| Capability | Protocol | Local implementation | AWS implementation | Selecting env var(s) |
|---|---|---|---|---|
| `stt` | `STTProvider` | `LocalWhisperSTTProvider` (`local`) | `AWSTranscribeProvider` (`aws`) | `STT_PROVIDER` |
| `vision` | `VisionProvider` | `LocalVisionProvider` (`local`) / `GeminiVisionProvider` (`gemini`) | `AWSBedrockVisionProvider` (`aws`) | `VISION_PROVIDER` |
| `storage` | `StorageProvider` | `LocalStorageProvider` (`local`) | `S3StorageProvider` (`s3`) | `STORAGE_PROVIDER` |
| `agent` | `AgentProvider` | `LocalAgentProvider` or `OllamaAgentProvider` (`local`) / `GeminiAgentProvider` (`gemini`) | `StrandsBedrockAgentProvider` (`strands` + `bedrock` or `gemini`) | `AGENT_PROVIDER`, `LLM_PROVIDER` |

## API routes

| Method & Path | Purpose |
|---|---|
| `GET /api/health` | Returns `{"status": "ok", "providers": {...}}` |
| `POST /api/process` | Validates multipart upload (`.mp4/.mov/.mkv/.webm/.wav`), queues background job, returns `{job_id}` |
| `GET /api/jobs/{job_id}/source` | Streams original uploaded media for timestamp navigation. Supports HTTP ranges. |
| `POST /api/jobs/{job_id}/cancel` | Marks an active job failed with stage `cancelled`. Stops cooperatively at a checkpoint. |
| `GET /api/jobs/{job_id}` | Returns `{job_id, status, stage, recipe?, error?}` (`queued\|running\|done\|failed`) |
| `GET /api/recipes/{job_id}` | Returns validated `Recipe` JSON |
| `GET /api/recipes/{job_id}/html` | Returns self-contained `recipe.html` |
| `GET /` | Serves `frontend/dist` when built |

## Env var reference

All variables defined in `backend/.env.example`:

- `STT_PROVIDER`, `VISION_PROVIDER`, `LLM_PROVIDER`, `STORAGE_PROVIDER`, `AGENT_PROVIDER`, `ALLOW_FALLBACK`
- `GEMINI_API_KEY`, `GEMINI_MODEL`, `GROQ_API_KEY`, `GROQ_MODEL`
- `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION`, `AWS_REGION`, `ANDAAZ_BUCKET`
- `BEDROCK_LLM_MODEL_ID`, `BEDROCK_VISION_MODEL_ID`
- `TRANSCRIBE_MODE`, `TRANSCRIBE_LANGUAGE_OPTIONS`
- `LOCAL_AGENT_MODE`, `LOCAL_AGENT_MODEL`, `RECIPE_LANGUAGE`
- `LOCAL_VISION_MODE`, `LOCAL_VISION_MODEL`, `LOCAL_VISION_FRAME_BUDGET`, `LOCAL_PARALLEL_INFERENCE`, `CULINARY_PRIORS_ENABLED`
- `WHISPER_LANGUAGE`, `WHISPER_WORD_TIMESTAMPS`, `WHISPER_MODEL`, `WHISPER_DEVICE`, `WHISPER_BATCH_SIZE`, `WHISPER_BEAM_SIZE`, `DATA_DIR`, `OUT_DIR`
- `LOG_LEVEL`, `LOG_FILE`, `LOG_MAX_BYTES`, `LOG_BACKUP_COUNT`
- `VISION_MAX_WORKERS`, `FRAME_INTERVAL_S`, `MAX_FRAMES`, `MAX_UPLOAD_MB`, `MAX_VIDEO_SECONDS`, `MAX_CONCURRENT_JOBS`, `RATE_LIMIT_ENABLED`, `UPLOAD_RATE_LIMIT_PER_MIN`

## Local review and playback

FFmpeg selects the first frame, scene changes after half an interval and regular samples up to the frame cap. The pipeline reads the selected frames’ presentation timestamps from FFmpeg. Moondream captions are parsed for known labels. Other vision models can supply structured fill cues. Two distinct frame times are required for a visual-only ingredient suggestion, which is always flagged and unmeasured.

The web client saves a reviewed copy per job and generation time in browser storage. Edits never replace the server recipe. Scaling derives a presentation copy from the base batch. Original video access requires a per-upload HttpOnly cookie valid for 30 days. SQLite stores its digest separately from job metadata. This deployment has no user authentication. Restrict access to trusted users.

## Vague-term policy

A local ingredient keeps its spoken quantity. The review pass can add a step interpretation for a single vague addition with timestamped visual evidence. A vessel and a visible fill cue must agree. Fill bands are heuristic fractions, with medium confidence at most. The opt-in carrot halwa prior gives a low-confidence ghee ratio when there is no visual evidence. It is a recipe heuristic, not a measured quantity.

In evaluation gold files, `utensil_cues` accepts entries like `{"timestamp":32.0,"utensil":"spoon"}`. Recall measures timestamped utensil mentions in step evidence. Empty annotations are unscored. Bounded range violations measure policy adherence, not statistical calibration.

1. `andaaz/utils/vague.py` (`find_vague_terms`) is the single source of truth for Hinglish, English, and Devanagari vague phrases (`thoda`, `andaza`, `kuch`, `chutki`, `as needed`, `jitna chahiye`, `swad anusar`, `aankh se dekh ke`).
2. `qty` always keeps Dadi's original wording; gram/ml values are forbidden unless supported by visual `evidence` in `Uncertainty.interpretation` with `confidence <= "medium"`.
3. Two-layer guard: `repair_uncertainties()` fills any uncovered vague term with `Uncertainty(confidence="low")` and logs `uncertainty_autorepaired`, then `Recipe` model validation rejects any missing coverage.

## Decisions

| Date | Decision | Reason | Alternatives rejected |
|---|---|---|---|
| 2026-12-18 | Isolate `strands-agents==1.70.0` in `agent_strands.py` | Prevents SDK API churn from leaking across pipeline/tests | Importing `strands` in `pipeline.py` and `factory.py` directly |
| 2026-12-18 | Two-layer `DraftRecipe` -> `repair_uncertainties()` -> `Recipe` guard | LLM structured output should never crash a live demo on a missed `Uncertainty` | Validating `Recipe` directly inside Strands structured output |
| 2026-12-18 | Use `imageio-ffmpeg` fallback in `utils/audio.py` | Works out of the box on Windows without requiring global `ffmpeg` install | Requiring manual system `ffmpeg` PATH setup |
| 2026-12-18 | Explicit `load_dotenv(..., override=False)` in `config.py` | `pydantic-settings` alone does not populate `os.environ` for `boto3` | Relying solely on shell exports or `pydantic-settings` |
| 2026-12-18 | In-memory `JobStore` + `stage_listener_context` in `logging_conf.py` | Live progress updates from pipeline stages without coupling pipeline to FastAPI | Polling log files from HTTP handlers |
| 2026-12-18 | Vite `/api` proxy in dev + FastAPI static `frontend/dist` in `andaaz-serve` | Zero-CORS dev workflow and single-command local full-stack run | Configuring permissive wildcard CORS headers |
| 2026-12-18 | Enforce ruff `C901 <= 10`, `ARG`, `SIM` and `mypy --strict` on core modules | Keep pipeline/API small, readable, and free of drift | Unchecked helper growth and untyped boundaries |
| 2026-12-18 | Part 9C: Retry Strands structured output up to 3 attempts on `ValidationError` | Recovers from occasional malformed LLM output with corrective prompt | Failing immediately on the first invalid schema response |
| 2026-12-18 | Keep `faster-whisper` `small` as local STT default | Bake-off on 30s slice: `tiny` hallucinated (`19.74s`/`0.66x`), `base` mixed Urdu+Roman (`4.42s`/`0.15x`), `small` gave cleanest Hindi/Hinglish (`29.13s`–`88.10s`); `beam=5` also beat `beam=1` on `33–41s` (`10.09s` vs `54.88s` loop) | Switching default to `tiny` or `base` |
| 2026-12-18 | Use `compute_type="int8"` and `vad_filter=True` on CPU | Avoids `ctranslate2` `float32` fallback; `117–148s` test showed VAD (`61.88s` tuned vs `87.41s` off) saves time while preserving real speech when tuned | Leaving default `float32` CPU compute or disabling VAD globally |
| 2026-12-18 | Reject clip-specific ASR-repair dictionaries | Hardcoding garbled tokens (e.g. `तोरे से`, `लगबबक`) overfits one video and hides STT errors; canonical `qty` + fuzzy match flagged `evidence="transcript may be garbled"` stays honest | Adding per-clip typo entries to `vague.py` / `agent_local.py` |
| 2026-12-18 | Defer Part 9B (SQLite `JobStore`) until after AWS switch | In-memory thread-safe `JobStore` is sufficient for single-process local/demo runs while AWS integration takes priority | Blocking demo/AWS switch on SQLite persistence migration |
| 2026-12-19 | Part 10F: Set `beam_size=5`, tuned `vad_parameters` (`threshold=0.3`, `min_silence_duration_ms=300`, `speech_pad_ms=400`), `word_timestamps=True`, `initial_prompt` off | On `33–41s`, `beam=5` avoided the `beam=1` hallucination loop (`10.09s` vs `54.88s`); tuned VAD kept speed (`61.88s` vs `87.41s`) without dropping speech | `beam_size=1` greedy decode, disabling VAD, or forcing `initial_prompt` by default |
| 2026-12-19 | Revert local Whisper to `beam_size=1`, default VAD, `word_timestamps=False` (supersedes 10F on `stt_local.py`) | On full `sample60.mp4`, `OLD` covered all 16 clean segments to `60.34s` in `122.5s`; `NEW` (`beam=5`, tuned VAD, `word_timestamps=True`) dropped `21.6–30.4s` and collapsed into gibberish after `30.4s` (`170.6s`) | Keeping `beam=5` + `word_timestamps=True` on CPU `int8` |
| 2026-12-19 | Add `GeminiAgentProvider` (`httpx` REST + `x-goog-api-key` header) | Enables non-AWS LLM recipe synthesis with zero new SDK deps while keeping AWS gate intact | Adding `google-genai` SDK dependency or passing API key in query string |
| 2026-12-20 | Support Strands `GeminiModel` + `GeminiVisionProvider` (`AGENT_PROVIDER=strands`, `LLM_PROVIDER=gemini`, `VISION_PROVIDER=gemini`) | Allows full Strands Agents SDK (tools + structured output) + real frame vision without AWS credentials | Requiring AWS Bedrock to demonstrate Strands Agents SDK |

## Frontend

- **Structure (`frontend/src/`):**
  - `App.tsx`: Top-level state machine (`landing` → `processing` → `recipe`), lazy-loads `AmbientBackdrop` and `BlurText`.
  - `api.ts` & `hooks/useJob.ts`: Single fetch/XHR boundary with runtime response adapters (`adaptRecipe`, `adaptJobStatus`, `adaptHealth`), upload progress, client-side file validation (`.mp4/.mov/.mkv/.webm/.wav`, `<= 200 MB`), and `2s` polling with five automatic retries for failed checks and a slower 10-second interval after ten minutes.
  - `hooks/useTheme.ts` & `hooks/useRecentRecipes.ts`: Safe `localStorage`-backed light/dark theme toggle and client-side recent recipes history (since backend has no `GET /api/jobs` list route).
  - `components/ui/`: Tailwind v4 + Radix shadcn/ui primitives (`button`, `card`, `badge`, `tabs`, `dialog`, `popover`, `tooltip`, `skeleton`, `toast`).
  - `components/`: `AppHeader`, `ProvidersBanner`, `UploadDropzone`, `HowItWorks`, `RecentRecipes`, `StageStepper`, `RecipeView`, `IngredientList`, `StepCard`, `UncertaintyBadge`, `CookMode`, `Footer`.
- **Design System (`frontend/src/styles.css` & `index.html`):** Warm kitchen CSS variable palette (light `#FAF7F2` / dark `#141210`, terracotta `#C2410C` / `#FB923C`, amber uncertainty `--warn-*`), bilingual `Mukta` (Devanagari + Latin) + `Plus Jakarta Sans` + `JetBrains Mono`, WCAG AA focus rings, `@media (prefers-reduced-motion: reduce)`, and print styles.
- **Third-Party Animated Components:** React Bits `BlurText` and `SpotlightCard` (`MIT + Commons Clause`), adapted for strict TypeScript and `prefers-reduced-motion`, documented in `THIRD_PARTY_NOTICES.md`.

## Known limitations

- **Vagueness is preserved, not resolved:** Quantities like `"thoda sa"` remain qualitative unless visual evidence provides a bounded estimate.
- **Local vision** defaults to a zero-confidence stub. Ollama needs an installed image-capable model. A failed request falls back to the stub for the entire job. Review the final provider label.
- **Recipe quality** depends on speech clarity. Review warnings identify low-confidence steps, implausible timings and unmatched quantities. A completed job can still omit ingredients or contain transcription errors.
- **AWS path unverified live:** All AWS code paths are unit-tested with stubs/fixtures and await live AWS verification behind `--i-want-aws`.
