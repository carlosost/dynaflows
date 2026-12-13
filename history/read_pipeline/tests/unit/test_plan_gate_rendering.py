"""What gate G2 shows, and what the archived write pipeline left behind.

Split out of `test_cli_change.py` and `test_write_pipeline.py` when the write
pipeline moved to `history/` (ADR-028). These guard code that is still live.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from rich.console import Console
from typer.testing import CliRunner

from dynaflows import cli

pytestmark = pytest.mark.deterministic


def _plan_payload(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "gate": "plan",
        "pipeline": "read",
        "rationale": "one change",
        "plan_hash": "abc123",
        "estimated_tokens": 10_000,
        "context_budget": 21_000,
        "over_budget": [],
        "tasks": [
            {
                "task_id": "section-map-budget",
                "capability": "analyse",
                "objective": "cap the catalogue",
                "inputs": ["src/dynaflows/playbook/repository.py"],
                "anchors": ["ADR-009", "AP-20"],
                "context_tokens": 10_000,
            }
        ],
    }
    base.update(over)
    return base


def _render_plan(payload: dict[str, Any]) -> str:
    buffer = Console(record=True, width=120)
    cli._render_plan_gate(payload, out=buffer)
    return buffer.export_text()


def test_a_read_plan_still_describes_its_fan_out() -> None:
    payload = _plan_payload()
    text = _render_plan(payload)

    assert "1 parallel worker(s)" in text
    assert "isolated worktree" not in text


def test_a_read_plan_still_warns_about_over_budget_tasks() -> None:
    payload = _plan_payload(over_budget=["section-map-budget"])
    text = _render_plan(payload)

    assert "worker" in text
    assert "budget" in text


def test_a_truncated_playbook_catalogue_is_shown_at_g2() -> None:
    """ADR-009: the planner picks anchors from this catalogue, so one it was
    shown only part of is a planner routing work against sections it could not
    see. The 2026-09-22 agent run carried these fields into the payload and
    was cut off before rendering them -- a fact nobody displays is a fact
    nobody has."""
    text = _render_plan(
        _plan_payload(section_map_truncated=True, section_map_listed=97, section_map_total=105)
    )
    assert "97 of 105" in text
    assert "could not cite the rest" in text


def test_an_untruncated_catalogue_says_nothing() -> None:
    """It is the normal case. A line on every gate is a line people stop
    reading (playbook 5.2, Pattern 5).

    Asserted on the phrase unique to the truncation line, not on "playbook
    section(s)" -- the WRITE gate has its own line saying how many sections
    the agent will be shown, and the first version of this test matched that
    one instead. A substring chosen because it appears in the string you are
    looking at will also appear in strings you are not.
    """
    assert "could not cite the rest" not in _render_plan(_plan_payload())


def test_every_caller_of_render_capabilities_names_a_pipeline() -> None:
    """A test on `render_capabilities` proves nothing about its CALLERS.

    The suite already asserted `"implement" not in render_capabilities("read")`
    and passed while `nodes.plan` ignored the parameter entirely, so the write
    planner was shown the read catalogue and planned four analysis tasks.

    Checked by PARSING, not by searching text. The first version of this test
    asserted `"render_capabilities()" not in source` and failed on a COMMENT
    that quoted the bug it was describing. That is the fifth matcher in two
    days to look at the wrong thing -- an anchored grep that could not see an
    indented import, a column parse fed stripped output, a phrase rule that
    could not cross a line wrap, a quoted word that matched any docstring, and
    now this. **The AST knows what a call is; a substring does not.**
    """
    import ast

    root = Path(__file__).resolve().parents[2] / "src"
    bare: list[str] = []
    for path in root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "render_capabilities"
                and not node.args
                and not node.keywords
            ):
                bare.append(f"{path.relative_to(root)}:{node.lineno}")
    assert bare == [], (
        "render_capabilities() without a pipeline defaults to the READ catalogue; "
        f"a WRITE run planned with it cannot see `implement`: {bare}"
    )


def test_the_write_pipeline_is_not_reachable_from_the_cli() -> None:
    assert CliRunner().invoke(cli.app, ["change", "x"]).exit_code == 2


def test_live_code_does_not_import_the_archive() -> None:
    root = Path(__file__).resolve().parents[2]
    offenders = [
        str(path.relative_to(root))
        for folder in ("src", "scripts", "tests")
        for path in (root / folder).rglob("*.py")
        if path != Path(__file__).resolve()
        and ("import history" in path.read_text() or "from history" in path.read_text())
    ]
    assert offenders == []


def test_resuming_a_write_thread_is_refused_by_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Old write threads still sit in `state.db`. Resumed into the read graph
    one would dispatch readers against a plan whose only task writes."""
    import asyncio
    from types import SimpleNamespace

    from dynaflows.contracts.state import initial_state
    from dynaflows.graph import build_graph, open_checkpointer

    db = tmp_path / "state.db"

    async def _seed() -> None:
        async with open_checkpointer(db) as saver:
            graph = build_graph(saver, interrupt_before=("enhance_prompt",))
            await graph.ainvoke(
                initial_state("r", "chg-old", "x", source_root=str(tmp_path), pipeline="write"),
                {"configurable": {"thread_id": "chg-old"}},
            )

    asyncio.run(_seed())
    monkeypatch.setattr(cli, "get_settings", lambda: SimpleNamespace(state_db=db))
    monkeypatch.setattr("dynaflows.gateway.telemetry.configure_tracing", lambda settings: None)

    result = CliRunner().invoke(cli.app, ["resume", "chg-old"])

    assert result.exit_code != 0
    assert "archived write pipeline" in " ".join(result.output.split())
