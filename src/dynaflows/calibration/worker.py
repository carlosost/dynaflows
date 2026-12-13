"""One model, one file, one objective: what `calibrate` measures. ADR-022.

This was the read pipeline's worker node. The planner, the fan-out and the
synthesis around it are archived (ADR-029); the question it answers here, "can
this model find a defect we know is there", does not need them.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dynaflows.calibration.grounding import Grounding, verify
from dynaflows.calibration.schemas import WORKER_SYSTEM, Finding, WorkerReport
from dynaflows.contracts.calls import CallRequest, CallResult
from dynaflows.contracts.tiers import Tier
from dynaflows.playbook.pack import pack_sections
from dynaflows.store.sources import read_sources

# What the archived `worker_context_budget` derived from a 32,000-token floor. A
# fixture is a few hundred tokens, so nothing here comes near it.
CONTEXT_TOKENS = 21_000

# 4,096, not 2,048: on a reasoning model the thinking counts against this too,
# and one spent 2,297 tokens on it and returned nothing parseable.
MAX_TOKENS = 4_096


@dataclass(frozen=True, slots=True)
class Audit:
    call: CallResult
    grounding: Grounding[Finding]


async def audit(
    gateway: Any, playbook: Any, source: Path, objective: str, anchors: list[str]
) -> Audit:
    """Ask for defects in one file, and check every citation that comes back.

    Raises `DynaflowsError` when no model answered. A caller that measures wants
    that as a failure, not as a run that found nothing.
    """
    rules = playbook.by_anchor(anchors)
    code, _ = read_sources([source.name], source.parent)
    context = pack_sections(rules, code, CONTEXT_TOKENS)
    call = await gateway.call(
        CallRequest(
            tier=Tier.MID,
            system=WORKER_SYSTEM,
            prompt=(
                f"OBJECTIVE\n{objective}\n\n"
                f"INPUTS REQUESTED\n- {source.name}\n\n"
                f"CONTEXT\n{context.text}"
            ),
            schema=WorkerReport,
            max_tokens=MAX_TOKENS,
            label="calibrate",
        )
    )
    # Checked against what the model was shown, after packing.
    shown = [chunk for chunk in (*rules, *code) if chunk.id in context.included_ids]
    return Audit(call, verify(call.payload.findings, shown))
