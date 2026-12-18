.PHONY: dev test lint demo-local demo-aws tail-logs evidence

dev:
	uv sync --extra dev

test:
	uv run pytest -q

lint:
	uv run ruff check .
	uv run ruff format --check .

demo-local:
	STT_PROVIDER=local VISION_PROVIDER=local STORAGE_PROVIDER=local uv run python scripts/run_pipeline.py --video data/sample.mp4 --out out/local-demo

demo-aws:
	uv run python scripts/run_pipeline.py --video data/sample.mp4 --out out/aws-demo

tail-logs:
	uv run python -c "import json, pathlib; p = pathlib.Path('logs/andaaz.log'); print('\n'.join(f\"{r.get('ts')} [{r.get('level')}] {r.get('logger')} job={r.get('job_id')} stage={r.get('stage')} provider={r.get('provider')} dur={r.get('duration_ms')}ms | {r.get('msg')} {r.get('extra') or ''}\" for r in (json.loads(line) for line in p.read_text(encoding='utf-8').splitlines()[-40:] if line.strip())))"

evidence:
	uv run python scripts/aws_evidence.py $(JOB_ID)
