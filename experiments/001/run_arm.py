"""Run one arm of experiment 001 once, isolated, and keep everything it said.

    python experiments/001/run_arm.py S playbook c1fff87 <out-dir>

Isolation: the snapshot is exported without `.git` or `docs/`, and the agent
runs with `--restricted` and read-only tools. It has no shell and no web, and
its file tools are confined to the export. The answers are elsewhere on this
disk, so that confinement matters as much as the missing network.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from score import spans  # noqa: E402

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
MODEL = "claude-sonnet-5-5"
EFFORT = "medium"
BUDGET_USD = "2"
TIMEOUT_S = 1200
READ_ONLY = ["Read", "Grep", "Glob"]
MAX_FINDINGS = 5


def export(commit: str, into: Path) -> None:
    into.mkdir(parents=True)
    archive = subprocess.run(
        ["git", "archive", commit, "src", "pyproject.toml"],
        cwd=REPO,
        check=True,
        capture_output=True,
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(into, filter="data")


def log_tools(into: Path) -> dict[str, Any]:
    """A hook that writes down every tool call, subagents' included.

    The stream shows the main agent's calls only, and "what did the subagents
    open" has to be answerable for every run. It returns nothing, so it changes
    neither the permission decision nor the context.
    """
    hook = {"type": "command", "command": f"cat >> '{into}'"}
    return {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [hook]}]}}


def tool_calls(out: Path) -> list[dict[str, Any]]:
    """Parsed one object at a time: parallel agents append to one file, and
    nothing promises a newline between two of them."""
    log = out / "tools.jsonl"
    text = log.read_text() if log.exists() else ""
    calls: list[dict[str, Any]] = []
    at = 0
    while (at := text.find("{", at)) != -1:
        call, at = json.JSONDecoder().raw_decode(text, at)
        calls.append(call)
    return calls


def outside(out: Path) -> list[str]:
    """Paths a tool was pointed at that are not inside the export."""
    work = (out / "work").resolve()
    bad: list[str] = []
    for call in tool_calls(out):
        given = call.get("tool_input", {})
        targets = [given.get("file_path"), given.get("path")]
        if call["tool_name"] == "Glob":
            # Only the fixed part of a pattern can leave the directory.
            targets.append(str(given.get("pattern", "")).split("*")[0])
        bad += [
            f"{call['tool_name']} {target}"
            for target in targets
            if target and not (work / target).resolve().is_relative_to(work)
        ]
    return bad


def clean_env() -> dict[str, str]:
    """No settings inherited from a surrounding Claude Code session.

    ANTHROPIC_* goes too: an API key there would silently bill the API account
    instead of the subscription, and a base URL would change who answers.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC", "OTEL"))}
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    return env


def main(arm: str, package: str, commit: str, out: Path, cap_usd: str = BUDGET_USD) -> int:
    work = out / "work"
    export(commit, work)
    schema = json.loads((HERE / "findings.schema.json").read_text())
    prompt = (HERE / "prompt.md").read_text().format(package=package)
    tools = list(READ_ONLY)
    if arm == "S+":
        prompt = f"{prompt}\n{(HERE / 'self_check.md').read_text()}"
    if arm == "W":
        tools.append("Workflow")
        script = work / "audit.workflow.js"
        script.write_text((HERE / "workflow.js").read_text())
        args = {
            "prompt": prompt,
            "schema": schema,
            "verify": (HERE / "verify.md").read_text().format(package=package),
            "verdictSchema": json.loads((HERE / "verdicts.schema.json").read_text()),
        }
        prompt = (
            f"Call the Workflow tool once with scriptPath {script} and exactly these args. When it "
            "finishes, reply with the single word done. Do no analysis of your own and do not "
            f"repeat its findings.\n\nargs:\n{json.dumps(args)}"
        )
    command = [
        "claude", "--print", "--verbose", "--output-format", "stream-json",
        "--restricted", "--strict-mcp-config",
        "--tools", ",".join(tools), "--allowedTools", ",".join(tools),
        "--settings", json.dumps(log_tools(out / "tools.jsonl")),
        "--model", MODEL, "--effort", EFFORT, "--max-budget-usd", cap_usd,
    ]  # fmt: skip
    if arm != "W":
        command += ["--json-schema", json.dumps(schema)]
    started = time.monotonic()
    with (out / "stream.jsonl").open("w") as stdout, (out / "stderr.txt").open("w") as stderr:
        done = subprocess.run(
            command,
            cwd=work,
            env=clean_env(),
            input=prompt,
            text=True,
            stdout=stdout,
            stderr=stderr,
            timeout=TIMEOUT_S,
            check=False,
        )
    (out / "run.json").write_text(
        json.dumps(
            {
                "arm": arm,
                "package": package,
                "commit": commit,
                "model": MODEL,
                "effort": EFFORT,
                "exit_code": done.returncode,
                "wall_s": round(time.monotonic() - started, 1),
                "command": command,
                "prompt": prompt,
            },
            indent=2,
        )
    )
    (out / "result.json").write_text(json.dumps(collect(out), indent=2))
    return done.returncode


