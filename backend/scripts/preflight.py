"""AWS preflight checks (written for later switch; refuses to run without --i-want-aws)."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import sys
import time
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any  # Any: boto3 client responses & raw AWS JSON payloads

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from PIL import Image

from andaaz.config import BACKEND_ROOT, Settings, load_settings
from andaaz.providers.stt_aws import parse_transcribe_items
from andaaz.providers.vision_aws import AWSBedrockVisionProvider

_REAL_FIXTURES_DIR = BACKEND_ROOT / "tests" / "fixtures" / "real"
_ACCOUNT_ID_RE = re.compile(r"\b\d{12}\b")
_ARN_RE = re.compile(r"arn:aws[a-z-]*:[^\s\"']+")
_PRESIGNED_RE = re.compile(r"https://[^\s\"']+\?[^\s\"']+")


def sanitize_aws_payload(payload: object) -> object:
    """Strip 12-digit account IDs, ARNs, and presigned URLs before saving fixtures."""
    raw = json.dumps(payload, default=str)
    raw = _ARN_RE.sub("arn:aws:REDACTED", raw)
    raw = _PRESIGNED_RE.sub("https://REDACTED", raw)
    raw = _ACCOUNT_ID_RE.sub("000000000000", raw)
    return json.loads(raw)


def _save_real_fixture(filename: str, payload: object) -> Path:
    _REAL_FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    target = _REAL_FIXTURES_DIR / filename
    target.write_text(json.dumps(sanitize_aws_payload(payload), indent=2), encoding="utf-8")
    return target


def _err_code(exc: Exception) -> str:
    if isinstance(exc, ClientError):
        return str(exc.response.get("Error", {}).get("Code", "ClientError"))
    if isinstance(exc, BotoCoreError):
        return type(exc).__name__
    return type(exc).__name__


def _silent_wav_bytes(duration_s: float = 0.5, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x00\x00" * int(rate * duration_s))
    return buf.getvalue()


def _sample_jpeg_path(settings: Settings, frame_arg: Path | None) -> Path:
    if frame_arg and frame_arg.exists():
        return frame_arg
    tmp_dir = settings.out_dir / "preflight"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    frame_path = tmp_dir / "preflight_frame.jpg"
    Image.new("RGB", (128, 128), color=(180, 70, 40)).save(frame_path, format="JPEG", quality=80)
    return frame_path


def check_sts(settings: Settings) -> bool:
    """Verify STS caller identity and print masked account ID."""
    try:
        sts = boto3.client("sts", region_name=settings.aws_region)
        ident = sts.get_caller_identity()
        acct = str(ident.get("Account", ""))
        masked = f"****{acct[-4:]}" if len(acct) >= 4 else "****"
        print(f"[PASS] STS get_caller_identity (account={masked}, region={settings.aws_region})")
        return True
    except Exception as exc:
        print(f"[FAIL] STS get_caller_identity: {_err_code(exc)} - {exc}")
        return False


def _pick_claude_profile(profile_ids: list[str]) -> str | None:
    for preferred in ("sonnet", "haiku", "claude"):
        for pid in profile_ids:
            if preferred in pid.lower():
                return pid
    return None


def check_bedrock_models(settings: Settings) -> bool:
    """List Bedrock Claude inference profiles/models, recommend IDs, and run a tiny invoke."""
    profile_ids: list[str] = []
    try:
        bedrock = boto3.client("bedrock", region_name=settings.aws_region)
        profiles = bedrock.list_inference_profiles(maxResults=50).get(
            "inferenceProfileSummaries", []
        )
        profile_ids = [
            str(p.get("inferenceProfileId", ""))
            for p in profiles
            if "claude" in str(p.get("inferenceProfileId", "")).lower()
        ]
        print(f"[PASS] Bedrock Claude inference profiles in {settings.aws_region}: {profile_ids}")
    except Exception as exc:
        print(f"[FAIL] Bedrock list_inference_profiles: {_err_code(exc)} - {exc}")
        return False

    recommended = _pick_claude_profile(profile_ids) or settings.bedrock_llm_model_id
    if recommended:
        print(f"       Recommended BEDROCK_LLM_MODEL_ID / BEDROCK_VISION_MODEL_ID: {recommended}")

    model_id = settings.bedrock_llm_model_id or recommended
    if not model_id or model_id.startswith("<"):
        print("[FAIL] Bedrock converse: BEDROCK_LLM_MODEL_ID is not configured")
        return False

    try:
        rt = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        resp = rt.converse(
            modelId=model_id,
            messages=[{"role": "user", "content": [{"text": "Reply with OK."}]}],
            inferenceConfig={"maxTokens": 20, "temperature": 0.0},
        )
        usage = resp.get("usage", {})
        print(
            f"[PASS] Bedrock converse (model={model_id}, "
            f"in={usage.get('inputTokens', 0)}, out={usage.get('outputTokens', 0)})"
        )
        return True
    except Exception as exc:
        print(f"[FAIL] Bedrock converse: {_err_code(exc)} - {exc}")
        return False


def check_bedrock_vision(settings: Settings, frame_path: Path | None) -> bool:
    """Analyze one JPEG frame through AWSBedrockVisionProvider and save raw response fixture."""
    model_id = settings.bedrock_vision_model_id
    if not model_id or model_id.startswith("<"):
        print("[FAIL] Bedrock vision: BEDROCK_VISION_MODEL_ID is not configured")
        return False

    sample = _sample_jpeg_path(settings, frame_path)
    raw_responses: list[dict[str, Any]] = []
    rt = boto3.client("bedrock-runtime", region_name=settings.aws_region)

    class _RecordingClient:
        def converse(self, **kwargs: Any) -> dict[str, Any]:
            resp: dict[str, Any] = rt.converse(**kwargs)
            raw_responses.append(resp)
            return resp

    try:
        provider = AWSBedrockVisionProvider(settings=settings, client=_RecordingClient())
        result = provider.analyze_frames([(0.0, sample)], job_id="preflight")
        if raw_responses:
            saved = _save_real_fixture("bedrock_vision_response.json", raw_responses[0])
            print(f"       Saved sanitized Bedrock fixture: {saved}")
        ev = result.events[0] if result.events else None
        print(
            f"[PASS] Bedrock vision (events={len(result.events)}, "
            f"in={result.input_tokens}, out={result.output_tokens}, "
            f"desc={ev.description[:60] if ev else 'none'})"
        )
        return len(result.events) == 1
    except Exception as exc:
        print(f"[FAIL] Bedrock vision: {_err_code(exc)} - {exc}")
        return False


def check_s3(settings: Settings) -> bool:
    """Test S3 put/head/get/delete, verify bucket region matches, and check public access block."""
    bucket = settings.andaaz_bucket
    if not bucket or bucket.startswith("<"):
        print("[FAIL] S3: ANDAAZ_BUCKET is not configured")
        return False
    key = "preflight/andaaz-check.txt"
    try:
        s3 = boto3.client("s3", region_name=settings.aws_region)
        loc = s3.get_bucket_location(Bucket=bucket).get("LocationConstraint") or "us-east-1"
        if loc != settings.aws_region:
            print(f"[FAIL] S3 region mismatch: bucket={loc}, AWS_REGION={settings.aws_region}")
            return False
        pab = s3.get_public_access_block(Bucket=bucket).get("PublicAccessBlockConfiguration", {})
        if not all(pab.values()):
            print(f"[FAIL] S3 public access block incomplete: {pab}")
            return False
        s3.put_object(Bucket=bucket, Key=key, Body=b"andaaz-preflight")
        s3.head_object(Bucket=bucket, Key=key)
        body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        s3.delete_object(Bucket=bucket, Key=key)
        assert body == b"andaaz-preflight"
        print(f"[PASS] S3 put/head/get/delete + region + public-block (bucket={bucket})")
        return True
    except Exception as exc:
        print(f"[FAIL] S3: {_err_code(exc)} - {exc}")
        return False


def check_transcribe(settings: Settings, audio_path: Path | None) -> bool:
    """Run one short hi-IN Transcribe job, print first 3 segments, and save real fixture."""
    bucket = settings.andaaz_bucket
    if not bucket or bucket.startswith("<"):
        print("[FAIL] Transcribe: ANDAAZ_BUCKET is not configured")
        return False
    job_name = f"andaaz-preflight-{int(time.time())}"
    s3_key = f"preflight/{job_name}.wav"
    out_key = f"preflight/{job_name}.json"
    s3 = boto3.client("s3", region_name=settings.aws_region)
    transcribe = boto3.client("transcribe", region_name=settings.aws_region)
    payload_bytes = (
        audio_path.read_bytes() if audio_path and audio_path.exists() else _silent_wav_bytes()
    )

    try:
        started = time.monotonic()
        s3.put_object(Bucket=bucket, Key=s3_key, Body=payload_bytes)
        transcribe.start_transcription_job(
            TranscriptionJobName=job_name,
            Media={"MediaFileUri": f"s3://{bucket}/{s3_key}"},
            MediaFormat="wav",
            LanguageCode="hi-IN",
            OutputBucketName=bucket,
            OutputKey=out_key,
        )
        status = _poll_preflight_transcribe(transcribe, job_name)
        if status != "COMPLETED":
            print(f"[FAIL] Transcribe short job: status={status}")
            return False
        raw_json = json.loads(
            s3.get_object(Bucket=bucket, Key=out_key)["Body"].read().decode("utf-8")
        )
        saved = _save_real_fixture("transcribe_response.json", raw_json)
        segments = parse_transcribe_items(raw_json)
        elapsed = round(time.monotonic() - started, 1)
        print(f"[PASS] Transcribe job={job_name} status={status} elapsed={elapsed}s ({saved})")
        for seg in segments[:3]:
            print(f"       [{seg.start:.1f}-{seg.end:.1f}s] {seg.text}")
        return True
    except Exception as exc:
        print(f"[FAIL] Transcribe short job: {_err_code(exc)} - {exc}")
        return False
    finally:
        cleanups: tuple[Callable[[], Any], ...] = (
            lambda: transcribe.delete_transcription_job(TranscriptionJobName=job_name),
            lambda: s3.delete_object(Bucket=bucket, Key=s3_key),
            lambda: s3.delete_object(Bucket=bucket, Key=out_key),
        )
        for cleanup in cleanups:
            with contextlib.suppress(Exception):
                cleanup()


def _poll_preflight_transcribe(transcribe: Any, job_name: str) -> str:
    deadline = time.monotonic() + 120.0
    status = "IN_PROGRESS"
    while time.monotonic() < deadline:
        resp: dict[str, Any] = transcribe.get_transcription_job(TranscriptionJobName=job_name)
        status = str(resp["TranscriptionJob"]["TranscriptionJobStatus"])
        if status in {"COMPLETED", "FAILED"}:
            return status
        time.sleep(3.0)
    return status


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse preflight CLI arguments."""
    parser = argparse.ArgumentParser(description="Andaaz Se AWS preflight verification.")
    parser.add_argument(
        "--i-want-aws",
        action="store_true",
        help="Explicitly confirm you want to make live AWS API calls.",
    )
    parser.add_argument("--frame", type=Path, default=None, help="Optional real JPEG frame.")
    parser.add_argument("--audio", type=Path, default=None, help="Optional <=30s WAV clip.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run independent AWS preflight checks only when --i-want-aws is passed."""
    args = parse_args(argv)
    if not args.i_want_aws:
        print(
            "Refusing to run AWS preflight without --i-want-aws. No AWS calls were made.",
            file=sys.stderr,
        )
        return 2

    settings = load_settings()
    results = [
        check_sts(settings),
        check_bedrock_models(settings),
        check_bedrock_vision(settings, args.frame),
        check_s3(settings),
        check_transcribe(settings, args.audio),
    ]
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
