"""AWS preflight checks (written for later switch; refuses to run without --i-want-aws)."""

from __future__ import annotations

import argparse
import io
import sys
import time
import wave
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from andaaz.config import Settings, load_settings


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


def check_sts(settings: Settings) -> bool:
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


def check_bedrock(settings: Settings) -> bool:
    ok = True
    try:
        bedrock = boto3.client("bedrock", region_name=settings.aws_region)
        profiles = bedrock.list_inference_profiles(maxResults=10).get(
            "inferenceProfileSummaries", []
        )
        ids = [p.get("inferenceProfileId", "") for p in profiles]
        print(f"[PASS] Bedrock list_inference_profiles (count={len(ids)})")
    except Exception as exc:
        print(f"[FAIL] Bedrock list_inference_profiles: {_err_code(exc)} - {exc}")
        ok = False

    model_id = settings.bedrock_llm_model_id or settings.bedrock_vision_model_id
    if not model_id or model_id.startswith("<"):
        print("[FAIL] Bedrock converse: BEDROCK_LLM_MODEL_ID is not configured")
        return False

    try:
        rt = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        resp = rt.converse(
            modelId=model_id,
            messages=[{"role": "user", "content": [{"text": "Reply with OK."}]}],
            inferenceConfig={"maxTokens": 10, "temperature": 0.0},
        )
        usage = resp.get("usage", {})
        print(
            f"[PASS] Bedrock converse (model={model_id}, "
            f"in={usage.get('inputTokens', 0)}, out={usage.get('outputTokens', 0)})"
        )
    except Exception as exc:
        print(f"[FAIL] Bedrock converse: {_err_code(exc)} - {exc}")
        ok = False
    return ok


def check_s3(settings: Settings) -> bool:
    bucket = settings.andaaz_bucket
    if not bucket or bucket.startswith("<"):
        print("[FAIL] S3: ANDAAZ_BUCKET is not configured")
        return False
    key = "preflight/andaaz-check.txt"
    try:
        s3 = boto3.client("s3", region_name=settings.aws_region)
        s3.put_object(Bucket=bucket, Key=key, Body=b"andaaz-preflight")
        s3.head_object(Bucket=bucket, Key=key)
        body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        s3.delete_object(Bucket=bucket, Key=key)
        assert body == b"andaaz-preflight"
        print(f"[PASS] S3 put/head/get/delete (bucket={bucket}, key={key})")
        return True
    except Exception as exc:
        print(f"[FAIL] S3 put/head/get/delete: {_err_code(exc)} - {exc}")
        return False


def check_transcribe(settings: Settings) -> bool:
    bucket = settings.andaaz_bucket
    if not bucket or bucket.startswith("<"):
        print("[FAIL] Transcribe: ANDAAZ_BUCKET is not configured")
        return False
    job_name = f"andaaz-preflight-{int(time.time())}"
    key = f"preflight/{job_name}.wav"
    s3 = boto3.client("s3", region_name=settings.aws_region)
    transcribe = boto3.client("transcribe", region_name=settings.aws_region)
    try:
        s3.put_object(Bucket=bucket, Key=key, Body=_silent_wav_bytes())
        transcribe.start_transcription_job(
            TranscriptionJobName=job_name,
            Media={"MediaFileUri": f"s3://{bucket}/{key}"},
            MediaFormat="wav",
            LanguageCode="hi-IN",
        )
        deadline = time.monotonic() + 90.0
        status = "IN_PROGRESS"
        while time.monotonic() < deadline:
            resp: dict[str, Any] = transcribe.get_transcription_job(TranscriptionJobName=job_name)
            status = resp["TranscriptionJob"]["TranscriptionJobStatus"]
            if status in {"COMPLETED", "FAILED"}:
                break
            time.sleep(3.0)
        if status == "COMPLETED":
            print(f"[PASS] Transcribe short job (job={job_name})")
            return True
        print(f"[FAIL] Transcribe short job: status={status}")
        return False
    except Exception as exc:
        print(f"[FAIL] Transcribe short job: {_err_code(exc)} - {exc}")
        return False
    finally:
        for cleanup in (
            lambda: transcribe.delete_transcription_job(TranscriptionJobName=job_name),
            lambda: s3.delete_object(Bucket=bucket, Key=key),
        ):
            try:
                cleanup()
            except Exception:
                pass


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Andaaz Se AWS preflight verification.")
    parser.add_argument(
        "--i-want-aws",
        action="store_true",
        help="Explicitly confirm you want to make live AWS API calls.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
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
        check_bedrock(settings),
        check_s3(settings),
        check_transcribe(settings),
    ]
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
