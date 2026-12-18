"""Tests for scripts/preflight.py safety gate (no AWS calls made)."""

from __future__ import annotations

from scripts.preflight import main


def test_preflight_refuses_without_flag(capsys) -> None:
    rc = main([])
    assert rc == 2
    captured = capsys.readouterr()
    assert "--i-want-aws" in captured.err
