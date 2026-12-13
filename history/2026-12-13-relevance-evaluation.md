# Is dynaflows still worth pursuing? Evaluation of 2026-12-13

**Verdict.** Not as a tool for running workflows or saving tokens: that ground is covered. Yes as a way
to practise LangGraph. The distinctive part is the measurement: known-answer scoring, mechanical
citation checks and an honest cost ledger. **Decision (Carlos, 2026-12-13): pursue the distinctive part,
starting with one small experiment.** Recorded as ADR-028.

Sources were read on 2026-12-13 and will age. No live head-to-head was run; that is what
experiment 001 is for.

## State of the repository that day

- Commit `c8a0e77`, last touched 2026-09-22. 727 tests passed.
- `make check` did **not** pass: 16 ruff errors, 14 unformatted files, 2 mypy errors in
  `executor/agent.py`.
- All five `small`-tier models had zero endpoints on OpenRouter, so the enhancer could not run.
  The mid, mid-high and frontier entries were still listed.
- The planner model had doubled in price ($0.10/$0.60 to $0.20/$1.20 per million tokens).
- `langsmith` was pinned below 0.12; current was 0.16.12. LangGraph 1.3.3 was inside the pin.

## What exists elsewhere

| dynaflows | Now available | Source |
|---|---|---|
| "The mechanism is closed" (charter) | Workflow scripts are files you can read, diff, edit, save and rerun | [Claude Code workflows](https://code.claude.com/docs/en/workflows) |
| Fan-out, synthesis, plan approval, loops, adversarial checks | Built in. Announced 2026-05-28, before this project's first ADR (2026-08-30) | [Announcement](https://claude.com/blog/introducing-dynamic-workflows-in-claude-code) |
| Model per step | Model per stage, Claude models | [Workflows: cost](https://code.claude.com/docs/en/workflows#cost) |
| Cost and trace visibility | Per-agent tokens in `/workflows`; `workflow.run_id` and `agent_id` in telemetry | [Monitoring](https://code.claude.com/docs/en/monitoring-usage) |
| LangSmith tracing | Official Claude Code plugin | [LangSmith docs](https://docs.langchain.com/langsmith/trace-claude-code) |
| ADR-001's rejected option, generated orchestration | Deep Agents runs it in an interpreter, with OpenRouter models | [Dynamic subagents](https://docs.langchain.com/oss/python/deepagents/dynamic-subagents) |
| Sharpen a brief, then approve | Elephant-Goldfish Model: draft with context, review with fresh agents, human approves | [google/elephant-goldfish-model](https://github.com/google/elephant-goldfish-model) |
| Many providers behind coding agents | Claude Code Router | [Repository](https://github.com/musistudio/claude-code-router) |

**Always-on agents** are a different problem: an event inbox, timers, memory, permissions and an outbox
([Anthropic, 2026-11-13](https://claude.com/blog/building-always-on-agents)). dynaflows has none of
these and its charter excludes a server.

## What the research says about the premise

| Finding | Source | Limits |
|---|---|---|
| Parallel coding subagents: about 1 to 5 points more, at up to 3.8x the cost. At equal cost a single agent scored the same or higher. Gains on hard tasks and very long runs. One self-check sentence recovered most of the gain for one model | [arXiv 2611.33893](https://arxiv.org/abs/2611.33893) | Preprint. Builds repositories; does not hunt bugs. The Claude Code part is one run per cell |
| Single agents match or beat multi-agent at equal thinking tokens | [arXiv 2604.02460](https://arxiv.org/abs/2604.02460) | Multi-hop reasoning, not code |
| A team was not statistically better than one agent at equal model calls | [arXiv 2609.04217](https://arxiv.org/abs/2609.04217) | 7B model, not code |
| Detecting missing information and asking beat a standard single agent on underspecified issues | [arXiv 2603.26233](https://arxiv.org/abs/2603.26233) | Simulated user |

None tests **finding real defects in an existing repository at equal cost**. That is the gap
experiment 001 looks at. "None" means none of these four; it was not a systematic literature review.

## Where dynaflows still differed

- Different providers inside one workflow. Anthropic
  [does not support](https://code.claude.com/docs/en/llm-gateway) non-Claude models in Claude Code.
- Editable human gates, and resume from another process. Claude Code workflows take no mid-run input
  and resume only within a session.
- Mechanical citation checks and known-answer fixtures. No equivalent was found in the pages above.
- `claude -p` still drew on subscription limits
  ([Anthropic help](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan),
  page dated 2026-10-30). A change was announced and paused in June 2026, so re-check.

## Corrections made after the first version

The evaluation was first given in conversation. Writing it down exposed three errors in it:

1. It called the code "healthy" because the tests passed. `make check` was failing.
2. It repeated the September result that three workers found 4 of 5 defects against 3 for one, and
   only objected to the cost. The result is weaker than that: single samples, inside observed noise.
   See lessons 1 and 2 in [`README.md`](README.md).
3. It called the enhancer's effect simply unmeasured. A small A/B exists (`briefs/` in the evidence
   archive): two questions, judged by reading. It is too small to support a claim either way.
