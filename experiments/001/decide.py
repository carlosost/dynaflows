"""Step 6: the decision rule, as code, committed before the runs it judges.

    python experiments/001/decide.py <out-dir>

Recall is averaged over the four packages within a repeat, then over repeats.
A repeat counts only if every arm finished on every package.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from statistics import mean
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_arm  # noqa: E402
import runs  # noqa: E402
from score import load, score  # noqa: E402

ARMS = ("S", "S+", "Sxk", "W")
MARGIN = 0.15
CLOSE = 0.05
# 0.15 as a difference of two averages is rarely exactly 0.15 in binary.
EPSILON = 1e-9


def cell(root: Path, package: str, repeat: int) -> dict[str, dict[str, Any]] | None:
    """Each arm's recall and cost for one package and repeat, or None."""
    task = load()[package]

    def good(arm: str, label: str) -> Path | None:
        found = [root / f"{arm}-{package}-{label}{s}" for s in ("", "-retry")]
        return next((p for p in found if runs.read(p)["ok"]), None)

    single = {arm: good(arm, str(repeat)) for arm in ("W", "S+")}
    pool: list[Path] = []
    while (out := good("S", f"{repeat}.{len(pool) + 1}")) is not None:
        pool.append(out)
    if not pool or None in single.values():
        return None

    def row(findings: list[dict[str, Any]], paths: list[Path]) -> dict[str, Any]:
        card = score(findings, task, paths[0] / "work")
        return {
            "recall": card["recall"],
            "found": sorted(card["found"]),
            "cost": sum(runs.cost_of(p) for p in paths),
            "runs": len(paths),
        }

    cells = {arm: row(runs.read(p)["findings"], [p]) for arm, p in single.items() if p}
    cells["S"] = row(runs.read(pool[0])["findings"], pool[:1])
    cells["Sxk"] = row(run_arm.merge([runs.read(p)["findings"] for p in pool]), pool)
    return cells


def table(root: Path) -> list[dict[str, dict[str, float]]]:
    """One entry per complete repeat: each arm's mean recall and total cost."""
    repeats = []
    for repeat in range(1, runs.REPEATS + 1):
        cells = [cell(root, package, repeat) for package in load()]
        whole = [c for c in cells if c is not None]
        if len(whole) == len(cells):
            repeats.append(
                {
                    arm: {
                        "recall": mean(c[arm]["recall"] for c in whole),
                        "cost": sum(c[arm]["cost"] for c in whole),
                    }
                    for arm in ARMS
                }
            )
    return repeats


def decide(repeats: list[dict[str, dict[str, float]]]) -> str:
    """Checked in this order; the first that holds is the answer."""
    if len(repeats) < runs.REPEATS:
        return "INCOMPLETE"
    recall = {arm: mean(r[arm]["recall"] for r in repeats) for arm in ARMS}
    cost = {arm: mean(r[arm]["cost"] for r in repeats) for arm in ARMS}
    sentence_helps = recall["S+"] - recall["S"] >= MARGIN - EPSILON
    sentence_matches_w = recall["W"] - recall["S+"] <= CLOSE + EPSILON and cost["S+"] < cost["W"]
    if sentence_helps and sentence_matches_w:
        return "THE SENTENCE"
    ahead = sum(r["W"]["recall"] > r["Sxk"]["recall"] for r in repeats)
    if recall["W"] - recall["Sxk"] >= MARGIN - EPSILON and ahead >= 2:
        return "ORCHESTRATION PAYS"
    return "STOP"


def main(root: Path) -> int:
    repeats = table(root)
    for n, entry in enumerate(repeats, start=1):
        print(n, "  ".join(f"{a} {v['recall']:.1%} ${v['cost']:.2f}" for a, v in entry.items()))
    print(decide(repeats))
    detail = {p: [cell(root, p, r) for r in range(1, runs.REPEATS + 1)] for p in load()}
    (root / "decision.json").write_text(
        json.dumps({"decision": decide(repeats), "repeats": repeats, "cells": detail}, indent=1)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve()))
