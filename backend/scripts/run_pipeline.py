"""CLI entrypoint for running the Andaaz Se video-to-recipe pipeline."""

from __future__ import annotations

import argparse
from pathlib import Path

from andaaz.config import load_settings
from andaaz.logging_conf import setup_logging
from andaaz.pipeline import process
from andaaz.utils.correlation import job_context


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Andaaz Se video-to-recipe pipeline.")
    parser.add_argument("--video", required=True, type=Path, help="Path to input cooking video.")
    parser.add_argument(
        "--out",
        default=None,
        type=Path,
        help="Output directory for recipe.json and recipe.html (default: out/<job_id>).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    settings = load_settings()
    setup_logging(
        level=settings.log_level,
        log_file=settings.log_file,
        max_bytes=settings.log_max_bytes,
        backup_count=settings.log_backup_count,
    )

    with job_context() as job_id:
        out_dir = args.out or (settings.out_dir / job_id)
        recipe = process(video_path=args.video, out_dir=out_dir, settings=settings)
        print(f"Job ID: {recipe.job_id}")
        print(f"Recipe: {recipe.name}")
        print(f"Steps:  {len(recipe.steps)}")
        print(f"Output: {out_dir / 'recipe.html'}")


if __name__ == "__main__":
    main()
