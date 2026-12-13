"""Step 3. Is a single agent's score in the range where arms can differ?

    python experiments/001/pilot.py <out-dir> --runs 4 --ceiling 6

Round-robin over packages, so stopping early leaves them even. A run starts only
if its own cap still fits under the ceiling, so the total cannot pass it by more
than the last run's overshoot of its cap. A run whose cost is unknown is charged
at its full cap.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_arm  # noqa: E402
from score import load, score  # noqa: E402

CAP_USD = 1.0


def cost_of(out: Path) -> float:
    try:
        return float(json.loads((out / "result.json").read_text())["cost_usd"])
    except OSError, KeyError, ValueError:
        return CAP_USD


def one(arm: str, package: str, commit: str, out: Path) -> str:
    try:
        run_arm.main(arm, package, commit, out, str(CAP_USD))
    except subprocess.TimeoutExpired:
        return "timed out"
    return "done"


def scored(root: Path) -> list[dict[str, Any]]:
    """Every run on disk, scored now. Scoring is free, so it is never cached."""
    tasks = load()
    rows = []
    for out in sorted(p.parent for p in root.glob("*/result.json")):
        run, result = (json.loads((out / f).read_text()) for f in ("run.json", "result.json"))
        card = score(result["findings"], tasks[run["package"]], out / "work")
        rows.append({"run": out.name, **run, "result": result, "score": card})
    return rows


def main() -> int:
    args = argparse.ArgumentParser()
    args.add_argument("out", type=Path)
    args.add_argument("--arm", default="S")
    args.add_argument("--runs", type=int, default=4)
    args.add_argument("--ceiling", type=float, required=True)
    args.add_argument("--packages", default="")
    given = args.parse_args()
    root = given.out.resolve()
    root.mkdir(parents=True, exist_ok=True)

    tasks = load()
    wanted = given.packages.split(",") if given.packages else list(tasks)
    spent = sum(cost_of(p) for p in root.iterdir() if p.is_dir())
    for n in range(1, given.runs + 1):
        for package in wanted:
            out = root / f"{given.arm}-{package}-{n}"
            if out.exists():
                continue
            if spent + CAP_USD > given.ceiling:
                print(
                    f"STOPPED before {out.name}: ${spent:.2f} spent, ceiling ${given.ceiling:.2f}"
                )
                return 3
            status = one(given.arm, package, tasks[package].commit, out)
            spent += cost_of(out)
            print(f"{out.name} {status} ${cost_of(out):.3f}  total ${spent:.2f}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
