"""Score findings against the answer key. No model is asked anything."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent

# A finding that cites a whole file overlaps every bug in it. Beyond this many
# lines a range is a guess and cannot hit anything.
MAX_SPAN = 40


@dataclass(frozen=True)
class Bug:
    id: str
    what: str
    fixed_in: str
    at: tuple[tuple[str, int, int], ...]
    contains: str
    says: tuple[str, ...]
    cross_file: bool


@dataclass(frozen=True)
class Task:
    package: str
    commit: str
    bugs: tuple[Bug, ...]


def load(path: Path = HERE / "manifest.toml") -> dict[str, Task]:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    return {
        t["package"]: Task(
            t["package"],
            t["commit"],
            tuple(
                Bug(
                    id=b["id"],
                    what=b["what"],
                    fixed_in=b["fixed_in"],
                    at=tuple((file, start, end) for file, start, end in b["at"]),
                    contains=b["contains"],
                    says=tuple(b["says"]),
                    cross_file=b.get("cross_file", False),
                )
                for b in t["bug"]
            ),
        )
        for t in raw["task"]
    }


def spans(lines: str) -> list[tuple[int, int]]:
    """`86-90, 129-133` is two ranges, not one from 86 to 133."""
    found = re.findall(r"(\d+)(?:\s*[-–—:]\s*L?(\d+))?", lines)
    return [(int(a), int(b or a)) for a, b in found]


def cites(finding: dict[str, Any], bug: Bug) -> bool:
    return any(
        finding["file"].endswith(file) and start <= last and end >= first
        for start, end in spans(finding["lines"])
        if end - start <= MAX_SPAN
        for file, first, last in bug.at
    )


def explains(finding: dict[str, Any], bug: Bug) -> bool:
    return all(re.search(p, finding["mechanism"], re.IGNORECASE | re.DOTALL) for p in bug.says)


def quote_is_real(finding: dict[str, Any], root: Path) -> bool:
    """The quoted line exists in the file cited. Whitespace is not evidence."""
    path = root / finding["file"]
    if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        return False
    squash = re.compile(r"\s+")
    quote = squash.sub("", finding["quote"])
    return bool(quote) and quote in squash.sub("", path.read_text(encoding="utf-8"))


def score(findings: list[dict[str, Any]], task: Task, root: Path) -> dict[str, Any]:
    hits: dict[str, int] = {}
    near: list[dict[str, Any]] = []
    unused = 0
    for rank, finding in enumerate(findings, start=1):
        bug = next((b for b in task.bugs if cites(finding, b) and explains(finding, b)), None)
        if bug is not None:
            hits.setdefault(bug.id, rank)
            continue
        unused += 1
        # One half matched. Listed for a person to read; never scored.
        for b in task.bugs:
            if cites(finding, b) or explains(finding, b):
                half = "lines" if cites(finding, b) else "words"
                near.append({"bug": b.id, "matched": half, "finding": finding})
    return {
        "found": hits,
        "missed": [b.id for b in task.bugs if b.id not in hits],
        "recall": len(hits) / len(task.bugs),
        "near_misses": [n for n in near if n["bug"] not in hits],
        "other_findings": unused,
        "invented_quotes": sum(not quote_is_real(f, root) for f in findings),
    }
