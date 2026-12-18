"""Tests for scripts/aws_evidence.py offline log & recipe evidence generation."""

from __future__ import annotations

import json
from pathlib import Path

from andaaz.config import Settings
from andaaz.schemas import Ingredient, Recipe, RecipeStep, Uncertainty
from scripts.aws_evidence import build_evidence


def test_build_evidence_reads_recipe_and_logs_without_aws(tmp_path: Path) -> None:
    job_id = "evjob01"
    out_dir = tmp_path / "out" / job_id
    out_dir.mkdir(parents=True)
    log_file = tmp_path / "logs" / "andaaz.log"
    log_file.parent.mkdir(parents=True)

    recipe = Recipe(
        name="Halwa",
        ingredients=[
            Ingredient(
                item="Ghee",
                qty="thoda sa",
                uncertainties=[Uncertainty(term="thoda", confidence="low")],
            )
        ],
        steps=[
            RecipeStep(
                step_number=1,
                instruction="Heat ghee.",
                spoken="Thoda sa ghee daal do.",
                uncertainties=[Uncertainty(term="thoda", confidence="low")],
            )
        ],
        providers={"stt": "aws", "vision": "aws", "llm": "bedrock", "storage": "s3"},
        job_id=job_id,
    )
    (out_dir / "recipe.json").write_text(recipe.model_dump_json(), encoding="utf-8")

    log_entries = [
        {
            "job_id": job_id,
            "msg": "s3_put_object",
            "extra": {"key": f"jobs/{job_id}/audio.wav"},
        },
        {
            "job_id": job_id,
            "msg": "vision_end",
            "extra": {
                "model_id": "apac.anthropic.claude-3-5-sonnet-20241022-v2:0",
                "input_tokens": 300,
                "output_tokens": 90,
            },
        },
        {
            "job_id": job_id,
            "msg": "agent_end",
            "extra": {
                "model_id": "apac.anthropic.claude-3-5-sonnet-20241022-v2:0",
                "input_tokens": 500,
                "output_tokens": 210,
            },
        },
        {
            "job_id": job_id,
            "msg": "stt_end",
            "extra": {"transcribe_job_name": f"andaaz-{job_id}"},
        },
    ]
    log_file.write_text(
        "\n".join(json.dumps(entry) for entry in log_entries) + "\n",
        encoding="utf-8",
    )

    settings = Settings(
        andaaz_bucket="demo-bucket",
        aws_region="ap-south-1",
        out_dir=tmp_path / "out",
        log_file=log_file,
    )
    report, md_path = build_evidence(job_id, settings=settings, query_aws=False)

    assert report.input_tokens == 800
    assert report.output_tokens == 300
    assert report.transcribe_job_name == f"andaaz-{job_id}"
    assert f"jobs/{job_id}/audio.wav" in report.s3_keys
    assert md_path.exists()
    md = md_path.read_text(encoding="utf-8")
    assert "ap-south-1" in md
    assert "input=800, output=300" in md
