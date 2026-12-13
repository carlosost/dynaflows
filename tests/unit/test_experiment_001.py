"""The parts of experiment 001's runner that decide a score. No model is called."""

from __future__ import annotations

import hashlib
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
runs = _load("runs")
decide = _load("decide")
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
    result = {"agents": 3, "reports": [{"findings": [_finding("5")]}] * reports, "verdicts": []}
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


def test_a_workflow_that_crashed_is_not_ok_and_still_costs(tmp_path: Path) -> None:
    output = tmp_path / "task.output"
    output.write_text(json.dumps({"error": "agent() failed"}))
    event = {"type": "system", "subtype": "task_notification", "output_file": str(output)}
    _save(tmp_path, event, _result(0.3))
    collected = run_arm.collect(tmp_path)
    assert (collected["ok"], collected["cost_usd"]) == (False, 0.3)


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
# The workflow arm.
# --------------------------------------------------------------------------


def test_the_checker_removes_only_what_it_rejected() -> None:
    reports = [{"findings": [_finding("1"), _finding("20")]}, {"findings": [_finding("40")]}]
    verdicts = [{"id": "0.1", "real": False}, {"id": "0.0", "real": True}]
    kept = run_arm.surviving(reports, verdicts)
    assert [[f["lines"] for f in report] for report in kept] == [["1"], ["40"]]


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def test_the_lenses_are_the_ones_committed_before_the_pilot() -> None:
    """Seven missed bugs are known now. Rewording a lens would aim W at them.

    Hashes rather than `git show`: a squash merge would erase the commits."""
    text = (_HERE / "workflow.js").read_text()
    lenses = text[text.index("const LENSES") : text.index("phase('Find')")]
    assert _sha(lenses) == "46c7c3ef40973af7"  # 6316077


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("manifest.toml", "e7d8c2a09f533fd6"),
        ("score.py", "aee860c8a997816f"),
        ("prompt.md", "1be9bd607f1cb00d"),
    ],
)
def test_the_answer_key_and_scorer_are_the_ones_the_pilot_used(name: str, expected: str) -> None:
    assert _sha((_HERE / name).read_text()) == expected  # ea908c8


# --------------------------------------------------------------------------
# Spending.
# --------------------------------------------------------------------------


class _Fake:
    """Stands in for `run_arm.main`: writes a result of a given cost, or none."""

    def __init__(self, costs: dict[str, float | None], fail: tuple[str, ...] = ()) -> None:
        self.costs, self.fail, self.started = costs, fail, []  # type: ignore[var-annotated]

    def __call__(self, arm: str, package: str, commit: str, out: Path, cap: str) -> int:
        self.started.append(out.name)
        out.mkdir()
        cost = self.costs[arm]
        if cost is not None:
            row = {"ok": out.name not in self.fail, "cost_usd": cost, "findings": []}
            (out / "result.json").write_text(json.dumps(row))
        return 0


def _cell(monkeypatch: pytest.MonkeyPatch, root: Path, fake: _Fake, ceiling: float = 99) -> None:
    monkeypatch.setattr(runs.run_arm, "main", fake)
    runs.Runner(root, ceiling).cell("graph", "x", 1)


@pytest.mark.parametrize(
    ("w", "s", "k"), [(0.30, 0.10, 3), (0.34, 0.10, 3), (0.36, 0.10, 4), (0.05, 0.10, 1)]
)
def test_the_control_is_bought_to_the_nearest_whole_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, w: float, s: float, k: int
) -> None:
    fake = _Fake({"W": w, "S": s, "S+": s})
    _cell(monkeypatch, tmp_path, fake)
    assert sum(name.startswith("S-") for name in fake.started) == k


def test_no_run_starts_unless_its_cap_fits_under_the_ceiling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _Fake({"W": 1.9, "S": 0.6, "S+": 0.6})
    with pytest.raises(runs.CeilingReached):
        _cell(monkeypatch, tmp_path, fake, ceiling=3.0)
    # 1.9 spent, then 2.5. The next S could cost 0.75 and would pass 3.00.
    assert fake.started == ["W-graph-1", "S-graph-1.1"]


def test_a_run_of_unknown_cost_is_charged_at_its_cap(tmp_path: Path) -> None:
    (tmp_path / "W-graph-1").mkdir()
    assert runs.Runner(tmp_path, 20, already_spent=0.5).spent == 2.5


def test_a_failed_run_is_repeated_once_and_then_gives_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    once = _Fake({"W": 0.1, "S": 0.1, "S+": 0.1}, fail=("W-graph-1",))
    _cell(monkeypatch, tmp_path / "a", once)
    assert once.started[:2] == ["W-graph-1", "W-graph-1-retry"]

    twice = _Fake({"W": 0.1, "S": 0.1, "S+": 0.1}, fail=("W-graph-1", "W-graph-1-retry"))
    with pytest.raises(runs.CellFailed):
        _cell(monkeypatch, tmp_path / "b", twice)


# --------------------------------------------------------------------------
# The decision rule.
# --------------------------------------------------------------------------


def _repeat(s: float, plus: float, many: float, w: float) -> dict[str, dict[str, float]]:
    return {
        "S": {"recall": s, "cost": 1.0},
        "S+": {"recall": plus, "cost": 1.5},
        "Sxk": {"recall": many, "cost": 4.0},
        "W": {"recall": w, "cost": 4.0},
    }


def test_orchestration_pays_at_the_margin_and_not_below_it() -> None:
    assert decide.decide([_repeat(0.4, 0.4, 0.40, 0.55)] * 3) == "ORCHESTRATION PAYS"
    assert decide.decide([_repeat(0.4, 0.4, 0.40, 0.54)] * 3) == "STOP"


def test_one_lucky_repeat_is_not_enough() -> None:
    level = _repeat(0.4, 0.4, 0.4, 0.4)
    assert decide.decide([_repeat(0.4, 0.4, 0.4, 1.0), level, level]) == "STOP"


def test_the_sentence_wins_only_if_it_helped() -> None:
    assert decide.decide([_repeat(0.4, 0.6, 0.4, 0.6)] * 3) == "THE SENTENCE"
    # All arms equal: S+ is within 5 points of W, and has shown nothing.
    assert decide.decide([_repeat(0.4, 0.4, 0.4, 0.4)] * 3) == "STOP"


def test_fewer_than_three_repeats_decides_nothing() -> None:
    assert decide.decide([_repeat(0.4, 0.4, 0.4, 1.0)] * 2) == "INCOMPLETE"


def test_the_decision_reads_retries_and_pools_from_disk(tmp_path: Path) -> None:
    def save(name: str, cost: float, ok: bool = True, findings: Any = ()) -> None:
        (tmp_path / name / "work").mkdir(parents=True)
        row = {"ok": ok, "cost_usd": cost, "findings": list(findings)}
        (tmp_path / name / "result.json").write_text(json.dumps(row))

    hit = _claim("contracts/state.py", "174-184", _UNPRICED)
    save("W-contracts-1", 0.3, ok=False)
    save("W-contracts-1-retry", 0.3)
    save("S-contracts-1.1", 0.1)
    save("S-contracts-1.2", 0.1, findings=[hit])
    save("S+-contracts-1", 0.1)
    cells = decide.cell(tmp_path, "contracts", 1)
    assert cells is not None
    assert cells["S"]["recall"] == 0.0
    assert cells["Sxk"]["found"] == ["C1"]
    assert (cells["Sxk"]["cost"], cells["Sxk"]["runs"]) == (0.2, 2)
    assert cells["W"]["cost"] == 0.3
