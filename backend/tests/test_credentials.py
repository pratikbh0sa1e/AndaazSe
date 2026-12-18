"""Tests for .env credential loading into boto3 without making any AWS calls."""

from __future__ import annotations

from pathlib import Path

import boto3

from andaaz.config import load_settings


def test_dotenv_reaches_boto3_session_without_network(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("AWS_ACCESS_KEY_ID", raising=False)
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY", raising=False)
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "AWS_ACCESS_KEY_ID=AKIATESTFAKEKEY1234\n"
        "AWS_SECRET_ACCESS_KEY=fakeSecretKeyValueNeverLogMe\n"
        "AWS_DEFAULT_REGION=ap-south-1\n",
        encoding="utf-8",
    )

    settings = load_settings(env_file=env_file)
    assert settings.aws_region == "ap-south-1"

    session = boto3.Session()
    creds = session.get_credentials()
    assert creds is not None
    frozen = creds.get_frozen_credentials()
    assert frozen.access_key == "AKIATESTFAKEKEY1234"
    assert frozen.secret_key == "fakeSecretKeyValueNeverLogMe"
    assert session.region_name == "ap-south-1"
