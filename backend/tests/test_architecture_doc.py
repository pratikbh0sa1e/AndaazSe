"""Living architecture doc drift checks (Section 9E)."""

from __future__ import annotations

import importlib
import re

from andaaz.config import BACKEND_ROOT, REPO_ROOT

ARCH_DOC = REPO_ROOT / "docs" / "ARCHITECTURE.md"
ENV_EXAMPLE = BACKEND_ROOT / ".env.example"


def _section(text: str, heading: str) -> str:
    pattern = rf"^## {re.escape(heading)}\s*$([\s\S]*?)(?=^## |\Z)"
    match = re.search(pattern, text, flags=re.MULTILINE)
    assert match is not None, f"Missing '## {heading}' section in docs/ARCHITECTURE.md"
    return match.group(1)


def test_architecture_doc_has_required_sections() -> None:
    text = ARCH_DOC.read_text(encoding="utf-8")
    for heading in (
        "Overview",
        "Data-flow diagram",
        "Components",
        "Providers and stores",
        "API routes",
        "Env var reference",
        "Vague-term policy",
        "Decisions",
        "Known limitations",
    ):
        _section(text, heading)


def test_architecture_doc_covers_all_modules() -> None:
    text = ARCH_DOC.read_text(encoding="utf-8")
    components = _section(text, "Components")
    andaaz_dir = BACKEND_ROOT / "andaaz"

    expected_modules = [f"andaaz/{p.name}" for p in sorted(andaaz_dir.glob("*.py"))] + [
        f"andaaz/providers/{p.name}"
        for p in sorted((andaaz_dir / "providers").glob("*.py"))
        if p.name != "__init__.py"
    ]
    api_dir = andaaz_dir / "api"
    if api_dir.exists():
        expected_modules += [
            f"andaaz/api/{p.name}" for p in sorted(api_dir.glob("*.py")) if p.name != "__init__.py"
        ]

    for mod in expected_modules:
        assert mod in components, f"Module '{mod}' missing from Components table in ARCHITECTURE.md"


def test_architecture_doc_covers_all_provider_keys() -> None:
    text = ARCH_DOC.read_text(encoding="utf-8")
    providers_sec = _section(text, "Providers and stores")
    for key in ("stt", "vision", "storage", "agent", "aws", "local", "s3", "strands", "bedrock"):
        assert key in providers_sec, (
            f"Provider key '{key}' missing from Providers and stores section"
        )


def test_architecture_doc_covers_all_env_vars() -> None:
    text = ARCH_DOC.read_text(encoding="utf-8")
    env_sec = _section(text, "Env var reference")
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        var_name = stripped.split("=", 1)[0].strip()
        assert var_name in env_sec, (
            f"Env var '{var_name}' missing from Env var reference in ARCHITECTURE.md"
        )


def test_architecture_doc_covers_api_routes_when_present() -> None:
    try:
        api_mod = importlib.import_module("andaaz.api.main")
    except ModuleNotFoundError:
        return
    text = ARCH_DOC.read_text(encoding="utf-8")
    routes_sec = _section(text, "API routes")
    for route in api_mod.app.routes:
        path = getattr(route, "path", "")
        if path.startswith("/api/"):
            assert path in routes_sec, (
                f"API route '{path}' missing from API routes in ARCHITECTURE.md"
            )
