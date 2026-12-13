"""A repeated measurement must reach the provider every time. ADR-022, ADR-028.

`calibrate --runs 3` read the response cache and nothing varied the key, so it
made one provider call and reported it three times. Every "three runs each"
table from September was one sample, and "always found / never found" was a
statement about a cache.

Driven through the real command, the real gateway and a real on-disk cache,
with only the network replaced. A fake gateway could not have caught this: the
defect was in how the real one was constructed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dynaflows import cli
from dynaflows.calibration import fixture_paths
from dynaflows.contracts.calls import CallRequest, RawResponse
from dynaflows.settings import get_settings
from tests.conftest import make_playbook

pytestmark = pytest.mark.deterministic

CONFIG = """
version = "t"
[constraints]
require_structured_outputs = true
enforce_verifier_family_diversity = false
min_context_tokens = 0
[tiers.small]
chain = ["acme/small"]
[tiers.mid]
chain = ["acme/mid"]
[tiers.mid_high]
chain = ["bolt/high"]
[tiers.frontier]
chain = ["cobalt/top"]
"""


# Read from the fixture, so the citation check accepts it.
QUOTE = "\n".join(fixture_paths()[0].read_text(encoding="utf-8").splitlines()[27:33])


class Provider:
    """Counts the calls that would have left the machine."""

    def __init__(self) -> None:
        self.calls = 0

    async def __call__(self, model_id: str, request: CallRequest) -> RawResponse:
        self.calls += 1
        # A DIFFERENT answer each time, citing a real line of the fixture, so a
        # replayed answer is visible in the scores and not only in the count.
        findings = [
            {
                "severity": "high",
                "claim": "the failure is swallowed",
                "file": "broken_client.py",
                "lines": "28-33",
                "quoted_lines": QUOTE,
                "failure": "a 404 and an outage both become None",
                "remediation": "let it raise",
            }
        ] * self.calls
        return RawResponse(
            text=json.dumps(
                {
                    "summary": f"answer {self.calls}",
                    "findings": findings,
                    "context_was_sufficient": True,
                    "missing": [],
                }
            ),
            tokens_in=10,
            tokens_out=5,
        )


@pytest.fixture
def provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Provider:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "models.toml").write_text(CONFIG, encoding="utf-8")
    fake = Provider()
    settings = get_settings({"DYNAFLOWS_HOME": str(tmp_path / "state")}, root=tmp_path)
    monkeypatch.setattr("dynaflows.cli.get_settings", lambda: settings)
    monkeypatch.setattr("dynaflows.gateway.invoker.build_langchain_invoker", lambda _: fake)
    monkeypatch.setattr("dynaflows.playbook.get_playbook_repository", lambda **_: make_playbook())
    return fake


def _calibrate(*args: str) -> str:
    result = CliRunner().invoke(cli.app, ["calibrate", *args])
    assert result.exit_code == 0, result.output
    return " ".join(result.output.split())


def test_three_runs_are_three_provider_calls(provider: Provider) -> None:
    _calibrate("--runs", "3")
    assert provider.calls == 3


def test_each_run_is_scored_on_its_own_answer(provider: Provider) -> None:
    """The provider claims one more finding each time. A replay would leave the
    last run claiming one."""
    assert "3 claimed" in _calibrate("--runs", "3")


def test_a_second_invocation_is_a_new_measurement(provider: Provider) -> None:
    """Not only repeats inside one command. Re-running it later to see whether
    a model drifted would have returned the old answer, and the old score."""
    _calibrate()
    _calibrate()
    assert provider.calls == 2


def test_the_command_says_how_many_calls_it_made(provider: Provider) -> None:
    """The count is printed because its absence is what hid the defect."""
    assert "3 provider call(s)" in _calibrate("--runs", "3")
