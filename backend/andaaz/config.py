"""Typed application configuration and startup validation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal  # Any: accepts optional injected/stubbed boto3 STS client

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from andaaz.errors import ConfigError
from andaaz.logging_conf import get_logger

logger = get_logger("config")

BACKEND_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    """Environment-driven settings for Andaaz Se."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    stt_provider: Literal["aws", "local"] = "aws"
    vision_provider: Literal["aws", "gemini", "local"] = "aws"
    llm_provider: Literal["bedrock", "gemini", "groq", "local"] = "bedrock"
    storage_provider: Literal["s3", "local"] = "s3"
    agent_provider: Literal["strands", "gemini", "local"] = "strands"
    allow_fallback: bool = False

    aws_region: str = "ap-south-1"
    andaaz_bucket: str = ""
    bedrock_llm_model_id: str = ""
    bedrock_vision_model_id: str = ""

    gemini_api_key: str = Field(default="", repr=False)
    gemini_model: str = "gemini-3.5-flash-lite"

    groq_api_key: str = Field(default="", repr=False)
    groq_model: str = "qwen/qwen3.8-27b"

    transcribe_mode: Literal["hi", "multi", "auto"] = "hi"
    transcribe_language_options: str = "hi-IN,en-IN"

    local_agent_mode: Literal["rules", "ollama"] = "rules"
    local_agent_model: str = "qwen2.5:7b-instruct"
    recipe_language: Literal["English", "Hindi", "Hinglish"] = "Hinglish"
    local_vision_mode: Literal["stub", "ollama"] = "stub"
    local_vision_model: str = "moondream"
    local_vision_frame_budget: int = Field(default=0, ge=0)
    local_parallel_inference: bool = False
    culinary_priors_enabled: bool = False
    whisper_language: str = "hi"
    whisper_word_timestamps: bool = True
    whisper_model: str = "small"
    whisper_device: str = "cpu"
    whisper_batch_size: int = Field(default=1, ge=1, le=32)
    whisper_beam_size: int = Field(default=3, ge=1, le=10)
    data_dir: Path = Field(default_factory=lambda: BACKEND_ROOT / "data")
    out_dir: Path = Field(default_factory=lambda: BACKEND_ROOT / "out")

    log_level: str = "INFO"
    log_file: Path = Field(default_factory=lambda: BACKEND_ROOT / "logs" / "andaaz.log")
    log_max_bytes: int = 5_242_880
    log_backup_count: int = 3

    vision_max_workers: int = 4
    frame_interval_s: int = 8
    max_frames: int = 40
    max_upload_mb: int = 200
    max_video_seconds: int = Field(default=0, ge=0, le=3600)
    max_concurrent_jobs: int = Field(default=2, ge=1, le=16)
    rate_limit_enabled: bool = False
    upload_rate_limit_per_min: int = Field(default=5, ge=1, le=1000)

    def uses_aws(self) -> bool:
        """Return True if any configured provider requires AWS."""
        return (
            self.stt_provider == "aws"
            or self.vision_provider == "aws"
            or self.llm_provider == "bedrock"
            or self.storage_provider == "s3"
        )

    def uses_gemini(self) -> bool:
        """Return True if any configured provider requires a Gemini API key."""
        return (
            self.vision_provider == "gemini"
            or self.llm_provider == "gemini"
            or self.agent_provider == "gemini"
        )

    def uses_groq(self) -> bool:
        """Return True if any configured provider requires a Groq API key."""
        return self.llm_provider == "groq"

    @property
    def language_options_list(self) -> list[str]:
        """Parse comma-separated Transcribe language options."""
        return [
            item.strip() for item in self.transcribe_language_options.split(",") if item.strip()
        ]


def _resolve_env_file(env_file: Path | str | None) -> Path | None:
    if env_file is not None:
        candidate = Path(env_file)
        return candidate if candidate.exists() else None
    for candidate in (Path.cwd() / ".env", BACKEND_ROOT / ".env", REPO_ROOT / ".env"):
        if candidate.exists():
            return candidate
    return None


def load_settings(env_file: Path | str | None = None) -> Settings:
    """Load .env into process environment (for boto3) and return validated Settings.

    Why: pydantic-settings reads .env into Settings fields only; boto3 reads credentials
    from os.environ, so load_dotenv populates process env before any AWS client runs.
    """
    env_path = _resolve_env_file(env_file)
    if env_path is not None:
        load_dotenv(dotenv_path=env_path, override=False)
        # SettingsConfigDict accepts _env_file at runtime, though pydantic's mypy plugin omits it.
        return Settings(_env_file=env_path)  # type: ignore[call-arg]
    return Settings()


def _is_placeholder(value: str) -> bool:
    stripped = value.strip()
    return not stripped or (stripped.startswith("<") and stripped.endswith(">"))


def _validate_api_keys(settings: Settings) -> None:
    if settings.uses_gemini():
        key = settings.gemini_api_key.strip() or os.environ.get("GOOGLE_API_KEY", "").strip()
        if not key:
            raise ConfigError(
                "GEMINI_API_KEY (or GOOGLE_API_KEY) must be set when using Gemini providers."
            )

    if settings.uses_groq():
        groq_key = settings.groq_api_key.strip() or os.environ.get("GROQ_API_KEY", "").strip()
        if not groq_key:
            raise ConfigError("GROQ_API_KEY must be set when LLM_PROVIDER=groq.")


def validate_startup(settings: Settings, sts_client: Any | None = None) -> str | None:
    """Validate required config and verify credentials for active providers."""
    _validate_api_keys(settings)

    if not settings.uses_aws():
        return None

    if _is_placeholder(settings.aws_region):
        raise ConfigError("AWS_REGION must be set when using AWS providers.")

    if (settings.storage_provider == "s3" or settings.stt_provider == "aws") and _is_placeholder(
        settings.andaaz_bucket
    ):
        raise ConfigError("ANDAAZ_BUCKET must be set when using S3 or AWS Transcribe.")

    if settings.vision_provider == "aws" and _is_placeholder(settings.bedrock_vision_model_id):
        raise ConfigError("BEDROCK_VISION_MODEL_ID must be set when VISION_PROVIDER=aws.")

    if settings.llm_provider == "bedrock" and _is_placeholder(settings.bedrock_llm_model_id):
        raise ConfigError("BEDROCK_LLM_MODEL_ID must be set when LLM_PROVIDER=bedrock.")

    client = sts_client or boto3.client("sts", region_name=settings.aws_region)
    try:
        identity = client.get_caller_identity()
    except (NoCredentialsError, ClientError, BotoCoreError) as exc:
        raise ConfigError(f"AWS credential check failed: {exc}") from exc

    account = str(identity.get("Account", ""))
    masked = f"****{account[-4:]}" if len(account) >= 4 else "****"
    logger.info(
        "aws_credentials_verified",
        extra={"extra_data": {"account": masked, "region": settings.aws_region}},
    )
    return masked
