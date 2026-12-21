# Andaaz Se

**Andaaz Se** turns a grandmother's (Dadi's) Hinglish cooking video into a beginner-friendly recipe (`recipe.json`, `recipe.html`, and a React UI) that **preserves vague quantities** (`"thoda sa"`, `"andaza se"`, `"chutki bhar"`) with explicit uncertainty badges instead of inventing gram or milliliter numbers.

- **Live Demo:** https://andaazse.16-178-57-123.sslip.io/
- **Docs:** [progress tracker](docs/progress-tracker.md) · [local benchmark results](docs/LOCAL_BENCHMARKS.md) · [architecture](docs/ARCHITECTURE.md)

## Screenshots

| Landing (Light) | Recipe & Uncertainty Popover |
| :---: | :---: |
| ![Landing](docs/screenshots/landing-1440-light.png) | ![Recipe Popover](docs/screenshots/recipe-popover-1440-light.png) |

| Full Recipe View | Cook Mode (Dark) |
| :---: | :---: |
| ![Recipe](docs/screenshots/recipe-1440-light.png) | ![Cook Mode](docs/screenshots/cookmode-1440-dark.png) |

## Architecture

```
  Video (.mp4/.mov/.mkv/.webm)
     ├──► Audio (16kHz WAV, ffmpeg) ──► STTProvider (local: Whisper | aws: Transcribe) ──┐
     │                                                                                    ▼
     └──► Frames (1/8s, <=1024px)   ──► VisionProvider (local: stub/Ollama | aws: Bedrock | gemini) ──► AgentProvider (local | strands: 3-stage LLM [bedrock | groq | gemini])
                                                                                          │
                                                                                          ▼
                                                                          repair_uncertainties() + Recipe
                                                                                          │
                                                                                          ▼
                                                                   recipe.json + recipe.html ──► FastAPI ──► React UI
```

## Where AWS Fits

- **Amazon S3 (`storage_s3.py`):** Privately stores extracted `audio.wav`, sampled `frames/*.jpg`, and `recipe.json` under `jobs/<job_id>/` with `tenacity` retries.
- **Amazon Bedrock (`vision_aws.py`):** Analyzes sampled cooking keyframes concurrently via Bedrock `converse()` (e.g., `global.amazon.nova-2-lite-v1:0`).
- **Strands Agents SDK (`agent_strands.py`, `agent_stages.py`):** Orchestrates a 3-stage grounded pipeline (`normalization` -> `segmentation` -> `synthesis`) using `BedrockModel` (e.g., `apac.amazon.nova-pro-v1:0`), `@tool` frame inspection (`get_visual`), and Pydantic validation retries.
- **Amazon Transcribe (`stt_aws.py`):** Transcribes Hinglish speech (`hi-IN` default, `multi`/`auto` optional) and groups word timestamps into `Segment`s. *(If your AWS account restricts Transcribe via SCP, use `STT_PROVIDER=local` with `faster-whisper`.)*
- **Amazon EC2:** Hosts the containerized application in `ap-southeast-2` behind Caddy with automatic Let's Encrypt HTTPS.

*(See [docs/AWS_SWITCH.md](docs/AWS_SWITCH.md) for IAM policies and setup.)*

## Run Locally (Windows PowerShell)

### 1. Backend + Built Frontend (Single Command)

```powershell
cd backend
Copy-Item .env.example .env
uv sync --extra dev --extra local
uv run andaaz-check
uv run andaaz-serve
```

Open `http://localhost:8000` (when `frontend/dist` exists, FastAPI serves it at `/`).

### 2. Frontend Dev Server (Hot Reload)

```powershell
cd frontend
npm install
npm run check
npm run dev
```

Vite proxies `/api` requests to `http://localhost:8000` (with `uv run andaaz-serve` running in a second PowerShell window).

### 3. CLI Pipeline & AWS Switch

```powershell
cd backend
uv run andaaz-pipeline --video data/sample.mp4 --out out/local-demo
uv run andaaz-tail-logs
# After enabling AWS credentials, bucket, and Bedrock access (see docs/AWS_SWITCH.md):
uv run andaaz-preflight --i-want-aws
uv run andaaz-demo-aws
uv run andaaz-evidence <job_id>
```

