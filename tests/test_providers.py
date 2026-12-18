"""Tests for provider factory, S3 storage, Transcribe parsing, and Bedrock vision."""

from __future__ import annotations

import json
from pathlib import Path

import boto3
import pytest
from botocore.stub import Stubber

from andaaz.config import Settings, validate_startup
from andaaz.errors import ConfigError, ProviderError
from andaaz.providers.factory import (
    get_storage_provider,
    get_stt_provider,
    get_vision_provider,
)
from andaaz.providers.storage_s3 import S3StorageProvider
from andaaz.providers.stt_aws import parse_transcribe_items
from andaaz.providers.vision_aws import AWSBedrockVisionProvider


def test_factory_returns_aws_providers() -> None:
    settings = Settings(
        stt_provider="aws",
        vision_provider="aws",
        llm_provider="bedrock",
        storage_provider="s3",
        andaaz_bucket="my-bucket",
        bedrock_llm_model_id="apac.anthropic.claude-3-5-sonnet-20241022-v2:0",
        bedrock_vision_model_id="apac.anthropic.claude-3-5-sonnet-20241022-v2:0",
    )
    storage = get_storage_provider(settings)
    stt = get_stt_provider(settings, storage=storage)
    vision = get_vision_provider(settings)
    assert storage.name == "s3"
    assert stt.name == "aws"
    assert vision.name == "aws"


def test_validate_startup_missing_bucket_raises_config_error() -> None:
    settings = Settings(
        stt_provider="aws",
        vision_provider="aws",
        llm_provider="bedrock",
        storage_provider="s3",
        andaaz_bucket="",
        bedrock_llm_model_id="model",
        bedrock_vision_model_id="model",
    )
    with pytest.raises(ConfigError, match="ANDAAZ_BUCKET"):
        validate_startup(settings)


def test_validate_startup_masks_account_id() -> None:
    sts = boto3.client("sts", region_name="ap-south-1")
    stubber = Stubber(sts)
    stubber.add_response(
        "get_caller_identity",
        {"UserId": "U1", "Account": "123456789012", "Arn": "arn:aws:iam::123456789012:root"},
    )
    settings = Settings(
        stt_provider="aws",
        vision_provider="aws",
        llm_provider="bedrock",
        storage_provider="s3",
        andaaz_bucket="my-bucket",
        bedrock_llm_model_id="m1",
        bedrock_vision_model_id="m2",
    )
    with stubber:
        masked = validate_startup(settings, sts_client=sts)
    assert masked == "****9012"


def test_parse_transcribe_items_groups_by_pause() -> None:
    payload = {
        "results": {
            "items": [
                {
                    "type": "pronunciation",
                    "start_time": "0.0",
                    "end_time": "0.5",
                    "alternatives": [{"content": "Thoda"}],
                },
                {
                    "type": "pronunciation",
                    "start_time": "0.6",
                    "end_time": "1.0",
                    "alternatives": [{"content": "ghee"}],
                },
                {"type": "punctuation", "alternatives": [{"content": ","}]},
                {
                    "type": "pronunciation",
                    "start_time": "2.2",
                    "end_time": "2.8",
                    "alternatives": [{"content": "daalo"}],
                },
            ]
        }
    }
    segs = parse_transcribe_items(payload, pause_threshold_s=0.8)
    assert len(segs) == 2
    assert segs[0].text == "Thoda ghee,"
    assert segs[1].text == "daalo"


def test_s3_storage_put_object_stubbed(tmp_path: Path) -> None:
    s3 = boto3.client("s3", region_name="ap-south-1")
    stubber = Stubber(s3)
    stubber.add_response("put_object", {"ETag": '"abc"'})
    storage = S3StorageProvider(bucket="test-bucket", region="ap-south-1", client=s3)
    sample = tmp_path / "audio.wav"
    sample.write_bytes(b"RIFFDATA")
    with stubber:
        uri = storage.upload_file(sample, "jobs/j1/audio.wav")
    assert uri == "s3://test-bucket/jobs/j1/audio.wav"


def test_bedrock_vision_skips_single_frame_failure_and_preserves_order(tmp_path: Path) -> None:
    f1 = tmp_path / "f1.jpg"
    f2 = tmp_path / "f2.jpg"
    f1.write_bytes(b"img1")
    f2.write_bytes(b"img2")

    class FakeBedrock:
        def __init__(self) -> None:
            self.calls = 0

        def converse(self, **kwargs):
            self.calls += 1
            text = kwargs["messages"][0]["content"][1]["text"]
            if "0.0s" in text:
                raise RuntimeError("corrupt frame")
            body = json.dumps(
                {
                    "description": "Stirring grated carrots in ghee",
                    "ingredients_seen": ["carrots", "ghee"],
                    "actions": ["stirring"],
                    "cues": ["deep red color"],
                }
            )
            return {
                "output": {"message": {"content": [{"text": body}]}},
                "usage": {"inputTokens": 120, "outputTokens": 45},
            }

    settings = Settings(
        andaaz_bucket="b",
        bedrock_llm_model_id="m1",
        bedrock_vision_model_id="m2",
        vision_max_workers=2,
    )
    provider = AWSBedrockVisionProvider(settings=settings, client=FakeBedrock())
    result = provider.analyze_frames([(0.0, f1), (8.0, f2)], job_id="j1")
    assert result.n_failed_frames == 1
    assert len(result.events) == 1
    assert result.events[0].timestamp == 8.0
    assert result.input_tokens == 120
    assert result.output_tokens == 45


def test_bedrock_vision_aborts_on_access_denied(tmp_path: Path) -> None:
    from botocore.exceptions import ClientError

    f1 = tmp_path / "f1.jpg"
    f1.write_bytes(b"img1")

    class DeniedBedrock:
        def converse(self, **kwargs):
            raise ClientError(
                {"Error": {"Code": "AccessDeniedException", "Message": "Access denied"}},
                "Converse",
            )

    settings = Settings(
        andaaz_bucket="b",
        bedrock_llm_model_id="m1",
        bedrock_vision_model_id="m2",
    )
    provider = AWSBedrockVisionProvider(settings=settings, client=DeniedBedrock())
    with pytest.raises(ProviderError, match="AccessDeniedException"):
        provider.analyze_frames([(0.0, f1)], job_id="j1")
