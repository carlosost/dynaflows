"""Steps 3 and 5: run arms under a spending ceiling, and score what is on disk.

    python experiments/001/runs.py <out-dir> --ceiling 20 [--already-spent 0.30]

A run starts only if its own cap still fits under the ceiling, so the total can
pass it only by the last run's overshoot of its cap. A run whose cost is unknown
is charged at its full cap.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_arm  # noqa: E402
from score import load, score  # noqa: E402

REPEATS = 3
CAP_USD = {"S": 0.75, "S+": 0.75, "W": 2.0}


class CeilingReached(Exception):
    pass


class CellFailed(Exception):
    """An arm failed twice on one package and repeat."""


def read(out: Path) -> dict[str, Any]:
    try:
        result: dict[str, Any] = json.loads((out / "result.json").read_text())
    except OSError, ValueError:
        return {"ok": False, "findings": []}
    return result


def arm_of(out: Path) -> str:
    return out.name.split("-")[0]


def cost_of(out: Path) -> float:
    return float(read(out).get("cost_usd", CAP_USD[arm_of(out)]))


class Runner:
    def __init__(self, root: Path, ceiling: float, already_spent: float = 0.0) -> None:
        self.root, self.ceiling, self.already_spent = root, ceiling, already_spent
        root.mkdir(parents=True, exist_ok=True)

    @property
    def spent(self) -> float:
        return self.already_spent + sum(cost_of(p) for p in self.root.iterdir() if p.is_dir())

    def once(self, arm: str, package: str, commit: str, label: str) -> Path:
        """One good run. A failed run is repeated once, and a second failure ends
        the cell. Failures are kept on disk and counted in what was spent."""
        for suffix in ("", "-retry"):
            out = self.root / f"{arm}-{package}-{label}{suffix}"
            if not out.exists():
                if self.spent + CAP_USD[arm] > self.ceiling:
                    raise CeilingReached(f"before {out.name}: ${self.spent:.2f} spent")
                with contextlib.suppress(subprocess.TimeoutExpired):
                    run_arm.main(arm, package, commit, out, str(CAP_USD[arm]))
                ok = read(out)["ok"]
                print(
                    f"{out.name} ok={ok} ${cost_of(out):.3f}  total ${self.spent:.2f}", flush=True
                )
            if read(out)["ok"]:
                return out
        raise CellFailed(f"{arm} {package} {label}")

    def cell(self, package: str, commit: str, repeat: int) -> None:
        """One package, one repeat: W, then S until it has cost as much, then S+.

        S runs are added while the money still missing is more than half of what
        one costs, so the total lands as near W's as whole runs allow and favours
        neither side. The first of them is arm S.
        """
        target = cost_of(self.once("W", package, commit, str(repeat)))
        pool: list[float] = []
        while not pool or target - sum(pool) > 0.5 * sum(pool) / len(pool):
            out = self.once("S", package, commit, f"{repeat}.{len(pool) + 1}")
            pool.append(cost_of(out))
        self.once("S+", package, commit, str(repeat))


def main() -> int:
    args = argparse.ArgumentParser()
    args.add_argument("out", type=Path)
    args.add_argument("--ceiling", type=float, required=True)
    args.add_argument("--already-spent", type=float, default=0.0)
    given = args.parse_args()
    runner = Runner(given.out.resolve(), given.ceiling, given.already_spent)
    failed = False
    # Whole repeats first, so stopping early leaves complete ones behind.
    for repeat in range(1, REPEATS + 1):
        for package, task in load().items():
            try:
                runner.cell(package, task.commit, repeat)
            except CellFailed as exc:
                print(f"FAILED TWICE {exc}", flush=True)
                failed = True
            except CeilingReached as exc:
                print(f"STOPPED {exc}, ceiling ${runner.ceiling:.2f}", flush=True)
                return 3
    return 1 if failed else 0


def scored(root: Path) -> list[dict[str, Any]]:
    """Every run on disk, scored now. Scoring is free, so it is never cached."""
    tasks = load()
    rows = []
    for out in sorted(p.parent for p in root.glob("*/result.json")):
        run, result = json.loads((out / "run.json").read_text()), read(out)
        card = score(result["findings"], tasks[run["package"]], out / "work")
        rows.append({"run": out.name, **run, "result": result, "score": card})
    return rows


if __name__ == "__main__":
    sys.exit(main())
