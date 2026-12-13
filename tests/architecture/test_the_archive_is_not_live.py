"""Retired code is in `history/`, and nothing live reaches it. ADR-028, ADR-029."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from dynaflows import cli

pytestmark = pytest.mark.deterministic

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("command", ["run", "resume", "brief", "change", "sources", "diagnose"])
def test_a_retired_command_does_not_exist(command: str) -> None:
    result = CliRunner().invoke(cli.app, [command, "x"])
    assert result.exit_code == 2
    assert "No such command" in result.output


def test_the_package_does_not_import_retired_libraries_or_the_archive() -> None:
    """LangGraph is installed only to reproduce old bugs (`experiments/001`), and
    LangSmith only because LangChain depends on it."""
    offenders = [
        str(path.relative_to(ROOT))
        for path in (ROOT / "src").rglob("*.py")
        if any(
            line.strip().startswith((f"import {name}", f"from {name}"))
            for line in path.read_text(encoding="utf-8").splitlines()
            for name in (
                "langgraph",
                "langsmith",
                "history",
                "dynaflows.graph",
                "dynaflows.executor",
            )
        )
    ]
    assert offenders == []
