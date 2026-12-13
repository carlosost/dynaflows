"""The parts of experiment 001's runner that decide a score. No model is called."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.deterministic

_ROOT = Path(__file__).resolve().parents[2]
_HERE = _ROOT / "experiments" / "001"


def _load(name: str) -> Any:
    path = _HERE / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Registered first: a dataclass looks its own module up while being built.
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


score = _load("score")
run_arm = _load("run_arm")
pilot = _load("pilot")
TASKS = score.load()
BUGS = [(task, bug) for task in TASKS.values() for bug in task.bugs]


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


# --------------------------------------------------------------------------
# The answer key is asserted against the commits it describes.
# --------------------------------------------------------------------------


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=_ROOT, check=True, capture_output=True, text=True
    ).stdout


@pytest.mark.parametrize(("task", "bug"), BUGS, ids=[b.id for _, b in BUGS])
def test_every_range_points_at_the_code_it_claims(task: Any, bug: Any) -> None:
    for index, (file, first, last) in enumerate(bug.at):
        lines = _git("show", f"{task.commit}:src/dynaflows/{file}").splitlines()
        assert 1 <= first <= last <= len(lines)
        if index == 0:
            assert bug.contains in "\n".join(lines[first - 1 : last])


@pytest.mark.parametrize(("task", "bug"), BUGS, ids=[b.id for _, b in BUGS])
def test_the_fix_came_later_and_touched_the_cited_file(task: Any, bug: Any) -> None:
    _git("merge-base", "--is-ancestor", task.commit, bug.fixed_in)
    changed = _git("show", "--name-only", "--format=", bug.fixed_in)
    assert any(f"src/dynaflows/{file}" in changed for file, _, _ in bug.at)


def test_every_bug_is_in_the_package_the_agent_is_told_to_audit() -> None:
    assert all(bug.at[0][0].startswith(f"{task.package}/") for task, bug in BUGS)


# --------------------------------------------------------------------------
# Scoring.
# --------------------------------------------------------------------------


def _claim(file: str, lines: str, mechanism: str) -> dict[str, str]:
    return {"file": f"src/dynaflows/{file}", "lines": lines, "quote": "q", "mechanism": mechanism}


_UNPRICED = "calls_unpriced is never summed, so it is lost at the first merge"


def test_a_hit_needs_the_place_and_the_mechanism(tmp_path: Path) -> None:
    task = TASKS["contracts"]
    right = _claim("contracts/state.py", "174-184", _UNPRICED)
    wrong_words = _claim("contracts/state.py", "174-184", "this could be simplified")
    wrong_place = _claim("contracts/state.py", "20", _UNPRICED)

    assert score.score([right], task, tmp_path)["found"] == {"C1": 1}
    card = score.score([wrong_words, wrong_place], task, tmp_path)
    assert card["found"] == {}
    assert [n["matched"] for n in card["near_misses"]] == ["lines", "words"]


def test_citing_the_whole_file_hits_nothing(tmp_path: Path) -> None:
    everything = _claim("contracts/state.py", "1-245", _UNPRICED)
    assert score.score([everything], TASKS["contracts"], tmp_path)["found"] == {}


def test_two_ranges_are_not_one_long_one() -> None:
    assert score.spans("86-90, 129-133") == [(86, 90), (129, 133)]
    assert score.spans("40") == [(40, 40)]


def test_a_quote_must_be_in_the_file_it_names(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("if  x > y:\n    pass\n")
    real = {"file": "a.py", "quote": "if x > y:"}
    assert score.quote_is_real(real, tmp_path)
    assert not score.quote_is_real({**real, "quote": "if x &gt; y:"}, tmp_path)
    assert not score.quote_is_real({**real, "file": "../a.py"}, tmp_path / "sub")


def test_a_tool_pointed_outside_the_export_is_reported(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    calls = [
        {"tool_name": "Read", "tool_input": {"file_path": str(work / "src" / "a.py")}},
        {"tool_name": "Read", "tool_input": {"file_path": "/etc/hosts"}},
        {"tool_name": "Glob", "tool_input": {"pattern": "../../**/*.md"}},
        {"tool_name": "Glob", "tool_input": {"pattern": "src/**/*.py"}},
    ]
    (tmp_path / "tools.jsonl").write_text("".join(json.dumps(c) for c in calls))
    assert run_arm.outside(tmp_path) == ["Read /etc/hosts", "Glob ../../"]


# --------------------------------------------------------------------------
# The spending stop.
# --------------------------------------------------------------------------


def _pilot(monkeypatch: pytest.MonkeyPatch, root: Path, cost: float | None, ceiling: str) -> int:
    started: list[str] = []

    def fake(arm: str, package: str, commit: str, out: Path, cap: str) -> int:
        started.append(out.name)
        out.mkdir()
        if cost is not None:
            (out / "result.json").write_text(json.dumps({"cost_usd": cost}))
        return 0

    monkeypatch.setattr(pilot.run_arm, "main", fake)
    monkeypatch.setattr(sys, "argv", ["pilot", str(root), "--ceiling", ceiling])
    pilot.main()
    return len(started)


def test_no_run_starts_unless_its_cap_fits_under_the_ceiling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 0.60 a run with a 1.00 cap: the ninth would start at 4.80, the tenth at 5.40.
    assert _pilot(monkeypatch, tmp_path / "a", 0.6, "6") == 9


def test_a_run_of_unknown_cost_is_charged_at_its_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _pilot(monkeypatch, tmp_path / "b", None, "6") == 6


def test_spending_is_remembered_between_invocations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "c"
    assert _pilot(monkeypatch, root, 0.6, "3") == 4
    assert _pilot(monkeypatch, root, 0.6, "3") == 0
