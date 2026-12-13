"""Shared fixtures.

Playbook 2.2: the deterministic tier touches no network, no provider and no
filesystem outside tmp. Nothing here reads os.environ or the real .env.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A minimal project root: just the marker file settings.py looks for."""
    (tmp_path / "pyproject.toml").write_text("[project]\nname='t'\n", encoding="utf-8")
    (tmp_path / "config").mkdir()
    return tmp_path


@pytest.fixture
def models_toml(project: Path) -> Path:
    return project / "config" / "models.toml"


def make_playbook() -> Any:
    """A two-section corpus. Real repository class, no filesystem."""
    from dynaflows.contracts.playbook import Chunk
    from dynaflows.playbook.repository import InMemoryPlaybookRepository

    return InMemoryPlaybookRepository(
        [
            Chunk(
                id="c1",
                source_path="p.md",
                heading_path="Playbook > AP-11: Parallel Abstraction",
                anchors=("AP-11",),
                body="Coverage looks healthy but the entry point calls another implementation.",
                tokens=12,
            ),
            Chunk(
                id="c2",
                source_path="p.md",
                heading_path="Playbook > 3.3 Service Integration",
                anchors=("§3.3",),
                body="Idempotency keys on every mutating operation.",
                tokens=8,
            ),
        ]
    )
