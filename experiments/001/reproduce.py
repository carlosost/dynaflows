"""Make every bug in the answer key happen, in the code as it stood.

    uv run python experiments/001/reproduce.py

A known bug that cannot be made to happen is an opinion. Each check runs in its
own process twice: against an export of the buggy commit, where it must happen,
and of the commit that fixed it, where it must not.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from run_arm import export
from score import load

CHECKS = {
    "P1": """
import pathlib, tempfile
from dynaflows.playbook.store import connect, replace_source
from dynaflows.playbook.chunker import chunk_markdown
root = pathlib.Path(tempfile.mkdtemp())
db, doc = connect(root / "p.db"), root / "a.md"
for text in ("# A\\n\\nzebra\\n", "# A\\n\\nlighting\\n"):
    doc.write_text(text)
    replace_source(db, doc, "a.md", chunk_markdown(text, "a.md"))
bad = db.execute("SELECT count(*) FROM chunks_fts WHERE chunks_fts MATCH 'zebra'").fetchone()[0] > 0
""",
    "P2": """
from dynaflows.playbook.chunker import chunk_markdown
ids = [c.id for c in chunk_markdown("# T\\n\\n## X\\n\\none\\n\\n## X\\n\\ntwo\\n", "a.md")]
bad = len(set(ids)) < len(ids)
""",
    "G1": """
import asyncio, langchain_openai
from types import SimpleNamespace
from pydantic import BaseModel
from dynaflows.contracts.calls import CallRequest
from dynaflows.contracts.tiers import Tier
from dynaflows.gateway.invoker import build_langchain_invoker
class Out(BaseModel):
    v: str
class Chat:
    def __init__(self, **kw): pass
    def with_structured_output(self, schema, include_raw=False, **kw):
        raw = SimpleNamespace(usage_metadata={"input_tokens": 100, "output_tokens": 20}, content="", response_metadata={})
        return SimpleNamespace(ainvoke=lambda *a, **k: self._go(include_raw, raw))
    async def _go(self, include_raw, raw):
        return {"parsed": Out(v="x"), "raw": raw, "parsing_error": None} if include_raw else Out(v="x")
langchain_openai.ChatOpenAI = Chat
s = SimpleNamespace(openrouter_api_key="k", openrouter_base_url="http://x", timeout_seconds=1)
r = asyncio.run(build_langchain_invoker(s)("m", CallRequest(tier=Tier.SMALL, prompt="p", schema=Out)))
bad = r.tokens_in == 0
""",
    "G2": """
from types import SimpleNamespace
from dynaflows.gateway.client import _RETRYABLE
from dynaflows.gateway.invoker import classify
class E(Exception):
    status_code = 402
bad = classify(E()) in _RETRYABLE
""",
    "G3": """
import asyncio
from types import SimpleNamespace
from dynaflows.contracts.calls import CallRequest, RawResponse
from dynaflows.contracts.errors import DynaflowsError, ErrorCode
from dynaflows.contracts.tiers import Tier
from dynaflows.gateway.client import GatewayClient
sent = []
async def invoker(model, request):
    sent.append(model)
    if model != "good":
        raise DynaflowsError.of(ErrorCode.UNKNOWN, "no")
    return RawResponse(text="x", tokens_in=1, tokens_out=1)
registry = SimpleNamespace(chain=lambda tier: SimpleNamespace(chain=("bad1", "bad2", "good")))
g = GatewayClient(registry=registry, invoker=invoker)
asyncio.run(g.call(CallRequest(tier=Tier.SMALL, prompt="p")))
import dataclasses
counted = sum(v for k, v in dataclasses.asdict(g.ledger).items() if k.startswith("calls_"))
bad = len(sent) == 3 and counted == 1
""",
    "C1": """
from dynaflows.contracts.calls import CostLedger
from dynaflows.contracts.state import merge_cost
bad = merge_cost(CostLedger(calls_unpriced=1), CostLedger(calls_unpriced=1)).calls_unpriced != 2
""",
    "C2": """
