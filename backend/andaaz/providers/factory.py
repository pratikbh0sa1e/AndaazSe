"""Environment-driven factory for storage, STT, vision, and agent providers."""

from __future__ import annotations

from andaaz.agent_strands import StrandsBedrockAgentProvider
from andaaz.config import Settings
from andaaz.providers.agent_gemini import GeminiAgentProvider
from andaaz.providers.agent_local import LocalAgentProvider
from andaaz.providers.agent_ollama import OllamaAgentProvider
from andaaz.providers.base import AgentProvider, StorageProvider, STTProvider, VisionProvider
from andaaz.providers.storage_local import LocalStorageProvider
from andaaz.providers.storage_s3 import S3StorageProvider
from andaaz.providers.stt_aws import AWSTranscribeProvider
from andaaz.providers.stt_local import LocalWhisperSTTProvider
from andaaz.providers.vision_aws import AWSBedrockVisionProvider
from andaaz.providers.vision_gemini import GeminiVisionProvider
from andaaz.providers.vision_local import LocalVisionProvider


def get_storage_provider(settings: Settings) -> StorageProvider:
    """Return the configured StorageProvider implementation."""
    if settings.storage_provider == "s3":
        return S3StorageProvider(bucket=settings.andaaz_bucket, region=settings.aws_region)
    return LocalStorageProvider(base_dir=settings.data_dir)


def get_stt_provider(settings: Settings, storage: StorageProvider) -> STTProvider:
    """Return the configured STTProvider implementation."""
    if settings.stt_provider == "aws":
        return AWSTranscribeProvider(settings=settings, storage=storage)
    return LocalWhisperSTTProvider(settings=settings)


def get_vision_provider(settings: Settings) -> VisionProvider:
    """Return the configured VisionProvider implementation."""
    if settings.vision_provider == "aws":
        return AWSBedrockVisionProvider(settings=settings)
    if settings.vision_provider == "gemini":
        return GeminiVisionProvider(settings=settings)
    return LocalVisionProvider(settings)


def get_agent_provider(settings: Settings) -> AgentProvider:
    """Return the configured AgentProvider implementation."""
    if settings.agent_provider == "strands" and settings.llm_provider in {
        "bedrock",
        "gemini",
        "groq",
    }:
        return StrandsBedrockAgentProvider(settings=settings)
    if settings.agent_provider == "gemini" or settings.llm_provider == "gemini":
        return GeminiAgentProvider(settings=settings)
    if settings.agent_provider == "local" and settings.local_agent_mode == "ollama":
        return OllamaAgentProvider(settings)
    return LocalAgentProvider()
