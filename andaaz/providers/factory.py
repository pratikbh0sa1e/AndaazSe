"""Environment-driven factory for storage, STT, and vision providers."""

from __future__ import annotations

from andaaz.config import Settings
from andaaz.errors import ConfigError
from andaaz.providers.base import StorageProvider, STTProvider, VisionProvider
from andaaz.providers.storage_s3 import S3StorageProvider
from andaaz.providers.stt_aws import AWSTranscribeProvider
from andaaz.providers.vision_aws import AWSBedrockVisionProvider


def get_storage_provider(settings: Settings) -> StorageProvider:
    """Return the configured StorageProvider implementation."""
    if settings.storage_provider == "s3":
        return S3StorageProvider(bucket=settings.andaaz_bucket, region=settings.aws_region)
    raise ConfigError(
        f"Storage provider '{settings.storage_provider}' is not implemented yet "
        "(local providers follow Phase 3)."
    )


def get_stt_provider(settings: Settings, storage: StorageProvider) -> STTProvider:
    """Return the configured STTProvider implementation."""
    if settings.stt_provider == "aws":
        return AWSTranscribeProvider(settings=settings, storage=storage)
    raise ConfigError(
        f"STT provider '{settings.stt_provider}' is not implemented yet "
        "(local providers follow Phase 3)."
    )


def get_vision_provider(settings: Settings) -> VisionProvider:
    """Return the configured VisionProvider implementation."""
    if settings.vision_provider == "aws":
        return AWSBedrockVisionProvider(settings=settings)
    raise ConfigError(
        f"Vision provider '{settings.vision_provider}' is not implemented yet "
        "(local providers follow Phase 3)."
    )
