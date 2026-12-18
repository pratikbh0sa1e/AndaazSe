# Andaaz Se

**Andaaz Se** transcribes a grandmother's (Dadi's) Hinglish cooking video, optionally analyzes sampled video frames, and outputs a beginner-friendly recipe (`recipe.json` + `recipe.html`) that **preserves vague quantities** (`"thoda sa"`, `"andaza se"`, `"chutki bhar"`) with flagged uncertainty instead of inventing gram or milliliter numbers.

## Architecture

```
  Video (.mp4)
     ├──► Audio (16kHz WAV, ffmpeg) ──► STTProvider (local: faster-whisper | aws: Transcribe)
     │                                        │
     └──► Frames (1/8s, <=1024px)  ──► VisionProvider (local: stub | aws: Bedrock Claude)
                                              │
                                              ▼
                                      AgentProvider (local: rule-based | strands: Bedrock)
                                              │
                                              ▼
                                    repair_uncertainties() + Recipe validator
                                              │
                                              ▼
                                   recipe.json  +  recipe.html (self-contained)
```

## Run Locally (Windows PowerShell)

```powershell
# 1. Install dependencies (including local faster-whisper)
uv sync --extra dev --extra local

# 2. Copy env template (defaults to local providers)
Copy-Item .env.example .env

# 3. Run tests and linter
uv run --no-sync pytest -q
uv run --no-sync ruff check .

# 4. Run the local pipeline on your video
uv run --no-sync andaaz-pipeline --video data/sample.mp4 --out out/local-demo

# 5. Tail structured JSON logs
uv run --no-sync andaaz-tail-logs
```

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `STT_PROVIDER` | `local` | `local` (faster-whisper) or `aws` (Amazon Transcribe) |
| `VISION_PROVIDER` | `local` | `local` (honest stub) or `aws` (Bedrock Claude) |
| `LLM_PROVIDER` | `local` | `local` or `bedrock` |
| `STORAGE_PROVIDER` | `local` | `local` (`DATA_DIR/storage`) or `s3` |
| `AGENT_PROVIDER` | `local` | `local` (rule-based) or `strands` (Strands Agents SDK) |
| `ALLOW_FALLBACK` | `false` | Fall back to `local` on AWS `ProviderError` |
| `AWS_REGION` | `ap-south-1` | AWS region for STS, S3, Transcribe, Bedrock |
| `ANDAAZ_BUCKET` | `""` | Private S3 bucket name (required when using S3/Transcribe) |
| `BEDROCK_LLM_MODEL_ID` | `""` | Verified Bedrock inference-profile/model ID |
| `BEDROCK_VISION_MODEL_ID` | `""` | Verified Bedrock vision inference-profile/model ID |
| `TRANSCRIBE_MODE` | `hi` | `hi` (`hi-IN`), `multi`, or `auto` |
| `WHISPER_MODEL` | `small` | Local faster-whisper model (`small`, `large-v3` on GPU) |
| `WHISPER_DEVICE` | `cpu` | `cpu` or `cuda` |
| `LOG_LEVEL` | `INFO` | Logging level |
| `LOG_FILE` | `./logs/andaaz.log` | Rotating JSON log file (5MB x 3) |
| `FRAME_INTERVAL_S` | `8` | Seconds between sampled frames |
| `MAX_FRAMES` | `40` | Maximum frames sampled per video |

## Known Limitations

- **Vague quantities are preserved by design:** Terms like `"thoda sa"` or `"andaza se"` are never converted into invented gram/ml values. When visual analysis is unavailable (`VISION_PROVIDER=local`), `recipe.html` explicitly displays `no visual analysis (local mode)` and sets `confidence="low"` with `evidence=None`.
- **AWS path status:** AWS providers (`storage_s3.py`, `stt_aws.py`, `vision_aws.py`, `agent_strands.py`) are implemented and unit-tested with stubs/fixtures, but **unverified against live AWS** until credentials and model access are enabled (see [docs/AWS_SWITCH.md](docs/AWS_SWITCH.md)).

## Adding a Provider or Vague Term

- **New vague term:** Add normalized variants and canonical term to `VAGUE_PATTERNS` in [andaaz/utils/vague.py](andaaz/utils/vague.py) and add a test case in [tests/test_vague.py](tests/test_vague.py).
- **New provider:** Implement the corresponding `Protocol` in [andaaz/providers/base.py](andaaz/providers/base.py) (`STTProvider`, `VisionProvider`, `StorageProvider`, or `AgentProvider`) and wire it in [andaaz/providers/factory.py](andaaz/providers/factory.py).
