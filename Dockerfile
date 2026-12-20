# Build from the repository root. Supply backend/.env only at runtime.
# docker build -t andaaz-se .
# docker run --env-file backend/.env -v andaaz-state:/var/lib/andaaz -p 127.0.0.1:8000:8000 andaaz-se

# Static assets are independent of the target EC2 architecture.
FROM --platform=$BUILDPLATFORM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim-bookworm AS backend
COPY --from=ghcr.io/astral-sh/uv:0.11.21 /uv /usr/local/bin/uv
WORKDIR /app/backend
ENV UV_LINK_MODE=copy
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --extra local --no-install-project
COPY backend/andaaz/ ./andaaz/
COPY backend/scripts/ ./scripts/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --extra local

FROM python:3.11-slim-bookworm AS runtime
ENV PATH="/app/backend/.venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    STT_PROVIDER=local WHISPER_DEVICE=cpu \
    DATA_DIR=./data OUT_DIR=./out LOG_FILE=./logs/andaaz.log \
    HF_HOME=/var/lib/andaaz/huggingface
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home --home-dir /var/lib/andaaz andaaz
COPY --from=backend /app/backend/ /app/backend/
COPY --from=frontend /build/dist/ /app/frontend/dist/
USER andaaz
# Relative paths in backend/.env keep jobs, uploads, results and logs on one volume.
WORKDIR /var/lib/andaaz
RUN python -c "import faster_whisper, subprocess; from andaaz.utils.audio import resolve_ffmpeg; subprocess.run([resolve_ffmpeg(), '-version'], check=True)"
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).close()"]
# One worker owns the in-process job queue and SQLite state.
CMD ["uvicorn", "andaaz.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