### 4. Docker Deployment (EC2 + Caddy)

Build and run the multi-stage container (Node 22 frontend build + Python 3.11 `uv` backend):

```bash
docker build -t andaaz-se .
docker run -d --name andaaz --restart unless-stopped \
  --env-file /etc/andaaz/.env \
  -v andaaz-state:/var/lib/andaaz \
  -p 127.0.0.1:8000:8000 andaaz-se
```

Place Caddy in front of `localhost:8000` with `request_body { max_size 200MB }` for automatic HTTPS.

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `STT_PROVIDER` | `local` | `local` (faster-whisper) or `aws` (Amazon Transcribe) |
| `VISION_PROVIDER` | `local` | `local` (stub or Ollama), `gemini`, or `aws` (Bedrock Converse) |
| `LLM_PROVIDER` | `local` | `local`, `bedrock`, `groq`, or `gemini` |
| `STORAGE_PROVIDER` | `local` | `local` (`DATA_DIR/storage`) or `s3` |
| `AGENT_PROVIDER` | `local` | `local` (rule-based), `strands` (Strands Agents SDK), or `gemini` |
| `ALLOW_FALLBACK` | `false` | Fall back to `local` on AWS `ProviderError` |
| `AWS_ACCESS_KEY_ID` | `""` | AWS access key (keep empty in `.env.example`) |
| `AWS_SECRET_ACCESS_KEY` | `""` | AWS secret key (keep empty in `.env.example`) |
| `AWS_DEFAULT_REGION` | `ap-south-1` | Region read by `boto3` (set to `ap-southeast-2` in live deployment) |
| `AWS_REGION` | `ap-south-1` | Region for STS, S3, Transcribe, Bedrock (set to `ap-southeast-2` in live deployment) |
| `ANDAAZ_BUCKET` | `""` | Private S3 bucket name |
| `BEDROCK_LLM_MODEL_ID` | `apac.amazon.nova-pro-v1:0` | Bedrock inference-profile/model ID for recipe reasoning |
| `BEDROCK_VISION_MODEL_ID` | `global.amazon.nova-2-lite-v1:0` | Bedrock vision inference-profile/model ID |
| `GEMINI_API_KEY` | `""` | Google Gemini API key (when using `gemini` vision/LLM) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model ID |
| `GROQ_API_KEY` | `""` | Groq API key (when using `LLM_PROVIDER=groq`) |
| `GROQ_MODEL` | `qwen/qwen3.8-27b` | Groq model ID |
| `TRANSCRIBE_MODE` | `hi` | `hi` (`hi-IN`), `multi`, or `auto` |
| `TRANSCRIBE_LANGUAGE_OPTIONS` | `hi-IN,en-IN` | Languages for `multi` / `auto` modes |
| `WHISPER_MODEL` | `small` | Local faster-whisper model |
| `WHISPER_DEVICE` | `cpu` | `cpu`, `cuda` or experimental `mps` with CPU fallback |
| `WHISPER_BATCH_SIZE` | `1` | Use the standard decoder at 1, or process 2–32 audio chunks per batch. Higher values require more memory. |
| `WHISPER_BEAM_SIZE` | `3` | Search width from 1 to 10. Smaller values can change the transcript. |
| `WHISPER_LANGUAGE` | `hi` | Set to empty for auto-detection |
| `WHISPER_WORD_TIMESTAMPS` | `true` | Align steps to words and inspect word confidence |
| `LOCAL_AGENT_MODE` | `rules` | Use `ollama` to rewrite local step instructions |
| `LOCAL_AGENT_MODEL` | `qwen2.5:7b-instruct` | Local Ollama text model tag |
| `RECIPE_LANGUAGE` | `Hinglish` | `English`, `Hindi` or `Hinglish` for Ollama instructions |
| `LOCAL_PARALLEL_INFERENCE` | `false` | Run CPU Whisper and local Ollama vision together. Benchmark first. This slowed the sample on Apple M5. |
| `LOCAL_VISION_MODE` | `stub` | Set to `ollama` for local frame analysis |
| `LOCAL_VISION_MODEL` | `moondream` | Installed Ollama vision model tag |
| `LOCAL_VISION_FRAME_BUDGET` | `0` | Maximum number of sampled images sent to local Ollama. Zero keeps all candidates. |
| `CULINARY_PRIORS_ENABLED` | `false` | Allow a low-confidence ghee ratio for carrot halwa |
| `DATA_DIR` | `./data` | Uploaded videos and local storage root |
| `OUT_DIR` | `./out` | Output `recipe.json`, `recipe.html`, `aws_evidence.md` |
| `LOG_LEVEL` | `INFO` | Structured log level |
| `LOG_FILE` | `./logs/andaaz.log` | Rotating JSON log file (5 MB x 3) |
| `LOG_MAX_BYTES` | `5242880` | Max log file size before rotation |
| `LOG_BACKUP_COUNT` | `3` | Rotated log backups retained |
| `VISION_MAX_WORKERS` | `4` (`2` in `.env.example`) | Concurrent Bedrock vision worker threads |
| `FRAME_INTERVAL_S` | `8` | Maximum gap between samples before the frame cap. Scene cuts can trigger earlier samples |
| `MAX_FRAMES` | `40` | Maximum frames sampled per video |
| `MAX_UPLOAD_MB` | `200` | Maximum multipart video upload size (MB) |
| `RATE_LIMIT_ENABLED` | `false` | Enable per-IP upload rate limiting (`429` + `Retry-After`) |
| `UPLOAD_RATE_LIMIT_PER_MIN` | `5` | Max uploads per client IP per minute when rate limiting is enabled |
| `MAX_VIDEO_SECONDS` | `0` | Max video duration in seconds (`0` disables the duration cap; e.g. `180` in production) |
| `MAX_CONCURRENT_JOBS` | `2` | Max concurrent pipeline jobs (`1`–`16`) |