def collect(out: Path) -> dict[str, Any]:
    """What the arm found and what it cost, read from the saved stream.

    Two traps, both met in step 1. A run with a workflow emits TWO result
    events, the first while the agents are still working, with no findings in
    it: only the last counts. And findings relayed by the main agent are not
    the workflow's findings: it turned `>` into `&gt;` inside a quote, which a
    verbatim check would have scored as invented. So they are read from the
    workflow's own output file.
    """
    events = [json.loads(line) for line in (out / "stream.jsonl").read_text().splitlines()]
    results = [e for e in events if e.get("type") == "result"]
    if not results:
        return {"ok": False, "why": "no result event", "findings": []}
    last = results[-1]
    done = [e for e in events if e.get("subtype") == "task_notification"]
    if done:
        source = Path(done[-1]["output_file"])
        saved = out / "workflow_output.json"
        if source.exists():
            saved.write_text(source.read_text())
        try:
            workflow = json.loads(saved.read_text())["result"]
            found, verdicts = workflow["reports"], workflow["verdicts"]
        except OSError, ValueError, KeyError, TypeError:
            # The script threw, so there is no result to read. A failed run,
            # with a real cost, and not the end of the experiment.
            workflow, found, verdicts = {"agents": 3}, [], None
        reports = surviving(found, verdicts)
        whole = len(found) == workflow["agents"] and verdicts is not None
    else:
        reports = [(last.get("structured_output") or {}).get("findings", [])]
        whole = last.get("structured_output") is not None
    return {
        # An arm that lost an agent is a different arm, not a cheaper one.
        "ok": last.get("subtype") == "success" and whole,
        "why": last.get("subtype"),
        "cost_usd": last["total_cost_usd"],
        "model_usage": last["modelUsage"],
        "main_loop_usage": [r["usage"] for r in results],
        "reports": reports,
        "findings": merge(reports),
        "tool_calls": len(tool_calls(out)),
        "outside_the_export": outside(out),
    }


def surviving(
    reports: list[dict[str, Any]], verdicts: list[dict[str, Any]] | None
) -> list[list[dict[str, str]]]:
    """The finders' reports without what the checker rejected.

    A finding with no verdict stays. The checker's job is to refute, and
    forgetting one is not a refutation.
    """
    rejected = {v["id"] for v in verdicts or [] if not v["real"]}
    return [
        [f for rank, f in enumerate(report["findings"]) if f"{n}.{rank}" not in rejected]
        for n, report in enumerate(reports)
    ]


def merge(reports: list[list[dict[str, str]]]) -> list[dict[str, Any]]:
    """Many reports into one list of at most five. The same rule for every arm.

    Findings whose lines overlap in one file are one finding. Most reports
    agreeing comes first, then the best rank any of them gave it. Overlap, not
    equal first lines: step 1's merge compared first lines and spent two of
    five places on `87-89` and `86-90`.
    """
    groups: list[dict[str, Any]] = []
    for index, report in enumerate(reports):
        for rank, finding in enumerate(report[:MAX_FINDINGS]):
            here = spans(finding["lines"])
            for group in groups:
                if group["finding"]["file"] == finding["file"] and any(
                    a <= d and b >= c for a, b in here for c, d in group["spans"]
                ):
                    group["by"].add(index)
                    if rank < group["rank"]:
                        group.update(rank=rank, finding=finding)
                    break
            else:
                groups.append({"finding": finding, "spans": here, "by": {index}, "rank": rank})
    groups.sort(key=lambda g: (-len(g["by"]), g["rank"]))
    return [{**g["finding"], "agreed_by": len(g["by"])} for g in groups[:MAX_FINDINGS]]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2], sys.argv[3], Path(sys.argv[4]).resolve()))
