"""Amazon S3 storage provider implementation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from andaaz.errors import ProviderError, map_boto_error
from andaaz.logging_conf import get_logger

logger = get_logger("providers.storage_s3")


def _is_retryable_s3(exc: BaseException) -> bool:
    return isinstance(exc, ProviderError) and exc.retryable


class S3StorageProvider:
    """Store job artifacts privately in Amazon S3."""

    name = "s3"

    def __init__(self, bucket: str, region: str, client: Any | None = None) -> None:
        self.bucket = bucket
        self.region = region
        self._client = client or boto3.client("s3", region_name=region)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=6),
        retry=retry_if_exception(_is_retryable_s3),
        reraise=True,
    )
    def upload_bytes(
        self,
        data: bytes,
        key: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        """Upload raw bytes privately to S3 and return the s3:// URI."""
        try:
            self._client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
            )
        except (ClientError, BotoCoreError) as exc:
            raise map_boto_error("s3", exc) from exc

        uri = f"s3://{self.bucket}/{key}"
        logger.info(
            "s3_put_object",
            extra={"provider": self.name, "extra_data": {"key": key, "bytes": len(data)}},
        )
        return uri

    def upload_file(self, local_path: Path, key: str) -> str:
        """Read a local file and upload it privately to S3."""
        content_type = "application/octet-stream"
        if local_path.suffix.lower() in {".jpg", ".jpeg"}:
            content_type = "image/jpeg"
        elif local_path.suffix.lower() == ".wav":
            content_type = "audio/wav"
        elif local_path.suffix.lower() == ".json":
            content_type = "application/json"
        return self.upload_bytes(local_path.read_bytes(), key=key, content_type=content_type)

    def get_bytes(self, key: str) -> bytes:
        """Download raw bytes for an S3 key."""
        try:
            resp = self._client.get_object(Bucket=self.bucket, Key=key)
            return bytes(resp["Body"].read())
        except (ClientError, BotoCoreError) as exc:
            raise map_boto_error("s3", exc) from exc
