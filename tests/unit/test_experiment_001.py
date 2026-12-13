"""The parts of experiment 001's runner that decide a score. No model is called."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.deterministic

_PATH = Path(__file__).resolve().parents[2] / "experiments" / "001" / "run_arm.py"
_SPEC = importlib.util.spec_from_file_location("run_arm", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
run_arm = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(run_arm)


def _finding(lines: str, file: str = "a.py", quote: str = "x > y") -> dict[str, str]:
    return {"file": file, "lines": lines, "quote": quote, "mechanism": "m"}


def _result(cost: float, findings: list[dict[str, str]] | None = None) -> dict[str, Any]:
    return {
        "type": "result",
        "subtype": "success",
        "total_cost_usd": cost,
        "modelUsage": {},
        "usage": {},
        "structured_output": {"findings": findings or []},
    }


def _save(out: Path, *events: dict[str, Any]) -> None:
    (out / "stream.jsonl").write_text("\n".join(json.dumps(e) for e in events))


def test_overlapping_ranges_are_one_finding_and_agreement_ranks_first() -> None:
    merged = run_arm.merge(
        [[_finding("5"), _finding("87-89")], [_finding("86-90")], [_finding("200")]]
    )
    assert [(f["lines"], f["agreed_by"]) for f in merged] == [("86-90", 2), ("5", 1), ("200", 1)]


def test_the_same_lines_in_two_files_are_two_findings() -> None:
    assert len(run_arm.merge([[_finding("5"), _finding("5", file="b.py")]])) == 2


def test_no_arm_gets_more_than_five() -> None:
    assert len(run_arm.merge([[_finding(str(n * 10)) for n in range(1, 9)]] * 3)) == 5


def test_only_the_last_result_event_counts(tmp_path: Path) -> None:
    _save(tmp_path, _result(0.1), _result(0.3, [_finding("5")]))
    collected = run_arm.collect(tmp_path)
    assert collected["cost_usd"] == 0.3
    assert len(collected["findings"]) == 1


def _workflow(tmp_path: Path, reports: int) -> dict[str, Any]:
    output = tmp_path / "task.output"
    result = {"agents": 3, "reports": [{"findings": [_finding("5")]}] * reports}
    output.write_text(json.dumps({"result": result}))
    relayed = _finding("5", quote="x &gt; y")
    _save(
        tmp_path,
        {"type": "system", "subtype": "task_notification", "output_file": str(output)},
        _result(0.3, [relayed]),
    )
    collected: dict[str, Any] = run_arm.collect(tmp_path)
    return collected


def test_workflow_findings_come_from_its_output_not_from_the_relay(tmp_path: Path) -> None:
    collected = _workflow(tmp_path, reports=3)
    assert collected["ok"]
    assert collected["findings"][0]["quote"] == "x > y"


def test_a_workflow_that_lost_an_agent_is_not_ok(tmp_path: Path) -> None:
    assert not _workflow(tmp_path, reports=2)["ok"]


def test_a_run_that_never_finished_is_not_ok(tmp_path: Path) -> None:
    _save(tmp_path, {"type": "system", "subtype": "init"})
    assert not run_arm.collect(tmp_path)["ok"]


def test_the_agent_inherits_no_claude_or_api_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "would bill the API account")
    monkeypatch.setenv("CLAUDE_EFFORT", "max")
    env = run_arm.clean_env()
    assert "ANTHROPIC_API_KEY" not in env
    assert "CLAUDE_EFFORT" not in env
