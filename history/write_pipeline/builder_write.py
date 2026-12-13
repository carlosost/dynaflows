"""ARCHIVED 2026-12-13. Not imported, not linted, not tested. See ../README.md.

`build_write_graph` and its edges, from `graph/builder.py`.
Verbatim from commit c8a0e77, which is where it can actually be run.
"""

# ---------------------------------------------------------------------------
# The WRITE pipeline. ADR-023: a separate graph, not a flag on the read one.
# ---------------------------------------------------------------------------

# Both pipelines interrupt at G1 and G2; only this one has a G3.
WRITE_GATE_NODES = ("approve_prompt", "approve_plan", "approve_change")


def after_plan_gate_write(state: WorkflowState) -> str:
    """G2 rejection ends the run before a worktree is cut or an agent spends."""
    gate = state.get("plan_gate")
    if gate is not None and gate.decision is GateDecision.REJECT:
        return END
    return "prepare"


def after_prepare(state: WorkflowState) -> str:
    """A halt in `prepare` must not reach `execute`.

    Without this the run would hand a brief to an agent with no worktree to
    work in, and the agent would edit the USER'S tree -- the one failure this
    whole pipeline is built to prevent. So the check is an edge in the graph
    rather than a guard inside the node: a guard can be forgotten by the next
    node added, an edge cannot.
    """
    return END if state.get("halted") else "execute"


def after_execute(state: WorkflowState) -> str:
    """A halt in `execute` means the agent never ran usefully. Skip the suite.

    Running the tests after an agent that could not be used would take minutes
    to prove that nothing changed, and would produce a verdict about a change
    that does not exist.
    """
    return END if state.get("halted") else "verify"


def build_write_graph(
    checkpointer: Any = None, *, interrupt_before: tuple[str, ...] = ()
) -> Any:
    """G1 -> G2 -> prepare -> execute -> verify -> G3.

    The first four nodes are the SAME objects as the read pipeline's, not
    copies: ADR-023 says everything before G2 is one implementation, and
    sharing the node functions is what makes that true in code rather than in
    a paragraph.
    """
    builder = StateGraph(WorkflowState)
    builder.add_node("enhance_prompt", nodes.enhance_prompt)
    builder.add_node("approve_prompt", nodes.approve_prompt)
    builder.add_node("plan", nodes.plan)
    builder.add_node("approve_plan", nodes.approve_plan)
    builder.add_node("prepare", write_nodes.prepare)
    builder.add_node("execute", write_nodes.execute)
    builder.add_node("verify", write_nodes.verify)
    builder.add_node("approve_change", write_nodes.approve_change)

    builder.add_edge(START, "enhance_prompt")
    builder.add_edge("enhance_prompt", "approve_prompt")
    builder.add_conditional_edges("approve_prompt", after_prompt_gate, ["plan", END])
    builder.add_edge("plan", "approve_plan")
    builder.add_conditional_edges("approve_plan", after_plan_gate_write, ["prepare", END])
    builder.add_conditional_edges("prepare", after_prepare, ["execute", END])
    builder.add_conditional_edges("execute", after_execute, ["verify", END])
    builder.add_edge("verify", "approve_change")
    builder.add_edge("approve_change", END)

    return builder.compile(
        checkpointer=checkpointer,
        interrupt_before=list(interrupt_before),
    )
