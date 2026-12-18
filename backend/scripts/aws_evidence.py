"""Generate AWS and pipeline execution evidence for a job_id."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path

from andaaz.config import Settings, load_settings
from andaaz.errors import NotFoundError
from andaaz.schemas import Recipe


@dataclass
class EvidenceReport:
    """Structured AWS & pipeline audit trail for a single job."""

    job_id: str
    region: str
    bucket: str
    providers: dict[str, str]
    s3_keys: list[str] = field(default_factory=list)
    transcribe_job_name: str | None = None
    transcribe_status: str = "unverified (offline)"
    bedrock_models: list[str] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0

    def to_markdown(self) -> str:
        """Render the evidence report as Markdown."""
        lines = [
            f"# Andaaz Se — AWS Evidence (`{self.job_id}`)",
            "",
            f"- **Region:** `{self.region}`",
            f"- **Bucket:** `{self.bucket or '(local)'}`",
            f"- **Providers:** `{json.dumps(self.providers)}`",
            f"- **Transcribe job:** `{self.transcribe_job_name or 'N/A'}` "
            f"(status: `{self.transcribe_status}`)",
            f"- **Bedrock models:** `{', '.join(self.bedrock_models) or 'N/A'}`",
            f"- **Bedrock tokens:** input={self.input_tokens}, output={self.output_tokens}",
            "",
            "## S3 Keys",
            *(f"- `{key}`" for key in (self.s3_keys or ["(none recorded)"])),
            "",
        ]
        return "\n".join(lines)


def _collect_log_evidence(log_path: Path, job_id: str, report: EvidenceReport) -> None:
    if not log_path.exists():
        return
    models: list[str] = []
    for raw_line in log_path.read_text(encoding="utf-8").splitlines():
        if not raw_line.strip():
            continue
        rec = json.loads(raw_line)
        if rec.get("job_id") != job_id:
            continue
        extra = rec.get("extra") or {}
        if rec.get("msg") == "s3_put_object" and extra.get("key"):
            report.s3_keys.append(str(extra["key"]))
        if extra.get("transcribe_job_name"):
            report.transcribe_job_name = str(extra["transcribe_job_name"])
        if extra.get("model_id") and str(extra["model_id"]) not in models:
            models.append(str(extra["model_id"]))
        if rec.get("msg") in {"vision_end", "agent_end"}:
            report.input_tokens += int(extra.get("input_tokens", 0))
            report.output_tokens += int(extra.get("output_tokens", 0))
    report.bedrock_models = models


def _query_live_aws(settings: Settings, report: EvidenceReport) -> None:
    import boto3

    if settings.andaaz_bucket and not settings.andaaz_bucket.startswith("<"):
        s3 = boto3.client("s3", region_name=settings.aws_region)
        resp = s3.list_objects_v2(Bucket=settings.andaaz_bucket, Prefix=f"jobs/{report.job_id}/")
        keys = [str(obj["Key"]) for obj in resp.get("Contents", [])]
        if keys:
            report.s3_keys = keys
    if report.transcribe_job_name:
        transcribe = boto3.client("transcribe", region_name=settings.aws_region)
        job = transcribe.get_transcription_job(TranscriptionJobName=report.transcribe_job_name)
        report.transcribe_status = str(job["TranscriptionJob"]["TranscriptionJobStatus"])


def build_evidence(
    job_id: str,
    settings: Settings | None = None,
    query_aws: bool = False,
) -> tuple[EvidenceReport, Path]:
    """Assemble evidence for job_id and write out/<job_id>/aws_evidence.md."""
    cfg = settings or load_settings()
    job_out_dir = cfg.out_dir / job_id
    recipe_path = job_out_dir / "recipe.json"
    if not recipe_path.exists():
        raise NotFoundError(f"No recipe.json found at {recipe_path}")

    recipe = Recipe.model_validate_json(recipe_path.read_text(encoding="utf-8"))
    report = EvidenceReport(
        job_id=job_id,
        region=cfg.aws_region,
        bucket=cfg.andaaz_bucket,
        providers=recipe.providers,
    )
    _collect_log_evidence(cfg.log_file, job_id, report)
    if query_aws:
        _query_live_aws(cfg, report)

    md_path = job_out_dir / "aws_evidence.md"
    md_path.write_text(report.to_markdown(), encoding="utf-8")
    return report, md_path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for aws_evidence."""
    parser = argparse.ArgumentParser(description="Print and save AWS evidence for a job_id.")
    parser.add_argument("job_id", help="Job ID from out/<job_id>.")
    parser.add_argument(
        "--i-want-aws",
        action="store_true",
        help="Also query live S3/Transcribe APIs for authoritative status.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for scripts/aws_evidence.py."""
    args = parse_args(argv)
    report, md_path = build_evidence(args.job_id, query_aws=args.i_want_aws)
    print(report.to_markdown())
    print(f"Wrote evidence to {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