## Sample Structured Log Line & Tailing

```json
{"ts": "2026-12-18T11:30:00.123456+00:00", "level": "INFO", "logger": "andaaz.pipeline", "msg": "pipeline_end", "job_id": "a1b2c3d4e5f6", "stage": "pipeline", "provider": "local+local+local", "duration_ms": 1420.5, "extra": {"segments": 6, "frames": 4, "events": 4, "steps": 6, "uncertainties": 3}}
```

Tail the last 40 formatted entries in PowerShell:

```powershell
cd backend
uv run andaaz-tail-logs
```

## Local processing

With Ollama running on `127.0.0.1:11434`, install a vision model such as `ollama pull moondream`, set `LOCAL_VISION_MODE=ollama` in the backend environment and restart the server. The app samples frames, skips similar images and reports the actual mode on the recipe. It never downloads a model from Ollama automatically.

The active job survives a same-tab refresh. Job status and finished recipes persist in `DATA_DIR/jobs.sqlite3`. Keep this directory private. Cancel stops at the next checkpoint and leaves existing files on disk. A server restart cannot resume unfinished inference.

### Optional Apple Silicon settings

For faster processing with the same Small, Moondream and Qwen models, try these backend environment settings and restart the server. Run Ollama locally with the two models installed. See the [measured trade-offs](docs/LOCAL_BENCHMARKS.md).

```dotenv
WHISPER_DEVICE=mps
WHISPER_BATCH_SIZE=8
WHISPER_BEAM_SIZE=2
LOCAL_VISION_MODE=ollama
LOCAL_VISION_FRAME_BUDGET=12
LOCAL_AGENT_MODE=ollama
LOCAL_PARALLEL_INFERENCE=false
```

The frame budget applies after extraction. The app chooses one image per group of consecutive samples and favors frames aligned with spoken ingredient additions. Parallel mode has no transcript during selection and prefers the middle image. Short events may be missed. Batched speech recognition can change quantities, words and step boundaries. Check results against the recording. For the original speech and vision settings, use CPU, batch size 1, beam size 3 and frame budget 0.

