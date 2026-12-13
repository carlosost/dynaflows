"""Every test file names its tier, or the gate never runs it.

`make test` and CI run `-m deterministic`. A file that forgets the marker is
collected, deselected and reported as nothing at all: 40 tests, including the
ones that check the cost ledger, sat outside the gate until 2026-12-13.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.deterministic

TESTS = Path(__file__).resolve().parents[1]


def test_every_test_file_declares_a_tier() -> None:
    unmarked = [
        str(path.relative_to(TESTS))
        for path in sorted(TESTS.rglob("test_*.py"))
        if not any(
            line.startswith("pytestmark") and ("deterministic" in line or "system" in line)
            for line in path.read_text(encoding="utf-8").splitlines()
        )
    ]
    assert unmarked == [], "these files are skipped by `make test` and by CI"