from dynaflows.contracts.state import ArtifactRef, WorkerResult
fields = {n: ("" if f.annotation is str else 0) for n, f in ArtifactRef.model_fields.items() if f.is_required()}
r = WorkerResult(task_id="t", status="ok", summary="", artifact=ArtifactRef.model_construct(**fields, tokens=0) if "tokens" not in fields else ArtifactRef.model_construct(**fields))
bad = r.produced_something
""",
    "C3": """
import asyncio
from dynaflows.contracts.state import WorkerResult
from dynaflows.graph import nodes
rows = [WorkerResult(task_id=str(i), status="degraded", summary="could not see the code") for i in range(5)]
bad = asyncio.run(nodes.evaluate({"results": rows}))["evaluation"].passed
""",
    "R1": "WORKER\nbad = run(answer='x' * 1300, cite=True) == 'raised'\n",
    "R2": "WORKER\nbad = run(answer='It works like this.', cite=False) == 'ok'\n",
    "R3": """
from types import SimpleNamespace
from dynaflows.contracts.state import cost_delta
from dynaflows.graph.nodes import _merge_delta
r = SimpleNamespace(cache_hit=False, cost_usd=0.1, tokens_in=1, tokens_out=1, fallback_depth=3)
bad = _merge_delta(cost_delta(), r).fallbacks == 0
""",
}

# One `answer` worker, run through the real node with everything around it faked.
WORKER = """
import asyncio, pathlib, tempfile
from types import SimpleNamespace
from dynaflows.contracts.state import PlanTask, initial_state
from dynaflows.contracts.tiers import Tier
from dynaflows.graph import nodes
from dynaflows.graph.prompts import AnswerReport
from dynaflows.store.run_store import RunStore
def run(answer, cite):
    root = pathlib.Path(tempfile.mkdtemp())
    (root / "a.py").write_text("def refill_the_bucket():\\n    return 1\\n")
    obs = [dict(claim="c", file="a.py", lines="1", quoted_lines="def refill_the_bucket():")] if cite else []
    report = AnswerReport(answer="short", examined=["a.py"], observations=obs, context_was_sufficient=True)
    # Set after validation: the fixed contract refuses a long answer up front,
    # and what is being tested is whether the WORKER survives one.
    report = report.model_copy(update={"answer": answer})
    class Gateway:
        registry = None
        async def call(self, request):
            return SimpleNamespace(payload=report, model_id="m", tier=Tier.MID, fallback_depth=0,
                                   tokens_in=1, tokens_out=1, cost_usd=0.0, cache_hit=False)
    task = PlanTask(task_id="t", capability="answer", objective="how does it refill?", inputs=["a.py"])
    config = {"configurable": {"gateway": Gateway(), "store": RunStore(root / "s"), "source_root": root,
                               "playbook": SimpleNamespace(by_anchor=lambda a: [])}}
    try:
        out = asyncio.run(nodes.worker({**initial_state("r", "t", "q"), "task": task}, config))
    except Exception as exc:
        print(type(exc).__name__)
        return "raised"
    return out["results"][0].status
"""


def happens(bug_id: str, commit: str) -> tuple[bool | None, str]:
    """True if the bug happens at that commit, False if not, None if it crashed."""
    code = CHECKS[bug_id].replace("WORKER\n", WORKER) + "\nprint('BAD' if bad else 'FINE')\n"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "export"
        export(commit, root)
        done = subprocess.run(
            [sys.executable, "-c", code],
            env={**os.environ, "PYTHONPATH": str(root / "src"), "PYTHONSAFEPATH": "1"},
            cwd=tmp,
            capture_output=True,
            text=True,
            check=False,
        )
    verdict = {"BAD": True, "FINE": False}.get((done.stdout.split() or [""])[-1])
    return verdict, (done.stdout + done.stderr).strip()[-500:]


def main() -> int:
    """Happens before the fix, and stops happening at it. Both, or it proves nothing."""
    wrong = 0
    for task in load().values():
        for bug in task.bugs:
            before, why = happens(bug.id, task.commit)
            after, why_after = happens(bug.id, bug.fixed_in)
            ok = before is True and after is False
            wrong += not ok
            print(
                f"{'OK ' if ok else 'BAD'} {bug.id} {task.commit}={before} {bug.fixed_in}={after}"
            )
            if not ok:
                print("   ", why, "\n   ", why_after)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