### Review and edit

With both the agent and LLM set to `local`, run `ollama pull qwen2.5:7b-instruct` and select an instruction language when uploading. This activates the local editor for that job. It translates recognized short commands without a model call and uses Ollama for other eligible instructions. The editor checks action order, script, known ingredients and amounts. If an action-only rewrite fails validation, a short action cue can appear alongside the complete source wording. Complex or uncertain instructions may keep the original wording. The result can mix languages. Quoted speech and measurements retain their source language.

Click a step time to seek the original media. Playback requires the original browser’s 30-day upload cookie. Older uploads without this cookie cannot be streamed. Keep the server private because recipe URLs are still accessible by job ID. Use **Review & edit** to correct the title, ingredients or instructions. Edits stay in the current browser. **Restore original** discards them. **Copy**, **JSON**, cook mode and **Print / Save PDF** use the displayed recipe. Select Save as PDF in the print dialog. **Original HTML** opens the server version.

Batch size scales only exact numeric amounts or supported Hindi number words with known units. Vague terms, source quotes, cooking times and unverified edits stay unchanged. Reconcile any quantities mentioned in the original steps before cooking.

### Benchmarks

See the [local benchmark results](docs/LOCAL_BENCHMARKS.md) for speech, frame analysis and a full upload on Apple Silicon.

Run from `backend` with FFmpeg installed and `data/sample.mp4` available. The ASR models must already be cached. Run each in a fresh process. The default speech window is the first 60 seconds. Use `mlx-windowed` to compare 12-second windows. MLX needs Apple Silicon.

```sh
uv run --extra local python -m scripts.benchmark faster small
uv run --extra local python -m scripts.benchmark faster medium
uv run --extra local python -m scripts.benchmark faster large-v3-turbo
uv run --no-project --python 3.11 --with mlx-whisper python -m scripts.benchmark mlx mlx-community/whisper-small-mlx
uv run python -m scripts.benchmark vision moondream
```

The speech report includes load and inference time, process peak memory and transcript segments. Visual checks use the 12 frames in `eval/gold/sample-visual.json` and count mentions of expected terms. This is a spot check. A matching word alone cannot validate an entire caption. The client memory figure excludes Ollama. Six hand-labeled text cases in `eval/gold/cooking.json` run in CI without model downloads.

## Known Limitations

- **Vague quantities are preserved, not resolved, by design:** `"thoda sa"` or `"andaza se"` never becomes a gram/ml number unless visual evidence supports an estimate in `Uncertainty.interpretation` (`confidence <= medium`).
- **Local vision** defaults to a zero-confidence stub. Ollama needs an installed image-capable model. A failed request falls back to the stub for the entire job. Review the final provider label.
- **Recipe quality** depends on speech clarity. Review warnings identify low-confidence steps, implausible timings and unmatched quantities. A completed job can still omit ingredients or contain transcription errors.
- **AWS Transcribe on Free-Tier / SCP-restricted accounts:** Accounts with an Organization SCP blocking `transcribe:StartTranscriptionJob` should keep `STT_PROVIDER=local` (`faster-whisper`) while running `VISION_PROVIDER=aws`, `LLM_PROVIDER=bedrock`, `STORAGE_PROVIDER=s3`, and `AGENT_PROVIDER=strands`.

## How to Extend

- **Add a provider:** Implement the matching `Protocol` in [backend/andaaz/providers/base.py](backend/andaaz/providers/base.py), register it in [backend/andaaz/providers/factory.py](backend/andaaz/providers/factory.py), and update [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- **Add a vague term:** Add variants + canonical term to `VAGUE_PATTERNS` in [backend/andaaz/utils/vague.py](backend/andaaz/utils/vague.py) and add a test in [backend/tests/test_vague.py](backend/tests/test_vague.py).
- **Add a pipeline stage:** Add a stage function in [backend/andaaz/pipeline.py](backend/andaaz/pipeline.py), add its literal name to `StageName` in [backend/andaaz/logging_conf.py](backend/andaaz/logging_conf.py), and update [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
