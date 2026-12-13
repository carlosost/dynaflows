# PROJECT_MEMORY.md — `dynaflows`

**Status:** Seed document. Written before any implementation, per §1.1 of `GENERAL_ENGINEERING_PLAYBOOK.md`.
**Last updated:** 2026-12-13 (rev 17)
**Direction changed 2026-12-13: read ADR-028 and ADR-029 first.** The charter below is the original one and
is kept as written. Both pipelines are archived in `history/`, after an experiment that said to stop building
orchestration (`experiments/001-orchestration-at-equal-cost.md`). Lessons are indexed in `history/README.md`.
**Rule:** append-only for decisions. Superseded ADRs are marked `Superseded`, never deleted.

> **This file is the single source of truth for the architecture.**
>
> One other document describes it: a published HTML page, *Dynaflows Architecture*, at
> `https://claude.ai/code/artifact/c31aa5fc-4349-423e-b8cc-7066d435def4`. It is a **frozen snapshot
> of 2026-08-30** — dated, banner-marked, and deliberately not maintained. It carries the node-map
> diagram and the narrative argument for each decision, which is why it was kept; it is not updated,
> which is why it cannot be trusted against this file.
>
> **Do not edit it, do not sync it, and do not treat anything on it as current.** If a future session
> finds it and is tempted to bring it up to date, the answer is no: two hand-maintained copies of one
> architecture is AP-19 with extra steps. If it ever needs to be current, it gets *generated* from
> this file with a drift check (AP-19 habit 2) — and that generator waits until it has a real reader
> (AP-11).

---

## 0. Project Charter

**Problem.** Claude Code's "dynamic workflows" decompose a large task into parallel sub-agents,
verify their output adversarially, and synthesize a single answer — with checkpointed resume and a
confirmation gate before the fan-out runs. The mechanism is closed. There is no local, inspectable,
cost-controlled implementation an engineer can run against their own model budget and their own
knowledge base.

**What we are building.** `dynaflows` — a Python CLI that reconstructs those orchestration patterns on
LangGraph, one pattern at a time, with full LangSmith tracing, OpenRouter model selection per node,
a human gate before expensive work, and the engineer's own Markdown knowledge base injected as
runtime context.

**Who it is for.** A single senior engineer running high-stakes analysis tasks (audits, migration
planning, design stress-testing) on their own codebase, who needs to see exactly which model made
which decision and what it cost.

**Explicit non-goals.**
- Not a coding agent. `dynaflows` does not edit files in a target repository in Phases 0–5.
- Not a hosted service. Single-process CLI, local SQLite, no server.
- Not a Claude Code replacement. It is a study instrument that happens to be useful.

---

## 1. Architecture Decision Records

**Review status.** ADR-001 (static topology, dynamism in plan data), ADR-003 (routing layer deferred
to Phase 3 because the worker catalogue dominates its taxonomy) and ADR-004 (Phase 1's evaluator is a
structural gate, not an LLM judge) were **reviewed and accepted by Carlos on 2026-09-10**. They were
written as overrides of the originally requested node chain, so the acceptance is recorded here
rather than left implicit — a superseding ADR now has to argue against an accepted decision, not
against an unreviewed proposal.

### ADR-001: The dynamism is in the plan data, not in the graph topology

**Date:** 2026-08-30
**Status:** Accepted

**Context.**
Claude Code's dynamic workflows work by having the model *write orchestration code at runtime* — it
emits a script that spawns N sub-agents with a topology chosen per task. LangGraph does not work this
way. A `StateGraph` is declared and `compile()`d before execution; nodes and edges are fixed from that
point. Reproducing runtime-authored orchestration on LangGraph would require generating Python and
executing it, which is an arbitrary-code-execution surface, not a workflow feature.

Three dimensions of a compiled LangGraph *are* runtime-variable, and together they cover the
observable behaviour of every pattern in the two source articles:

| Runtime-variable dimension | LangGraph mechanism | Which patterns need it |
|---|---|---|
| Fan-out **width** (N decided by data) | `Send` from a conditional edge | Fan-out-and-Synthesize, Adversarial Verification, Generate-and-Filter, Tournament |
| **Path selection** through declared edges | conditional edges | Classify-and-Act |
| **Iteration count** (data-dependent stop) | cycle + stop predicate | Loop Until Done |

**Decision.**
The graph topology is static and declared in source. Everything the Planner "decides" is expressed as
**typed plan data** — a list of tasks, each naming a capability from a pre-registered worker catalog —
not as generated topology. Worker behaviour varies by prompt, model tier, tool grant and injected
context; it does not vary by node identity.

**Consequences.**
- Adding a genuinely new *kind* of work is a code change (register a capability), not a prompt change.
  This is the cost we accept in exchange for a graph that can be tested, traced and reasoned about.
- The worker catalog becomes a load-bearing contract. It is versioned; `plan_hash` in the trace
  includes the catalog version, so a plan can never be compared across incompatible catalogs.
- Any future request to "let the planner invent a new node type" must supersede this ADR and bring a
  sandbox design with it.

**Alternatives considered.**
*Generate-and-exec Python orchestration.* Rejected. This turns the project from a workflow study into
a sandboxing study; the sandbox would be the hardest and least interesting component in the system,
and getting it 95% right is the same as getting it wrong.
*A dynamic sub-graph builder that compiles a fresh graph per run.* Rejected for Phase 1–5: it defeats
checkpoint compatibility (a resumed run must attach to the same compiled graph) and makes traces
non-comparable between runs. Revisit only if the anchor "we need per-run topology" is ever backed by
a task we could not express as plan data.

---

### ADR-002: Phase 1 implements Fan-out-and-Synthesize, and nothing else

**Date:** 2026-08-30
**Status:** Accepted

**Context.**
The articles describe six patterns: Classify-and-Act, Fan-out-and-Synthesize, Adversarial
Verification, Generate-and-Filter, Tournament, Loop Until Done. We build one at a time (project
constraint). The question is which one carries the foundation.

Mapped against the structural machinery each pattern requires:

| Pattern | Send fan-out | State reducers | Concurrency control | Partial-failure handling | Checkpoint pressure | Cycle + stop predicate |
|---|:--:|:--:|:--:|:--:|:--:|:--:|
| **Fan-out-and-Synthesize** | ✅ | ✅ | ✅ | ✅ | ✅ | — |
| Adversarial Verification | ✅ | ✅ | ✅ | ✅ | ✅ | — |
| Generate-and-Filter | ✅ | ✅ | ✅ | ✅ | ✅ | — |
| Tournament | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Loop Until Done | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Classify-and-Act | — | — | — | — | — | — |

Five of six patterns are topological variants of one spine: *a variable-width parallel map, followed
by a barrier, followed by a reduce.* Adversarial Verification is that spine with the previous stage's
output as its map input. Generate-and-Filter is that spine with a filtering reducer. Tournament is
that spine with a pairwise reduce run to a fixpoint. Loop Until Done is that spine inside a cycle.

Classify-and-Act is the outlier: it is a conditional edge and a prompt. It exercises none of the
machinery, and building it first would produce a CLI that looks like it works while none of
requirements 6 (resiliency under concurrency) or 7 (state management under interruption) had been
tested by anything.

**Decision.**
Phase 1 = **Prompt Enhancer → HITL gate → Planner → HITL gate → parallel Workers (`Send`) →
Structural Evaluator → Synthesizer.** Fan-out-and-Synthesize is the Phase 1 pattern. All other
patterns are deferred to Phases 2–5 and are additive to this spine.

**Consequences.**
- The hard failure modes (429 under concurrency, one branch failing among sixteen, malformed JSON at
  scale, checkpoint size growth) are met in Phase 1 rather than retrofitted. This is deliberate: the
  resiliency layer designed under real fan-out pressure is a different and better layer than one
  designed against a single sequential call.
- Phases 2–5 are cheap because the spine already exists. Phase 5 (Generate-and-Filter, Tournament)
  should land in days, not weeks.

**Alternatives considered.**
*Classify-and-Act first, to get a working CLI faster.* Rejected — see the table. It buys a demo and
defers every real risk.

---

### ADR-003: The Routing Layer is deferred to Phase 3, because the worker catalog dominates it

**Date:** 2026-08-30
**Status:** Accepted

**Context.**
The requested workflow shape is Enhancer → **Router** → Planner → Workers → Evaluator → Synthesizer.
Playbook §1.7: some open questions *dominate* others — the answer to A determines what a sensible
answer to B even is, and deciding B first decides A silently.

Here:
- **A:** what capabilities do workers have? (the worker catalog)
- **B:** what classes does the router discriminate between?

These look independent and are not. A router built first must invent its own taxonomy of request
types, and that taxonomy then *becomes* the worker contract by default — the classifier picking the
architecture, which is backwards. Build the catalog first and the router's classes fall out of it
as a projection, testable against a fixed set.

**Decision.**
Phase 1 ships no router. The edge from the plan gate to fan-out is unconditional. The Routing Layer
is Phase 3, after the worker catalog has been shaped by two phases of real use.

**Consequences.**
- Phase 1 runs every request through the full planner path, including trivial ones. This is a known,
  accepted cost — measured in Phase 1 traces, and it produces the data that tells us what the router's
  classes should be.
- Reversal condition: implement the router when traces show ≥30% of runs producing a plan of one task
  (a plan of one is a request that never needed a planner).

---

### ADR-004: Phase 1's evaluator is a structural gate, not an LLM judge

**Date:** 2026-08-30
**Status:** Accepted

**Context.**
The requested shape includes a "Global Evaluator" before synthesis. An LLM judge grading its own
pipeline's output, with no rubric grounded in anything outside the pipeline, is decoration: it
produces a score nobody acts on and adds a top-tier call per run. Worse, playbook AP-19 — a document
(or a metric) that asserts quality the system does not actually have is worse than none, because it
is believed.

**Decision.**
Phase 1's `evaluate` node is a **deterministic structural gate**, no LLM call:
1. Every plan task has exactly one `WorkerResult`.
2. Every result is schema-valid or explicitly `status="failed"`.
3. `failed_count / task_count` is below `EVAL_MAX_FAILURE_RATE` (default 0.34 — placeholder, §4.5).
4. No result is empty-but-ok.

Failing the gate routes to `synthesize` with a `degraded=True` flag that the synthesizer must
surface in its output, not to a silent retry.

The LLM judge arrives in **Phase 2**, as the Adversarial Verification pattern, where it has a real
rubric and a per-task target — and where it comes from a different model family than the worker it
judges (ADR-006).

**Consequences.**
- Phase 1's evaluator is fast, free and fully deterministic — it can be unit-tested in the
  deterministic tier with no mocking of an LLM at all.
- The name `evaluate` is reserved now and its contract widens in Phase 2. Widening is additive:
  `EvaluationReport` gains fields with defaults, per playbook §2.4.

---

### ADR-005: Two human gates; the plan gate is the load-bearing one

**Date:** 2026-08-30
**Status:** Accepted

**Context.**
The requirement specifies a HITL gate on the *enhanced prompt*. That gate is correct and cheap, but
it is not the gate that protects the budget. Approving a well-worded prompt does not tell you that
the planner is about to spawn nineteen workers against the wrong twelve files. Claude Code itself
gates on *what is about to run*, not on the phrasing of the request.

**Decision.**
Two `interrupt()` points:

**Amendment, 2026-09-11 (step 1.5). G2 always interrupts in Phase 1; the cost threshold is deferred.**

The table below says G2 interrupts when `estimated_cost_usd > HITL_PLAN_THRESHOLD_USD`. Implementing
that needs a price per model, which needs the provider catalogue, which is a network round trip the
gate should not take — and a **fabricated** price would make the ledger confidently wrong, which is
worse than visibly incomplete (the same reasoning as `PriceBook` in ADR-010).

So Phase 1 gates every plan, with `--yes-plan` to skip. The gate shows the task list, the anchors
each worker will be given, and an estimated **token** count, which is derivable without a network
call. The USD threshold returns in step 1.8 alongside the price data the measurement pass produces.

| Gate | Node | Payload shown | Default behaviour |
|---|---|---|---|
| **G1 — prompt** | `approve_prompt` | original vs enhanced prompt, diff-highlighted | always interrupts; `--yes-prompt` skips |
| **G2 — plan** | `approve_plan` | task list, per-task capability + model tier + anchors, estimated token & USD cost | interrupts when `estimated_cost_usd > HITL_PLAN_THRESHOLD_USD` (default 0.50) or `--review-plan` |

Both gates accept `approve` / `edit` / `reject`. `edit` returns the human's replacement text (G1) or
an edited task list (G2) and re-enters the same node's downstream path without re-running the LLM.

**Consequences.**
- The `interrupt()` re-execution semantics force a node split (ADR-007). This is not optional.
- G2 rejections are the highest-value training signal the system produces and are captured as
  LangSmith feedback (ADR-009).

---

### ADR-006: Model tier is assigned by fan-out multiplier, and the verifier is family-diverse

**Date:** 2026-08-30
**Status:** Accepted

**Context.**
The intuitive allocation — cheap planner, good workers — is backwards. Cost scales with the fan-out
multiplier; quality risk scales with blast radius. The planner runs once per run and its output
determines the cost and correctness of N worker calls. The worker runs N times and its output is
checked by an evaluator.

**Decision — the cost-asymmetry rule.** Model tier is assigned by *calls-per-run multiplier*, not by
how important the node feels:

| Node | Calls/run | Dominant requirement | Tier |
|---|---|---|---|
| `enhance_prompt` | 1 | instruction-following, latency, strict JSON | **Small** |
| `plan` | 1 | decomposition, schema adherence, judgement | **Frontier** — the one place we do not economize |
| `route` (Phase 3) | 1 | enum classification, latency | **Small** |
| `worker` | **N** | throughput × context; dominates total cost | **Mid**, cost-optimized |
| `verify` (Phase 2) | **N** | adversarial reading | **Mid-high, different family from `worker`** |
| `synthesize` | 1 | long-context aggregation, prose quality | **Mid-high, long context** |

**Decision — the diversity rule.** The verifier must not be the same model family as the worker it
verifies. A same-family verifier shares training data, tokenization and failure modes with the thing
it is checking, and rubber-stamps. The synthesis/verification barrier only works as a structural
guard against self-preferential bias if the two sides are structurally different.

**Decision — capability-homogeneous fallback chains.** Every model in a tier's fallback chain must
support `response_format: {type: "json_schema"}`. A price-ordered chain that degrades to a model
without structured-output support converts a rate-limit into a parse failure — it turns a recoverable
error into a wrong answer. Enforced two ways: `provider.require_parameters: true` on every request,
and a startup capability probe (`dynaflows doctor`) against
`/api/v1/models?supported_parameters=structured_outputs`.

**Decision — model ids are pinned, never floating.** No `:latest`, no auto-router aliases. A silent
upstream model swap invalidates every LangSmith baseline with no error and no log line — AP-05 in its
purest form. Model ids live in `config/models.toml`, one file, versioned, hashed into `plan_hash`.

**AMENDED 2026-09-11 — the selection rule was wrong, and the measurement says so.**

The cost-asymmetry rule above is sound and the way it was *implemented* was not. `models --suggest`
ordered each chain by price ascending, so "Mid, cost-optimized" became "the cheapest paid endpoint
that supports structured outputs" — with nothing anywhere asking whether it could do the work.

Measured on the ADR-022 fixture, five planted defects in 57 lines:

| Model | Tier head | Recall | Claims | Discarded | Cost |
|---|---|---|---|---|---|
| `mistralai/mistral-nemo` | mid | **0/5** | 0 | — | $0.0000 |
| `meta-llama/llama-4-scout` | mid_high | **4/5** | 4 | 0 | $0.0004 |
| `openai/gpt-5.6-luna-pro` | frontier | **4/5** | 6 | 0 | $0.0087 |
| `nex-agi/nex-n2.5-mini:free` | small | error | — | — | $0.0000 |

**The revised rule: capability is a gate, price is the tiebreaker among models that pass it.** A
model with zero recall is not a cheap worker, it is not a worker. Ordering by price first selects
for inability whenever inability is cheapest, which it generally is.

Three further readings of the same table, each closing something that was open:
- **Frontier costs 22× mid_high for identical recall.** The cost-asymmetry rule pointed the right
  way; it just had no data about where the capability floor actually sits. It sits below
  `llama-4-scout`, well under a tenth of a cent per worker call.
- **The prompt was not the constraint.** Two models scored 4/5 on the same prompt that scored 0/5 on
  `mistral-nemo`. The asymmetric-incentive theory recorded in §7 was wrong, and it was recorded as
  the leading suspect — worth keeping for the same reason as the reasoning-budget and `include_raw`
  hypotheses before it.
- **ADR-019's evidence match is not too strict.** Ten claims across three models, zero discarded.
  That §4.5 number is measured and the check is not costing true findings.

**Consequences.**
- Tier→model assignment is configuration, not code. Swapping a tier is a TOML edit plus a
  `dynaflows doctor` run.
- `models --suggest` must not propose a worker model that has not passed calibration. Until it
  enforces that, a fresh `--suggest` re-introduces this exact defect on any new machine.
- ~~The concrete model ids in `models.toml` are placeholders until benchmarked~~ — **the worker tier
  is now measured** (above). The other three tiers remain unbenchmarked: the enhancer, planner and
  synthesizer have no fixture, and "it produced plausible output" is not a measurement.

**Amendment, 2026-09-10 (Phase 0). `config/models.toml` ships with empty chains, on purpose.**

Phase 0 intended to seed each tier with candidate ids. It does not, and the reason is worth keeping.
The provider catalogue could not be reached from the build environment, which left exactly two
options: write ids from memory, or write none. Ids from memory is AP-05 in its purest form — a
renamed or retired id is ignored silently, with no error and no log line, and it invalidates every
baseline recorded against it. A config that is *honestly empty* fails loudly; a config that is
*confidently wrong* does not.

So the tier→model decision moved from a static guess to a command:

- `dynaflows models` lists the live catalogue, already filtered to endpoints that support
  `response_format: json_schema`.
- `dynaflows models --suggest` prints a pasteable TOML block with prices and context lengths.
- `dynaflows doctor` re-validates every configured id against that live list and fails if any has
  disappeared or lost structured-output support.

This makes OQ-01 answerable by running something rather than by asserting something, which is the
§1.3 rule (reject — and choose — with a measurement) applied to configuration. `doctor` reports an
unpopulated registry as **WARN, not FAIL**: "not configured yet" and "misconfigured" need different
actions and must not share a counter (AP-20).

Cost order is explicitly *not* the recommendation `--suggest` makes. Tier assignment follows the
fan-out multiplier, and the verifier's family diversity is a constraint price cannot express; both
are stated in the tool's own output so the next person does not read the cheapest column as advice.

**Amendment 2, same day, after the first real `--suggest` output was pasted into a config.**

Three defects surfaced the moment a human used the command as intended. All three are recorded
because each is a different failure of the same kind — a rule that had never been exercised.

1. **`--suggest` recommended the planner by descending price.** Most expensive is a legacy-premium
   heuristic, not a capability signal, and it proposed a chain whose primary cost $150/$600 per
   million tokens with an 8k-context fallback behind it. Nothing in the provider catalogue measures
   reasoning quality, so the command now **refuses to choose the frontier tier**: it prints
   candidates commented out and says why the decision is not derivable from this data. It also
   excludes `:free` endpoints from the worker tier — those are rate-limited hard, and the worker
   tier is the one that runs N times, so "free" there buys 429s rather than savings. That is OQ-03
   arriving early, from the direction nobody was watching.

2. **The family-diversity rule only checked the verifier's *preferred* model.** A verifier that fell
   back into the worker's family passed silently — precisely when the fallback mattered. The rule now
   compares whole chains.

3. **Context length was not treated as a capability.** ADR-006 required capability-homogeneous
   chains and checked only structured-output support, so an 8k fallback behind a 200k primary was
   legal. It is now checked — with a caveat worth keeping: the first implementation used a *ratio*
   of the primary's context, which made a deliberately large primary flag every ordinary fallback.
   A gate that fires on ordinary work gets disabled, and then nothing is protected (§5.2, Pattern 5).
   It is now an absolute `min_context_tokens` floor, **defaulting to 0 = disabled**, which §4.5
   prescribes directly: implement and test the mechanism, treat the threshold as provisional until
   real traffic sets it. `doctor` reports the disabled state as WARN, never OK — a skipped check must
   not read as a passing one.

---

### ADR-007: Every `interrupt()` lives alone in a pure node

**Date:** 2026-08-30
**Status:** Accepted

**Context.**
LangGraph resumes an interrupted graph by **re-executing the interrupted node from its first line** —
it does not resume at the `interrupt()` call. Any work performed before the `interrupt()` in that node
runs again on every resume. If the enhancer's LLM call and its approval gate share a node, every
resume pays for a second enhancement, and (worse) may show the human a *different* enhanced prompt
than the one they were approving.

**Decision.**
`interrupt()` appears only in nodes that are otherwise pure: they read state, format a payload, call
`interrupt()`, and write the human's answer back. All LLM calls and all side effects happen in a
preceding node whose output is checkpointed before the gate is reached.

```
enhance_prompt   (LLM call, writes state)  →  approve_prompt   (interrupt only)
plan             (LLM call, writes state)  →  approve_plan     (interrupt only)
```

**Implemented 2026-09-10 (step 1.4), and the check this ADR names now exists.**
`scripts/lint_architecture.py` rejects any function that calls `interrupt()` and either `await`s or
calls a known I/O helper; `tests/architecture/test_interrupt_node_purity.py` drives a violating
fixture for each shape, so the rule can fail rather than only pass. The `await` ban is the
load-bearing half — every I/O path in this codebase is async — and the rule exempts nobody, including
the gateway package that ADR-010 does exempt.

The behavioural proof is `test_resuming_does_not_re_run_the_enhancer`: the enhancer call count stays
at 1 across a kill and resume, and the text that proceeds is byte-identical to the text the human was
shown.

**Consequences.**
- Re-execution of a gate node is free and idempotent by construction.
- This rule is testable and therefore enforced: an AST lint in CI rejects any node function that both
  calls `interrupt` and performs I/O. Per AP-19, this ADR names the check that proves it —
  `tests/architecture/test_interrupt_node_purity.py`.

---

### ADR-008: State carries references; artifacts live in a content-addressed run store

**Date:** 2026-08-30
**Status:** Accepted

**Context.**
LangGraph checkpoints the full state at every superstep. With sixteen parallel workers writing raw
model output into state, each superstep serializes and writes every worker's full text to SQLite —
repeatedly, since later supersteps still carry it. Checkpoint size grows with N × output length,
resume gets slower as the run progresses, and SQLite's single-writer model turns the fan-in into a
serialized write storm.

**Decision.**
Worker nodes write a **structured summary plus an `ArtifactRef`** to state. Raw output goes to
`.dynaflows/runs/<run_id>/artifacts/<sha256>.md`. State carries
`ArtifactRef(sha, path, kind, tokens, preview)` where `preview` is capped at 280 characters.

The checkpointer is `AsyncSqliteSaver` at `.dynaflows/state.db` with `PRAGMA journal_mode=WAL`.

**Amendment, 2026-09-10 (step 1.3). Checkpointed types must be registered, or resume dies on an
upgrade.**

Running the skeleton printed, to stderr and only to stderr:

> Deserializing unregistered type `dynaflows.contracts.state.GateOutcome` from checkpoint. **This
> will be blocked in a future version.**

That is AP-05 in its purest form — works today, silently stops working after a dependency upgrade,
no error until it is too late — and the casualty is this ADR's entire promise. Not "some runs fail":
**every checkpoint ever written becomes unreadable**, so no interrupted run can ever be resumed.

Fixed by registering our types with the checkpoint serialiser, and two decisions inside the fix are
worth keeping:

- Registered as **class references**, not `(module, name)` strings. A string list can name a class
  that was renamed or deleted and nothing notices; an import fails on the spot.
- Proven under `LANGGRAPH_STRICT_MSGPACK=true`, which makes the future behaviour the present. A test
  round-trips a full state through a real checkpoint with strict mode on, and an architecture test
  asserts the allowlist covers every Pydantic model and enum defined in the contracts modules — so a
  new state type that nobody registers fails the suite now rather than an upgrade later.

**Consequences.**
- Checkpoint size is bounded by plan size, not by output size.
- The synthesizer must *load* artifacts by ref rather than read them from state. That load is
  budgeted and traced like any other context assembly.
- The run store is the natural place for the "what did this run actually produce" CLI command, and it
  survives `state.db` deletion.
- **Threshold to measure (§4.5):** checkpoint row size at p95, and fan-in write latency at N=4, 8, 16,
  32. WAL + serialized writes is assumed adequate at our scale and is unproven until measured.

---

### ADR-009: Playbook retrieval is anchor lookup first, BM25 second, and never embeddings in Phase 1

**Date:** 2026-08-30
**Status:** Accepted

**Context.**
The runtime knowledge base is `GENERAL_ENGINEERING_PLAYBOOK.md` (~1,700 lines, ~60 leaf sections) plus
an optional Obsidian vault. The reflex is a vector store. Applied to this corpus, that reflex is wrong
on three counts: the corpus is small enough that semantic recall is not the bottleneck; it is
**authored with stable human-readable identifiers** (`AP-01`…`AP-20`, `§1.1`…`§5.4`, `ADR-NNN`) that a
model can name directly; and an embedding index introduces a staleness failure mode plus
nondeterminism into every trace, in a system whose entire value proposition is traceability.

**Decision.**
Three-layer mechanism, in order of priority:

1. **Anchor lookup (primary, deterministic, zero-LLM).** The Planner's output schema requires, per
   task, `playbook_anchors: list[str]`. The planner chooses them from a **catalog** injected into its
   prompt — heading paths + anchor ids + one-line summaries for all sections, ~1.5k tokens, *not* the
   document. One Frontier-tier call therefore routes context for all N workers, and each worker gets an
   exact, reproducible slice. `PlaybookRepository.by_anchor(ids) -> list[Chunk]`.
2. **BM25 search (fallback).** SQLite **FTS5** virtual table over the same chunk rows, ranked with the
   built-in `bm25()`. Zero new dependencies — SQLite is already in the stack for checkpointing.
   Used when the planner names no anchors, and to expand a thin anchor set.
3. **Deterministic packing.** `pack(chunks, budget_tokens) -> ContextPack`: dedupe by chunk id, order
   anchor-hits before search-hits, fill to budget, truncate at paragraph boundaries, always prepend the
   full heading path (`4. Production Readiness > 4.4 Anti-Pattern Catalog > AP-11: …`) so a truncated
   chunk still says what it is. `ContextPack` records `included_ids` and `dropped_ids`, and both go
   into the LangSmith trace — so "what did this node actually see" is answerable from the trace alone.

**Chunking.** Markdown is parsed to an AST (`markdown-it-py`), chunked on **heading structure**, never
on fixed token windows. One chunk per leaf section. Obsidian `[[wikilinks]]` and frontmatter tags are
extracted into an adjacency table for optional 1-hop expansion.

**Index integrity.** `sources(path, file_sha256)` is stored alongside the chunks. `dynaflows index --check`
recomputes and exits non-zero on drift. Wired as a CI step and as a `PostToolUse` hook — this is
playbook AP-19's "generated file plus a drift check makes staleness impossible rather than unlikely."

**Amendment 2, 2026-09-10 — the catalogue is ~4,000 tokens, not ~1,500. The ADR was wrong.**

This ADR asserted the planner catalogue would be "roughly 1.5k tokens, *not* the document". Built and
measured, it is **3,956** — and 6,040 before two redundant columns were removed. AP-19 says a design
document that asserts what the code does not do is worse than one that is missing, because it is
believed; the number is corrected here rather than the code contorted to reach a figure invented
before anything existed.

Measured on 2026-09-10, 84 chunks:

| Source | Chunks | Catalogue tokens |
|---|---:|---:|
| `GENERAL_ENGINEERING_PLAYBOOK.md` | 52 | ~2,497 |
| `PROJECT_MEMORY.md` | 32 | ~1,459 |
| **Total** | **84** | **~3,956** |

Two economies were applied first, and both are worth keeping as rules: a catalogue row lists only
*formal* anchors (`AP-`, `ADR-`, `§`), because a slug restates the heading printed two columns over
and billing twice for one fact is pure waste; and the heading path is trimmed to its last two levels,
because the document title and top-level part are constant across most rows and carry no signal.

**Is ~4k acceptable?** At frontier-tier pricing this is well under a tenth of a cent per planner
call, and 84 lines is scannable. The argument for the catalogue was never that it is small in
absolute terms — it is that it is *bounded and structural* where the corpus is not. That still holds.

**The threshold to watch** (§4.5): the catalogue grows with the PMA, which is append-only by design
and already a third of it. When it becomes a real cost, the lever is to exclude `PROJECT_MEMORY.md`
from the runtime corpus — it is the document the *developer* reads, and the planner may not need
every ADR to route a task. That is a decision to make with data, not now.

**Amendment, 2026-09-10 — the Phase 1 corpus is `docs/` only (resolves OQ-05).**

There is no Obsidian vault to index yet. The wikilink adjacency table and frontmatter-tag filtering
are therefore **not built**: they would have no caller, which is the AP-11 shape this project has
already been bitten by once. Nothing extracts, persists or queries wikilinks (see the 2026-09-13
amendment below — this paragraph used to claim the chunker extracted them, and it never did).

Scope is recorded inside this ADR rather than as a separate record, per §1.3: which corpus is indexed
and how it is indexed would be read together every time, so they are one decision.

**Reversal condition:** a notes tree the user actually wants queried at runtime. At that point the
questions to answer are whether those notes use `[[wikilinks]]` and tags *meaningfully* — an
adjacency table over notes that barely link to each other is dead weight, and FTS5 alone would serve
better.

**Consequences.**
- Retrieval is reproducible: the same plan produces the same context bytes. Two runs that differ can
  be diffed.
- The planner acquires a second responsibility (context routing) and its prompt grows by the catalog.
  Accepted: it is one call at Frontier tier, and it is the cheapest place in the system to make this
  decision well.
- **Negative decision with a reversal condition** (§1.3 — reject with a measurement): no embeddings,
  no vector store. Revisit when either the corpus exceeds **~2,000 chunks**, or trace data shows the
  **anchor-hit rate below 60%** of retrievals — meaning the planner cannot name what it needs and
  genuine semantic recall is the gap.

**Amendment, 2026-09-13 — the false claim about wikilinks, and what it cost.**

The paragraph above said *"The chunker still extracts wikilinks — that is parsing, and it is free."*
**It does not, and never did.** There is no wikilink regex in `chunker.py`. The sentence was written
alongside the decision not to persist an adjacency table and described an intention as a fact. It
appears twice in this document, in this ADR and in §2.4.

AP-19 exists in the playbook because a design document that quietly asserts more than it has is worse
than one that names its holes — and this document violated it, in the paragraph that was being
careful about AP-11. **The rule is not the hard part; noticing you have broken it is.** The claim was
found by an external reader given nothing but this repository and a question about its retrieval
stack, which is the argument for that kind of reading and not for more discipline.

The wikilink extraction stays unbuilt. This amendment corrects the record rather than the code.

**Amendment, 2026-09-13 — the index could return a document the corpus no longer contains.**

ADR-009's case rests on determinism: the same plan retrieves the same bytes, and two runs that differ
can be diffed. That property did not hold, for a reason nothing in this document anticipated.

`replace_source` and `forget_sources` removed a chunk from the external-content FTS5 index with
`VALUES ('delete', ?, '', '', '')`. FTS5 *subtracts* the values handed to `'delete'`; empty strings
subtract nothing, so every posting outlived its chunk. The index grew monotonically and never
shrank. With the current whole-corpus reindex the orphans point at rowids no chunk owns, so
`search`'s JOIN drops them — the visible damage is a query returning fewer rows than it should, and
a document-frequency count that makes bm25's IDF wrong for every affected term. Reindex a single
file, which is the obvious fix for `index_corpus` computing `report.changed` and then rebuilding
everything anyway, and SQLite reuses the freed rowids: the surviving postings then name whatever
occupies them, and a search for a term the corpus no longer contains returns a confident hit on
unrelated text. **The performance fix would have armed the correctness bug**, which is the ordering
lesson here and is now pinned by a test.

Three reasons nothing caught it, each worth more than the bug:
- **`search()` has one production caller** (`cli.py`, behind a flag). Every runtime retrieval goes
  through `by_anchor`. The layer this ADR argues for hardest is the layer that has never run in
  anger, so its corruption had no path to a user.
- **The obvious detector reports the wrong thing.** An anti-join against `chunks_fts` finds nothing:
  querying an external-content FTS5 table reads its rowids from the *content* table, so it reports
  what the chunks say rather than what the index holds. It passes on a corrupt index.
- **`integrity-check` takes a rank argument and the default is the wrong one.** Rank 0 checks the
  index against itself and passes on this fault. Rank 1 cross-checks against the content table.

And rank 1 could not have passed regardless, because `json.dumps` escapes `§` to `§`:
`chunks.anchors` held `§3.3` while the index was fed `§3.3`. External-content FTS5 is *defined*
by those agreeing, so `'rebuild'` produced a different index than incremental indexing did — a second
latent fault, invisible because both spellings happen to retrieve identically under this tokenizer.
`ensure_ascii=False` closes it.

`dynaflows index --check` now reports staleness and inconsistency as two faults with two remedies
(AP-20), and `--rebuild` reconstructs the index for databases written before the fix, which cannot
heal by reindexing.

**This does not change the decision.** FTS5 remains the right layer; the fault was in this project's
use of it, not in the choice. It does change one thing in the reversal condition below: *anchor-hit
rate* is proposed as the trigger for revisiting embeddings, and nothing records anchor-hit rate — so
the condition has never been evaluable. That gap is now listed in §7.

---

### ADR-010: All provider traffic goes through one Gateway module, enforced by lint

**Date:** 2026-08-30
**Status:** Accepted

**Context.**
Playbook §3.1/§3.2: every external dependency is routed through a chokepoint that owns construction,
configuration, tracing, timeouts, retry and fallback. Concurrency limiting in particular cannot live
at the node level: LangGraph's `max_concurrency` bounds *branch* parallelism, but a single node may
make several provider calls, and the provider rate-limits *requests per API key across the process*.
Two different questions need two different limits.

**Decision.**
`src/dynaflows/gateway/openrouter.py` is the sole importer of the HTTP/LLM client. It owns, in order:

1. **Budget check** — per-run USD and token ceilings. Exceeding raises `BudgetExceeded`, which halts
   the graph to a *resumable checkpoint*, not a crash.
2. **Global semaphore** — `asyncio.Semaphore(OPENROUTER_MAX_CONCURRENT)`, per API key, process-global.
   Layered under LangGraph's `max_concurrency`, which stays as the branch-level limit.
3. **Timeout** — `asyncio.wait_for` on every call (§3.3). No unbounded provider call exists.
4. **Retry** — `tenacity`, exponential backoff with full jitter on 429/5xx/timeout, honoring
   `Retry-After`. Max 3 attempts (placeholder, §4.5).
5. **Tier fallback** — on exhausted retries, or 402/model-unavailable, advance to the next
   capability-homogeneous model in the chain. `fallback_depth` is stamped on the trace; a rising
   fallback rate is a leading indicator of a quality regression and is alertable.
6. **Circuit breaker** — K consecutive failures on a model id marks it unhealthy for T seconds and
   skips it in chains.
7. **JSON repair ladder** — (a) `response_format: json_schema` + `require_parameters: true`;
   (b) on `ValidationError`, exactly one repair call at **Small** tier with the validation error
   appended, because repairing JSON is a formatting task, not a reasoning task; (c) on second failure,
   return `status="failed"` — **never raise into the graph.**

**Amendment, 2026-09-10 (step 1.2 implementation). Two corrections and one addition.**

1. **Retry is hand-rolled; `tenacity` is removed from the dependencies.** The ladder needs three
   things at once — honour `Retry-After`, full jitter, and an *injected sleeper* so the deterministic
   tier never actually waits. That is about twenty-five lines written directly and a wrapper fight
   otherwise. `tenacity` was declared in Phase 0 and never imported; a dependency nothing uses is the
   same drift AP-19 describes, so it is gone rather than left as a claim.

2. **A fatal error aborts the chain instead of walking it.** The layer order above says "on exhausted
   retries, advance to the next model", which is right for a rate limit and wrong for a 401. An
   authentication failure, a config error or an exceeded budget is not about *this* model: falling
   through repeats it once per chain entry and reports the last one instead of the real one. With a
   three-model chain in a twelve-way fan-out that is 36 doomed requests before anything says "401".
   `_FATAL = {AUTH_FAILED, CONFIG_INVALID, BUDGET_EXCEEDED}` short-circuits. `UNKNOWN` deliberately
   does *not*: an unrecognised failure might be model-specific, so falling through is the safer
   default. **This was found by a test, not by reasoning** — the assertion was written first and the
   code failed it.

3. **A schema failure does not open the circuit breaker and does not fall through.** The model
   answered; it answered badly. Treating bad output as "the model is down" would take a healthy model
   out of rotation for the cooldown, and layer 8's repair is the right response instead.

**Decision — failures and exclusions are counted apart (AP-20).** Two sinks, two counters, two
thresholds:

| Counter | Meaning | Alertable |
|---|---|---|
| `schema_failure` | The model produced output we could not parse. Something is wrong. | Yes |
| `task_skipped` | The task was well-formed and deliberately not executed (budget cap, circuit breaker, human edit removed it). | No — but the count is a signal |

Merging these would make the failure rate unreadable in both directions.

**Consequences.**
- A worker raising an exception inside a `Send` branch aborts the entire superstep. Therefore: worker
  nodes **must not raise**; they return `WorkerResult(status=ok|degraded|failed)`. This is a hard
  contract, and it is what makes partial failure survivable.
- Enforced by an architectural lint in CI and as a `PostToolUse` hook (playbook §5.2 Pattern 1):
  any import of the provider SDK or `httpx` outside `src/dynaflows/gateway/` fails the build. The check
  that proves this ADR is `tests/architecture/test_gateway_boundary.py` (AP-19 habit 1).

---

### ADR-011: LangSmith is the primary telemetry surface; local JSONL joins to it by run id

**Date:** 2026-08-30
**Status:** Superseded by ADR-030. Was: Accepted

**Context.**
Requirement 2 asks for full traceability of every step, LLM call and state transition. Playbook §4.1
asks for structured logs with a propagated `trace_id`, and three metrics (rate, error rate, latency).
These are the same requirement viewed from two sides.

**Decision.**
`LANGSMITH_TRACING=true` from the first commit, before any workflow node exists. Every node receives a
`RunnableConfig` carrying run-scoped metadata:

```
run_id, thread_id, plan_hash, catalog_version, node, task_id,
model_id, tier, fallback_depth, attempt, playbook_anchors,
context_pack_tokens, context_dropped_ids
```

Gateway calls that are not LangChain runnables are wrapped with `@traceable` so no provider call is
invisible. Local structured logs go to `.dynaflows/runs/<run_id>/run.jsonl` with `trace_id` set to the
LangSmith run id, making local logs joinable to the hosted trace.

Playbook §4.1's three metrics, mapped: **rate** → calls per run per tier; **error rate** →
`schema_failure_rate` and `fallback_rate` (not merged, per ADR-010); **latency** → p50/p95/p99 per
node type.

**Decision — the feedback loop.** Every G2 plan rejection or edit writes LangSmith feedback
(`key="plan_accepted"`, `score=0`, `correction=<the human's edited plan>`). Normal use therefore
produces a labelled planner evaluation dataset at zero marginal cost. This is the single highest-value
observability decision in the project.

**Consequences.**
- The system is unusable without network access to LangSmith in Phase 1. Accepted; a local-only
  tracing backend is an explicit open question (OQ-04), not a Phase 1 requirement.
- Metadata propagation is a contract: a node that drops the config it was handed silently breaks the
  trace. Covered by `tests/architecture/test_config_propagation.py`.

---

### ADR-012: Python 3.14, and the dependency floor is verified by resolution, not by assumption

**Date:** 2026-08-31
**Status:** Accepted

**Context.**
The scaffold arrived pinned to `requires-python = ">=3.14"` via `.python-version`. A runtime pin has
wide blast radius — it decides which wheels exist, which CI images are usable, and whether a
contributor can build the project at all — so it belongs in an ADR (§1.3). The risk with a very new
interpreter is not resolution but **installation**: a tree can resolve and then fail to build because
a transitive dependency has no wheel for the interpreter/arch combination.

Playbook AP-19 habit 3 says to verify claims about the environment by *running* them, because a
negative result has several possible causes and no diagnostic value on its own. So this was run, not
reasoned about.

**Verification performed (2026-08-31, aarch64 Linux, uv 0.12.3).** `uv lock` + `uv sync` on the full
intended tree, then an import and capability probe:

| Package | Resolved | Notes |
|---|---|---|
| `langgraph` | 1.2.11 | `StateGraph`, `Send`, `interrupt`, `Command` all import |
| `langgraph-checkpoint-sqlite` | 3.1.1 | `AsyncSqliteSaver` importable — ADR-008's checkpointer exists |
| `langchain-core` | 1.6.1 | |
| `langchain-openai` | 1.6.0 | OpenRouter is reached through its OpenAI-compatible endpoint |
| `langsmith` | 0.11.2 | |
| `pydantic` | 2.13.5 | |
| `tenacity` | 9.1.4 | ADR-010 retry layer |
| `rich` | 15.0.0 | |
| `typer` | 0.27.2 | |
| `markdown-it-py` | 4.2.0 | ADR-009 chunker |
| `aiosqlite` | 0.22.1 | |
| stdlib `sqlite3` | 3.53.1 | **FTS5 compiled in; `bm25()` available** — ADR-009's retrieval layer needs no new dependency |

56 packages resolved, full sync succeeded, zero source builds required.

**Decision.**
Python 3.14 stands. `.python-version` and `requires-python = ">=3.14"` are kept as the scaffold set
them. All direct dependencies are pinned to exact versions in `uv.lock`, which is committed.

**Consequences.**
- CI must use the same interpreter and the committed lockfile, not a fresh resolve (§4.3 environment
  parity). A CI job that resolves independently is testing a different program.
- The probe above ran on **aarch64 Linux**, not on the target macOS arm64 host. Wheel availability is
  usually identical across those two for this tree, but "usually" is not "verified" — the
  `dynaflows doctor` command re-runs the import probe on whatever host it is executed on, so the claim
  is checked where it matters rather than asserted here.
- Reversal condition: if a dependency the project actually needs turns out to have no 3.14 wheel, the
  floor drops to 3.13 in an amended ADR — it does not get worked around with a source build.

**Alternatives considered.**
*Drop to 3.12 for safety.* Rejected on evidence: the tree installs clean on 3.14, so the caution would
cost the newer interpreter for nothing. This is §1.3's rule — reject with a measurement, and the
measurement is above.

---

### ADR-013: Billed provider calls go through a content-addressed response cache

**Date:** 2026-09-10
**Status:** Accepted — resolves OQ-07

**Context.**
LangGraph writes checkpoints at superstep boundaries, not inside nodes. A worker reads state,
assembles context, calls the provider — 10 to 60 seconds, and money — and returns a result. The
checkpoint recording that result is written *after* the node returns. If the process dies in
between (Ctrl-C, sleep, OOM, a crash in a sibling branch), the provider may have completed and
billed the call while nothing recorded it; on resume LangGraph re-runs the node from its first line
(ADR-007) and calls again. At N=16, a crash three-quarters through re-issues about twelve calls.

Playbook §3.3 requires an idempotency key on every mutating operation. A billed LLM call is mutating
in the sense that matters: an irreversible external effect, and a client that cannot distinguish
"already did this" from "haven't done this."

Three options were considered.

| Option | Mechanism | Assessment |
|---|---|---|
| Provider-side `Idempotency-Key` header | Ask OpenRouter to dedupe | OpenRouter proxies many upstreams; support is per-provider and not a guarantee. Free to send, cannot be relied on. |
| **Local content-addressed cache** | Hash the call, check before, write immediately after | ~50 lines. Shrinks the double-pay window from a whole node to the gap between HTTP response and local INSERT. |
| Nothing | Accept double billing | At the mid tier a 4k-in/1k-out call is ≈$0.0003; a crashed 16-worker run wastes half a cent. |

**Decision.**
The gateway keeps a content-addressed response cache in `.dynaflows/calls.db`.

**The honest justification is not crash-safety.** Half a cent does not buy a subsystem. The cache is
built because it makes the system *developable*: tuning the synthesizer prompt without re-paying and
re-waiting for sixteen worker calls, comparing two evaluator rubrics against fixed worker outputs,
replayable system-tier tests. The measurement that decides it is not "how often will I crash" but
"how many times will I re-run a plan while tuning the nodes downstream of the workers" — dozens, and
most of them on the day something is wrong. Crash-safety is a side effect, and the weaker argument.

Binding details:

1. **Separate database from the checkpointer.** `calls.db`, not `state.db`. Different lifecycle:
   clearing the cache to force fresh calls must never destroy resumable runs.
2. **The key** is `sha256` over a canonical serialization of `model_id`, the full message list, the
   JSON schema, the sampling parameters, `extra_body`, and an explicit `variant: int`. It must NOT
   include `run_id`, `task_id`, `thread_id` or any timestamp, or nothing ever hits.
3. **`variant` is how sampling diversity is requested.** Caching a sampled response and replaying it
   is deliberate — determinism on replay is the feature. Phase 5's Tournament and Generate-and-Filter
   want different outputs from an identical prompt, and they get them by incrementing `variant`, not
   by disabling the cache.
4. **The raw provider response is stored, not a parsed form.** Storing a derived representation
   invites the AP-01 family of defects, where the stored form has already lost something the caller
   needs. Parse on read.
5. **Only validated successes are cached.** A 429, a timeout, or a schema failure that survived the
   repair attempt is never written. Caching a transient error would make it permanent — the worst
   available outcome and an easy mistake.
6. **The write happens in the gateway**, immediately after the response is parsed and validated,
   before returning to the node.
7. **A hit is visible or the cost numbers lie.** Every hit is stamped `cache_hit=true` in the
   LangSmith metadata, and the ledger keeps two counters — `usd_spent` and `usd_avoided` — never
   merged. This is AP-20's shape again: money not spent and money spent are different facts and a
   single number answers neither question.
8. **`--no-cache` exists**, and so does `dynaflows cache clear`.

**Consequences.**
- Two identical worker calls in one plan collapse to one provider call. For workers this is correct
  (same task, same context, same answer). Where it is not wanted, `variant` is the mechanism.
- **Known limitation, recorded rather than solved:** a provider can change the model behind a pinned
  id without changing the id — AP-05's exact shape — and the cache will then serve responses from
  the old behaviour indefinitely. Ids are pinned and `doctor` validates their existence, but neither
  detects a silent behavioural change. `dynaflows cache clear` is the remedy, and it is manual.
- Cache growth is unbounded. No eviction is implemented, because no measurement exists to size one
  (§4.5). Revisit when `calls.db` becomes inconvenient, which is a fact that will announce itself.
- N workers writing cache rows at fan-in put the same pressure on SQLite's single writer as the
  checkpointer does. WAL mode; short transactions; no open transaction across a provider call.

**Alternatives considered.**
*Cache in `state.db` alongside checkpoints.* Rejected: it couples two lifecycles that need to be
cleared independently.
*Skip the cache and rely on the provider header.* Rejected: unverifiable per-provider behaviour is
not a foundation, and it delivers none of the iteration-speed benefit that actually justifies this.

---

### ADR-014: Fan-out width and request concurrency are separate limits

**Date:** 2026-09-10
**Status:** Accepted — resolves OQ-03

**Context.**
OQ-03 was originally framed as "what is `MAX_FANOUT`, and does it derive from the rate limit or the
checkpoint write cost?" The framing contained an error, now corrected: with ADR-010's process-global
semaphore in the gateway, a plan of 32 tasks against a semaphore of 6 runs six in flight and queues
twenty-six. **The rate limit binds the semaphore, not the plan width.** They are different questions.

What actually bounds fan-out width, lowest ceiling first:

| Ceiling | Nature | Status |
|---|---|---|
| Plan quality | A planner emitting 40 tasks for a 6-task problem produces shallow, overlapping tasks | The one that actually bites; not technical |
| Wall clock vs. gate G2 | A 40-minute run turns the human gate into a rubber stamp before walking away | Judgement |
| Checkpoint write throughput | N branches writing pending-writes rows through SQLite's single writer (ADR-008) | **Unmeasured** |
| Cost | At worker-tier prices, N=64 is ≈2 cents | Not binding |

**Decision.**

- `MAX_FANOUT = 12` — the upper bound on `Plan.tasks`, enforced by the schema and stated in the
  planner's prompt.
- `OPENROUTER_MAX_CONCURRENT = 6` — the gateway semaphore, per API key, process-global.
- LangGraph's own `max_concurrency` is set equal to `MAX_FANOUT`, i.e. the graph does not limit.
  The gateway is the single limiter, because the provider rate-limits requests per key across the
  process and only the gateway sees all of them (ADR-010).

Both numbers are **placeholders, not measurements** (§4.5). Twelve is chosen to be wide enough to
exercise every fan-out failure mode — partial failure, real 429s, checkpoint pressure — while
keeping a debug cycle short enough that someone will actually run it twice.

**When a plan exceeds the bound, it is rejected, never truncated.** One re-plan attempt with the
violation stated in the prompt; if the second plan also exceeds, the run stops at G2 and shows the
human. Silently dropping tasks would produce a synthesis that is incomplete without saying so, which
is AP-20's confusion in another costume — a task dropped for capacity and a task that failed are
different facts and must not share a fate.

**Consequences.**
- Rate limits still decide *which models* are viable at the worker tier: an endpoint capped at 20 rpm
  delivers 20 requests per minute regardless of the semaphore, so a 12-task plan spends most of a
  minute waiting. This is the concrete reason `:free` endpoints are excluded from the mid tier.
- Interaction with ADR-013: once a crashed run resumes from cache for free, a wider fan-out becomes
  much less expensive to get wrong. Revisit `MAX_FANOUT` upward only after the cache exists.
- **The measurement that replaces these numbers** is Phase 1 step 1.8: p95 checkpoint write latency
  at fan-in for N = 4, 8, 16, 32, and the observed 429 rate at semaphore 2, 4, 6, 8. Until that runs,
  this ADR states an intention, not a tested property.

---

### ADR-015: LangSmith is a hard dependency; the tracing backend is not abstracted

**Date:** 2026-09-10
**Status:** Superseded by ADR-030. Was: Accepted (negative) — resolves OQ-04

**Context.**
OQ-04 asked whether an offline or local tracing backend is required. Behind it sat a tempting piece
of architecture: a `TracingBackend` protocol with a LangSmith implementation and a local JSONL one,
selected by a factory. It is the kind of abstraction that looks like good design in the abstract.

It has no caller. Nothing in this project needs a second backend, and AP-11 is explicit that an
abstraction whose only exercise is its own test is negative value — maintenance cost plus false
confidence. The prevention form of that anti-pattern is the relevant one here: *refuse to build the
abstraction before its production caller exists.*

There is also a substantive reason, not just a scheduling one. Requirement 2 of this project is that
every step, call and routing decision is traceable. Traceability is not a feature bolted onto the
workflow — it is the reason the workflow is worth building rather than just prompting a model. A
degraded local-only tracing mode would be a second code path that has to be kept true (AP-19) while
delivering a worse version of the product's central claim.

**Decision.**
LangSmith is a hard runtime dependency. `dynaflows doctor` fails without it. There is no
`TracingBackend` protocol, no factory, and no local-only fallback mode. `gateway/telemetry.py` talks
to LangSmith directly.

**Consequences.**
- A run requires network egress to `api.smith.langchain.com`. Prompts and outputs leave the machine.
  This is stated here so it is a known property rather than a discovery.
- The local `run.jsonl` (ADR-011) stays, but as a *join key* to the hosted trace, not as a substitute
  for it. It is not a fallback and must not grow into one by accident.
- **Reversal condition:** a concrete run that must happen without third-party egress — an
  air-gapped environment, or a client whose contract forbids it. Not "we might want it someday."
  When that arrives, this ADR is superseded and the abstraction is built with a caller in hand.

---

### ADR-016: Workers are read-only; dynaflows never writes to a target repository

**Date:** 2026-09-10
**Status:** Accepted (negative) — resolves OQ-06

**Context.**
The charter has said since day one that this is not a coding agent. That statement lived in prose,
with nothing enforcing it — which is AP-19's exact failure shape: a document asserting behaviour the
code does not guarantee, believed until someone checks.

The decision has to be made *before* step 1.6, not after. If a worker may write, the tool grant needs
a sandbox design, a path allow-list, and a rollback story, and all three have to exist before the
first worker node is written. If a worker may not write, the tool grant is trivial. Deciding this
after the worker exists means retrofitting a security boundary around code that was not built for
one, which is the expensive order.

**Decision.**
Workers read and reason. They never create, modify or delete a file in any directory other than
`.dynaflows/` (the run store and databases this tool owns). No worker receives a write tool, a shell,
or a network client other than the gateway.

Outputs reach the user through the synthesizer and the run store. If a user wants a produced artifact
in their repository, they copy it there themselves.

**Consequences.**
- Sandboxing is out of scope for Phases 0–5 entirely. This is the single largest scope reduction in
  the project and the reason Phase 1 is a matter of days rather than weeks.
- The worker tool-grant model in step 1.6 is: the playbook repository (read), the run store (write,
  inside `.dynaflows/` only), and the gateway. Nothing else.
- This ADR is enforceable and therefore must be enforced: step 1.6 adds an architectural lint
  rejecting filesystem-write calls outside `src/dynaflows/store/`, alongside the ADR-010 gateway
  check. An ADR asserting testable behaviour names the test that proves it (AP-19 habit 1);
  `tests/architecture/test_worker_write_boundary.py` is that test, and it is written in step 1.6
  rather than now, because its subject does not exist yet.
- **Amended by ADR-017 (2026-09-11):** "the playbook repository (read)" was incomplete — a worker
  also needs the files the plan names. ADR-017 resolves them at dispatch rather than granting a
  read tool, so the grant above still holds verbatim: a worker receives text, never a tool.
- **Reversal condition:** a task that cannot be expressed as "read, reason, report." Reversing this
  requires a sandbox ADR first, not a code change first.

---

### ADR-017: The plan's `inputs` are resolved once at dispatch, not by the worker

**Date:** 2026-09-11
**Status:** Accepted — amends ADR-016's consequences

**Context.**
ADR-016 grants a worker "the playbook repository (read), the run store (write), and the gateway.
Nothing else." The `analyse` capability, written the same day, says a worker will "read the named
inputs and the retrieved playbook sections." Those two sentences contradict each other, and the
contradiction was invisible until a live plan emitted `inputs: ["src/dynaflows/gateway",
"src/dynaflows/contracts"]` — files no worker could open. Either `inputs` is real or it is
decoration, and a decorative field the planner spends frontier tokens populating is worse than no
field at all.

This is AP-19 caught by execution rather than by review: two documents, each internally consistent,
asserting incompatible things about code that did not exist yet.

**Decision.**
The **graph** resolves `inputs` once, at dispatch, and folds the resulting text into each worker's
context pack alongside the playbook chunks. Workers receive text and nothing else.

**Why not a per-worker read tool.** It is the obvious design and it is worse on four counts: the
path allow-list, symlink-escape check, secrets deny-list and binary/size guard would each have to
hold across N parallel branches instead of one; the token cost per worker becomes unbounded, which
defeats the pack budget that already exists; a read tool is a tool, so ADR-016's grant would need
amending rather than merely clarifying; and the architectural lint that proves ADR-016 gets harder
to write, because "no worker touches the filesystem" is a far easier property to enforce than "every
worker touches the filesystem only within these bounds."

**Consequences.**
- ADR-016's tool grant is **unchanged**. A worker still receives no file tool, no shell and no
  network client. This ADR narrows where a read may happen; it does not add a capability.
- Source text and playbook text compete for one budget, ordered: playbook anchors first (the planner
  chose them deliberately), then source. A tight budget therefore drops source before it drops the
  rules the source is being judged against. `ContextPack.dropped_ids` records what was lost, so a
  worker's blind spot is visible in the trace rather than inferred (ADR-011).
- The read boundary is `src/dynaflows/store/`, which is also the only package permitted to write —
  so ONE lint rule covers both directions of ADR-016 and this ADR.
- A path outside the project root, a symlink leaving it, a file matching the secrets deny-list, and a
  file over the size cap are four different refusals and are reported as four different reasons
  (AP-20). A worker that saw nothing must say why it saw nothing.
- **Reversal condition:** a task that cannot name its inputs in advance — one that must follow a
  reference discovered mid-analysis. That is a real limitation of this design and the honest trigger
  for revisiting it. Reversing requires a tool-grant ADR first, not a code change first.

---

### ADR-018: The planner is shown a source catalogue, and a plan naming a path that does not exist is rejected

**Date:** 2026-09-11
**Status:** Accepted

**Context.**
Live run `w1` produced five tasks, no `inputs`, and one fabricated audit citing four files that do
not exist. The proximate cause was not the worker. **The planner has never been shown what the
repository contains.** It is given the playbook catalogue — 84 lines, 3,956 measured tokens — and
nothing at all about the code it is planning against, so `inputs` has always been guesswork. On
thread `p1` it guessed `src/dynaflows/gateway` and was right by luck; on `w1` it declined to guess
and wrote "verify the package exists" into all five objectives instead, which is a rational response
to being asked to plan blind.

ADR-009 already established the shape of the answer for the playbook: one frontier call reads a
compact catalogue and routes context for all N workers. The code side had no equivalent, and
ADR-017's dispatch-time resolution was therefore machinery with nothing to resolve.

**Decision.**
Two halves, and neither works alone.

1. **The planner is shown a source catalogue**: one line per file — path, size, and the first line of
   its module docstring or first markdown heading — built by the same pruning rules that govern
   reading (`store/sources.py`'s skip list, secret deny-list and text-suffix filter), so the planner
   cannot name a file the resolver would then refuse.
2. **A plan naming a path absent from that catalogue is a violation**, handled by ADR-014's existing
   one-re-plan-then-halt path, with a correction that names the offending path. An `analyse` task
   with no inputs at all is also a violation while `analyse` is the only registered capability,
   because "read the named inputs" with no inputs named is a task with nothing to read.

**Why not a search tool for the planner.** It is the richer design and it costs a tool-calling path
through the gateway, a second place where the filesystem is touched, and a planner whose token
spend is no longer bounded before the call is made. The catalogue is one render, one budget, one
lint exemption — and if it proves insufficient the reversal is additive rather than a rewrite.

**Why the existence check matters more than the catalogue.** The catalogue makes good plans likely;
the check makes bad plans *impossible to execute silently*. A planner that hallucinates a path with
the catalogue in front of it is a real failure mode, and without the check it produces exactly the
`w1` outcome again — refusals at dispatch, a hedging worker, and a run that looks like it ran.

**Consequences.**
- The planner prompt grows. The catalogue is budgeted and **truncation is stated in the prompt**: a
  planner shown a partial tree it believes is complete will confidently plan against files it cannot
  see, which is AP-19 relocated into a prompt. Its size is a §4.5 placeholder until step 1.8.
- Building the catalogue reads every candidate file's first bytes. That is a filesystem traversal at
  plan time, inside `store/`, covered by lint rule 3.
- `PlanTask.inputs` stops being advisory. Requiring it is a **narrowing** and the reversal condition
  is explicit: the first capability that legitimately needs no source — "summarise the playbook's
  position on retries" is the obvious one — removes the empty-inputs rule, not the existence check.
- This does NOT make worker output trustworthy. A worker handed `auth.py` can still cite a line
  number that is not in it. Phase 2's adversarial verification is the designed answer and nothing
  here should be read as a substitute.

---

### ADR-019: Findings are structured and their citations are checked mechanically

**Date:** 2026-09-11
**Status:** Accepted

**Context.**
Two live runs failed in opposite directions and neither was caught by the system.

Run `w1`: workers given no source. One invented `gateway/logger.py`,
`gateway/middleware.py`, `gateway/handlers.py` and `gateway/metrics.py`, cited line numbers in them,
and reported six findings including a HIGH severity one. Run `w2`: workers given real source. Three
of four returned a single sentence — "no issues were found" — and one returned a zero-byte file,
despite a prompt demanding file, line, impact, severity and evidence for every finding.

`WorkerReport.findings` is free text. A prompt can ask for evidence; free text cannot require it.
And "I found nothing" is indistinguishable from "I did not look", which is why `w2` read as a
success and `w1` read as an audit.

The decisive observation: **the graph knows exactly what text each worker was shown.** A citation is
therefore checkable without a model, without a second call, and without judgement — a file either
was in the pack or was not, a line either exists or does not, a quote either appears or does not.
`w1`'s fabrication would have been caught by a string search.

**Decision.**
1. `Finding` is a typed record: `claim`, `file`, `lines`, `evidence` (quoted verbatim),
   `severity`, `remediation`. `WorkerReport` carries `examined` (what it actually read) and
   `findings: list[Finding]`.
2. Source chunks are rendered **with line numbers**, because requiring a line citation from a worker
   that cannot see line numbers is an invitation to invent one.
3. `verify_citations` runs in the worker node, deterministically, and **drops** any finding whose
   file was not in the pack, whose line range is outside the file, or whose evidence does not appear
   in the cited file. Three counters, not one: reported, grounded, dropped (AP-20).

**Consequences.**
- A worker's output is **falsifiable**. It is NOT thereby true: a worker can quote a real line and
  draw a wrong conclusion. Phase 2's adversarial verification is still the answer to that, and
  nothing here should be read as a substitute — this only makes the claims something Phase 2 can
  check cheaply.
- "Nothing found" becomes legible: `examined` non-empty with `findings` empty is a real negative
  result; `examined` empty is a worker that did not look. Today both produce the same sentence.
- **AMENDED 2026-09-11 — the strict match was brittle in a direction nobody predicted.** The
  recorded risk was paraphrase. What actually happened in run `s4` was narrower and stranger: a
  model quoting the first line of a MULTI-line docstring closed it with a delimiter the source does
  not have at that point, and the whole citation was discarded. Five of eight findings died that
  way and every one cited a line that existed. Runs `s3` and `s4` together discarded twelve
  findings; the calibration fixture discarded none, because its quotes were single complete lines.
  A check that rejects everything in one setting and nothing in another is not "too strict" — it is
  wrong in a specific way, and the difference matters because loosening a threshold would not have
  fixed it.
  The match is now line-wise on the alphanumeric CORE of each quoted line, with decoration stripped
  from the quote and never from the file. An invented line still matches nothing; a real line
  survives an added delimiter, a trailing ellipsis or a copied line-number prefix. A quote with no
  line substantial enough to prove anything (`)`, `else:`) is rejected rather than accepted, and
  every substantial line must be present — one true line must not become cover for a false one.
- **A finding that proposes no fix is not a finding.** Run `s4` verified three: real file, real
  lines, verbatim quote, severity `low`, remediation "No remediation needed" — and the synthesis
  dutifully summarised what the code does. Every structural check passed. `Ungrounded.NOT_A_DEFECT`
  now rejects an explicit "nothing to do here", deliberately narrowly: it matches a stated no-op,
  not a short remediation, because a gate that fires on ordinary work gets disabled.
- Line-numbering source chunks costs roughly 10% more context tokens for the same code.
- **Reversal condition:** a capability whose findings are not about a location in a file — a
  cross-file architectural claim is the obvious one. That needs a second finding shape, not the
  removal of this one.

---

### ADR-020: The synthesis is two documents — one computed, one written

**Date:** 2026-09-11
**Status:** Accepted — implements ADR-004's "a degraded synthesis must say so"

**Context.**
ADR-004 required a degraded synthesis to declare itself and left the mechanism open. The obvious
mechanism is to tell the model about the failures and ask it to mention them. That does not work,
for the same reason `w2`'s workers reported "no issues found" in one sentence: a model asked to
describe the limits of its own output will understate them, and there is no way to tell an
understatement from an accurate summary by reading it.

Three further facts now shape this node. Findings are structured and individually verified
(ADR-019), so the synthesizer can be given *claims* rather than four markdown blobs. Findings carry
provenance, so duplicates across workers can be collapsed before the call rather than double-counted
in the prose. And a run can legitimately produce zero grounded findings, in which case there is
nothing to synthesise.

**Decision.**
1. The synthesis artifact is **two documents concatenated**. The first is computed from state —
   tasks run, failed, degraded, findings reported, findings discarded and why. No model touches it.
   The second is written by the model from the verified findings only.
2. Findings are **deduplicated deterministically** before the call, keyed on file plus
   whitespace-normalised evidence, and the task ids that reported each one are kept. Two workers
   finding the same thing is corroboration, and it is a fact worth reporting; it is not two findings.
3. Each finding is given a stable id (`<task_id>#<n>`) and the model's output **cites those ids**. A
   section citing an id that does not exist is dropped, exactly as in ADR-019. The synthesizer is a
   summariser and may not introduce claims.
4. **Zero grounded findings means no model call.** The computed document is the whole answer, and
   paying a frontier model to write prose about an empty list produces confident prose about
   nothing — the `w1` failure at the last step instead of the first.

**Consequences.**
- The user always gets the run's real shape, even when the model call fails, returns nothing, or is
  skipped. The computed half cannot be lost.
- Worker findings must survive to this node. They are written to the run store as JSON beside the
  human-readable report (ADR-008: state carries references, payloads live on disk), and
  `WorkerResult.findings_ref` points at them.
- Corroboration count is surfaced. A finding two independent workers reached is more interesting
  than one, and nothing before this step could say so.
- **This does not make the synthesis correct.** It makes every claim in it traceable to a verified
  finding, which is a different and smaller property.
- **Reversal condition:** a capability whose output is not a list of findings — a narrative
  comparison, say. That needs a second synthesis shape, not the removal of this one.

---

### ADR-021: The context budget is derived, split by kind, and measured at the gate

**Date:** 2026-09-11
**Status:** Accepted — supersedes `WORKER_CONTEXT_BUDGET`

**Context.**
Live run `s1` was the first with structured findings, verified citations and a synthesizer. It
produced nothing, and every layer reported honestly that it had produced nothing. The cause was one
number I invented in step 1.6.

Measured afterwards, on the plan the run actually made: task 1 named seven files totalling **19,979
tokens** of source plus 1,101 tokens of playbook. The budget was **6,000**. The playbook sections
were packed first — by design — and consumed 1,101; `client.py` consumed 4,358; the remaining six
files had 541 tokens to fit into. The worker reported, accurately, that six of its seven inputs were
"not available to this worker", found nothing, and was correctly marked degraded.

Three separate defects, and only the first is the obvious one.

**Decision.**
1. **The budget is derived, not chosen.** `min_context_tokens` in models.toml is a floor the
   operator has already declared and `doctor` already checks. The worker budget is that floor, minus
   what the call itself needs, times a safety fraction — currently 32,000 → 21,000. Raising the
   floor raises the budget, in the place an operator already looks.
2. **Reference and subject get separate shares of it.** Packing the playbook first so that a tight
   budget drops code before the rules the code is judged against sounded careful and was wrong:
   dropping *all* the subject matter to protect the rules is not a trade-off, it is a failure.
   `pack_sections` caps the reference at 25% and gives the subject the rest, including whatever the
   reference did not use.
3. **Gate G2 shows measured context, not an estimate.** `TOKENS_PER_TASK_ESTIMATE = 3_500` multiplied
   by the task count produced "~10,500 tokens estimated" for a plan whose inputs came to 40,000. The
   plan node now builds each task's context through the same resolver the dispatcher uses and records
   the real number per task, with a warning naming any task that exceeds the budget.

**Consequences.**
- One extra read of every named file per run, at plan time. That is the cost of the gate authorising
  the fan-out against a number that means something.
- A task over budget is **not** an error. The worker is shown what fits and told what it did not get,
  and the remedy — split the task, name fewer files — belongs to the human at G2, who can now see it.
- `TOKENS_PER_TASK_ESTIMATE` survives only for the no-input case and is marked superseded.
- **The 25% reference share is itself a placeholder** (§4.5) and is the only judgement call left in
  this decision. It is recorded as one rather than presented as a finding.
- **Reversal condition:** per-model context lengths becoming available in the registry. The floor is
  a lower bound across the whole chain, so a 200k-context model is budgeted as if it were 32k.

---

### ADR-022: A known-answer fixture, because "no findings" is unfalsifiable

**Date:** 2026-09-11
**Status:** Accepted

**Context.**
Run `s2` was the first with the pipeline fully working: real files reached the workers, all three
tasks fitted the budget, two workers returned `ok`. All three reported **zero findings** against the
gateway package.

That result is unfalsifiable as it stands. It has two explanations and the system cannot distinguish
them: the gateway's error handling is genuinely sound, or the workers cannot find a defect. Every
number the run produced is consistent with both, and so is every number it will produce next week.

There is also a specific reason to suspect the second. After `w1`'s fabricated audit the worker
prompt gained "finding nothing is a legitimate result" and "a finding whose citation does not check
out is DISCARDED". Both are correct and together they are an **asymmetric incentive**: claiming
something is risky, claiming nothing is free. That was an over-correction and it is exactly the shape
that produces a quiet, confident, empty report.

**Decision.**
A fixture with deliberately planted defects, a manifest recording where each one is, and a
`dynaflows calibrate` command that runs the **real worker path** against it and reports what was
found, what was missed, and what the citation check discarded.

The defects are planted in ordinary-looking code with no marker a model could read. The manifest
lives beside the fixture and names each defect by line range and kind.

**Consequences.**
- "No findings" becomes falsifiable. A worker that misses a bare `except: pass` is not reporting on
  a clean codebase, and a run of `s2` against a clean package means something only once recall
  against the fixture is known to be non-zero.
- It produces the two §4.5 numbers that have had no measurement behind them: **recall** (planted
  defects found) and the **citation discard rate** (findings rejected as ungrounded). The second is
  the number ADR-019 said would decide whether the evidence match is too strict.
- It is a prompt regression test. Every future change to `WORKER_SYSTEM` can be scored instead of
  argued about, which is the only way to tell a better prompt from a differently-worded one.
- **It measures the worker, not the truth.** A fixture with four planted defects says nothing about
  the defects nobody planted, and 100% recall on it must never be read as "the pipeline finds
  bugs". It is a floor, not a ceiling.
- **Reversal condition:** none. If this turns out not to predict live behaviour, the answer is a
  better fixture, not the removal of the only falsifiable signal in the system.

---

### ADR-023: Two pipelines, divided by whether workers write; capabilities divide the work inside each

**Date:** 2026-09-13
**Status:** Accepted — supersedes the informal "keep `audit`, add `implement`" split

**Context.**
The project was built as a code auditor because that was the stress test. The stated objective is a
development tool with three uses: fix a bug, build a feature, answer a question about the codebase.
**None of the three is an audit.**

The first attempt at structuring this proposed two commands, `audit` and `implement`. That named the
wrong axis. Answering "how does session refresh work here, and would this idea break it?" is
read-only like the auditor and is a *different capability* from finding defects — different prompt,
different output schema, different synthesis. Meanwhile a bug fix and a feature differ from both by
writing to the repository, which changes the topology rather than the wording.

A boolean flag selecting between them was also considered and rejected: it would select a
**topology**, not a behaviour, which is AP-10 with the blast radius of a repository write.

**Decision.**
Two graph shapes, distinguished by exactly one thing — whether workers write — and a capability
catalogue distinguishing work within each.

```
shared front half   enhance (codebase-aware) → G1 → plan → G2

READ pipeline       → N parallel readers → evaluate → synthesize
                      capabilities: answer   (question about the codebase)
                                    analyse  (find defects — the existing auditor)

WRITE pipeline      → one executor → verify (the test suite) → G3 → apply
                      capabilities: implement (bug fix, feature)
                      may end by running the READ pipeline over the resulting diff
```

**Renamed 2026-09-16: "shape" → "pipeline", and "change" → "write".** The original word was
abstract where the thing it names is concrete. Exactly one property divides these two — whether the
run writes files outside `.dynaflows/` — and "read pipeline" / "write pipeline" says that, while
"read shape" / "change shape" made the reader ask what a shape was. Renamed before `dynaflows
change` shipped, because the word would otherwise have reached `--help` and stopped being cheap.

**The three levels of vocabulary, which were never written down and should have been.** Confusing
them is why the original naming survived as long as it did:

| level | what it is | values |
|---|---|---|
| **command** | what the user types | `run`, `change`, `brief`, `index` |
| **pipeline** | the graph the command builds, after the shared front half | read, write |
| **capability** | what ONE worker does inside ONE plan task | `analyse`, `answer`, later `implement` |

So `answer` is a capability, not a pipeline: it is one of the things a worker in the READ pipeline
can be asked to do. The command is what the user wants, the pipeline is what the system will do,
the capability is what a single worker is for. The command name and the pipeline name differ on
purpose — `dynaflows change` builds the WRITE pipeline — because the user names an intent and the
system names a consequence.

Everything before G2 is one implementation, shared as code and not as a conditional path. Each pipeline
is a separate graph and a separate command, so the command names what is about to happen — which
matters when one of them writes.

**Consequences.**
- **`analyse` stops being a workflow and becomes a capability.** The auditor's graph *is* the read
  graph; `answer` reuses fan-out, per-task playbook routing, dispatch-time context resolution, the
  run store and the synthesizer unchanged, swapping `Finding` for an answer schema and keeping the
  citation checker, because "cite the code you are describing" is worth as much in an answer as in a
  defect claim. Nothing is preserved out of sentiment; it is load-bearing for the next thing built.
- **The measured weakness of `analyse` does not transfer to `answer`.** Every number in the
  calibration log concerns finding defects without being told what is wrong. Retrieval and synthesis
  against real citations is a different task with a different failure mode, and is unmeasured.
  It needs its own fixture before any claim is made about it.
- **The write pipeline needs what the read pipeline never did:** ordered tasks (OQ-02, open since Phase 0
  precisely for want of a task a flat parallel map cannot express — this is that task), a verify step
  whose oracle is the project's own test suite, and a failure story where a half-applied change is
  the risk rather than a missing paragraph.
- **ADR-016 is not reversed by this.** The executor shells out to a coding agent in its own process
  with its own permissions, on a brief a human approved at G2. dynaflows still writes only inside
  `.dynaflows/`. That needs its own short ADR when the executor is built; it is a paragraph, not a
  sandbox.
- **The router that picks a pipeline from the request is explicitly NOT part of this** (Phase 3). Three
  commands, chosen by the user, until there is evidence that automatic selection is wanted.
- **Reversal condition:** a capability that both reads and writes within one task, where splitting it
  across the two pipelines loses something. A refactor that must measure before and after is the
  candidate.

---

### ADR-024: `answer` is a capability, not a mode of `analyse`

**Context.** Use case 3 is asking a question about the codebase. The obvious
implementation is to reuse the `analyse` worker with a differently worded objective, and it is
wrong for a reason that is easy to miss until it is written down.

**Decision.** `answer` is a registered capability with its own schema, its own system prompt and
its own substance rule. It shares the citation machinery exactly.

**The reason, which is one rule.** ADR-019's checker drops a grounded claim that merely describes
the code — `Ungrounded.NOT_A_DEFECT`, added after run `s4` produced three findings with real files,
real lines, verbatim quotes and remediation "No remediation needed". That rule is correct for an
audit and **exactly inverted for a question**: "how does the playbook search work" is answered by a
description of working code, and the audit path would discard every correct answer as worthless.

A second reason reinforces it. `Finding` requires `failure`, `severity` and `remediation`. For a
question all three are meaningless, and a model required to fill them either invents them or says
less — which this project measured directly when strict output contracts cut claims per run from
fifteen to three.

**What is shared, and why that is the interesting half.** A fabricated file is fabricated whatever
was asked. An impossible line range is impossible. An invented quote is invented. So `_verify`
takes the substance rule as a parameter and everything else is one implementation: `Cited` is the
Protocol both claim types satisfy, and `Grounding[T]` carries the type through. Run `w1` invented
four filenames and reported a HIGH severity finding about them; the same first check catches that
for an answer.

**Consequences.**
- `CATALOGUE_VERSION` is 2, which is hashed into `plan_hash` — no plan is compared across the
  change.
- The planner chooses between the two from the catalogue text, with no new node and no new graph
  pipeline. ADR-023's division is by whether workers WRITE; both of these read.
- A test asserts `CAPABILITY_IDS == set(CAPABILITY_HANDLERS)`, so a registration without an
  implementation cannot ship (AP-11).
- **`WorkerResult` now carries its `capability`.** It has to: the synthesizer reads stored claim
  rows back and validates them against a model, and it validated everything as `Finding`. An
  observation has no `failure`, so validation raised, a bare `except ... continue` swallowed it,
  and the report said "no verified findings" for a run that verified several — no error, no
  counter, nothing to distinguish it from a worker that found nothing. `Accounting.unreadable`
  counts them now and the computed report calls it a bug in dynaflows rather than a result.
- The synthesizer is told the list holds two kinds of claim and must not convert one into the
  other. Writing an observation up as a problem invents a defect nobody reported.

**Still open.** There is no calibration fixture for `answer`. ADR-022 exists because "no findings"
is unfalsifiable; **"a plausible answer" is unfalsifiable in exactly the same way**, and until a
fixture with known answers exists, this capability's quality is unmeasured. That is the next piece
of work, and it is listed in §7 rather than assumed.


---

### ADR-025: the agent writes in a worktree, not in your tree

**Context.** ADR-023 split the workflow into a read pipeline and a write pipeline, and said the
executor's boundary "needs its own short ADR when the executor is built; it is a paragraph, not a
sandbox." This is that paragraph. The question is narrow: a coding agent is about to edit files,
and something has to decide which files it can reach.

**Decision.** Every change run gets a git worktree at `.dynaflows/work/<run_id>`, on a branch
`dynaflows/<run_id>`, cut from a **resolved HEAD sha** rather than a ref name. The agent runs with
that directory as its working directory. dynaflows itself still writes only inside `.dynaflows/`,
so ADR-016 is preserved literally rather than by argument.

**Why a worktree rather than a copy or a sandbox.** Four properties, and no other option has all
four: a half-applied edit never reaches the user's tree; the diff is `git diff` against the base,
so no bookkeeping of touched files can disagree with what actually changed; abandoning is
`git worktree remove --force`, one command, no orphan branch; and the whole thing already lives
under `.dynaflows/`. A container would add all of that plus an install story, for a boundary that
git already draws.

**The consequence that will surprise someone, so it is measured.** A worktree branches from a
commit. Uncommitted work in the user's tree is not in it. "Fix the bug in the file I'm editing"
would operate on the last committed version and return a diff that silently ignores the edit on
the user's screen. So `create()` records the modified-but-uncommitted paths, and G2 shows them.
Per AP-20 the workspace carries `dirty_checked` separately from an empty `dirty_paths`, because
`adopt()` on resume cannot honestly answer a question about the moment of creation, and a stale
list presented as current is worse than no list.

**What this ADR does NOT authorise.** The agent's own permissions are its own; dynaflows chooses
the working directory and nothing else. There is no claim here that the agent cannot escape the
worktree — it runs as the user, and a determined process can write anywhere the user can. The
worktree is a boundary against *accident*, which is the failure that actually happens, and calling
it a sandbox would be a claim this project cannot back.

**A hole this closed on the way past.** The architecture linter forbade a worker calling
`Path.mkdir` and said nothing about a worker calling `subprocess.run`, which is strictly more
capable. It could not be caught by call name — `run` is an ordinary method name in this repo and
banning it would fire on correct code, which is how a gate gets disabled (§5.2, Pattern 5) — so
`subprocess` is banned by **import**, exempt only inside `executor/`, exactly as ADR-010 bans the
provider SDKs outside `gateway/`. The rule existed for two phases and was noticed only when the
first package with a legitimate need arrived. **A permission you grant is the moment to ask what
was preventing everyone else from taking it.**

The new rule then caught a second caller the same day: `cli.py` spawns the user's `$EDITOR` at a
gate, which is legitimate. The fix was **not** to exempt `cli.py` — a thousand-line module, about
to grow a `change` command, granted the right to spawn anything in order to serve seventy lines
that need it. The seventy lines moved to `src/dynaflows/editing.py` and the exemption is that one
file. **An exception should be the size of the need**; an exception larger than its need is the
allowlist growing a pattern while still looking like a list of names.

**The worktree gets its own environment, and the reason is not performance.** Sharing the
project's `.venv` with the worktree is the obvious saving and it is silently wrong. An editable
install writes an absolute path into a `.pth` file — `.venv/.../dynaflows.pth` contains
`/Users/.../Projects/dynaflows/src` — so a suite run inside the worktree against that venv imports
the package from the **original** source tree. It exercises the user's code rather than the
agent's, passes, and produces a green verdict about a change it never loaded. No error and no
signal anywhere in the output. `uv sync` in the worktree costs seconds against a warm cache; a
green light that does not refer to the change it claims to be about costs the whole feature.

**The oracle compares sets of test ids, not counts.** A suite that was already red stays red, and
"3 failures" before and after can be disjoint sets — a change that broke one test and fixed
another reads as no change at all. So the verdict carries three fields (`newly_failing`,
`newly_passing`, `still_failing`) per AP-20, and `clean` means "nothing that passed now fails"
rather than "the suite is green" — a project with pre-existing failures would otherwise be unable
to accept any change, and a gate nobody can pass is a gate people route around (§5.2, Pattern 5).
When the ids cannot be read at all — collection error, internal crash, missing binary — `parsed`
is False and no comparison is offered, because an empty `newly_failing` from a run that collected
nothing is indistinguishable from a clean change.

**Amendment 2026-09-16 — `--permission-mode` is measured, and round one measured the wrong
thing.** The help text documents six modes and the non-interactive behaviour of none. Round one
gave each mode one task — `git rev-parse --short HEAD` — and three modes passed. That result was
worthless: a read-only git command is very likely auto-allowed, so "the mode completed" meant "the
mode did not need to ask", which is not the question. Round two added a second task per mode that
no allowlist covers (`python3 -c ...`):

| mode | benign | arbitrary |
|---|---|---|
| `acceptEdits` | OK | **silent no-op** |
| `auto` | OK | OK |
| `bypassPermissions` | OK | OK |
| `dontAsk` | silent no-op | not re-run |

**`acceptEdits` does not hang, which is worse than hanging.** It returns in seven seconds, exit 0,
`is_error` false, having refused the command — the refusal appears only in the result text
("Command needs your approval"). A run that reports success with an empty diff is the one failure a
change tool must not have, and a block would at least be loud once the timeout fired. It was caught
by checking the DIFF, not the exit code, which is why `Changes.is_empty` is a first-class outcome
and why `usable` deliberately says nothing about whether the change is correct.

`auto` passed both and is still rejected: it routes through a classifier, so the same command can be
allowed on one run and refused on the next. An **intermittent** silent no-op is the worst version of
the defect above.

`bypassPermissions` is chosen for determinism, not for safety, and this ADR does not pretend
otherwise. The boundary is the worktree, the explicit `disallowed_tools`, and the human approving at
G2 before anything runs. A mode that feels safer while silently skipping work would be theatre paid
for in correctness.

**The rule, which is the third form of one this project keeps meeting.** Round one's task was chosen
for being easy to verify, and that is exactly why it proved nothing — it never exercised the thing
under test. **A probe that cannot fail is not a measurement.** Same shape as AP-11's green-but-never-
runs test, and as the counters that read zero because nothing incremented them.

**Amendment 2026-09-21 — "could not be used" is detected structurally, after prose detection failed
in production.** The executor distinguishes an agent that COULD NOT RUN from one that ran and failed,
because the first needs "log in" and the second needs the agent's own words. The first version matched
`not logged in|please run /login|invalid api key`, written from the one sample seen on 2026-09-16. On
2026-09-21 a live run returned *"Failed to authenticate: OAuth session expired and could not be
refreshed"*, matched nothing, and reached the user as "the agent changed nothing" — true,
uninformative, and pointing at the wrong fix.

The test now asks **whether a model was called at all** (`usage` totals, `modelUsage`): an agent that
tried the task has token usage, one that could not start has none. That is a fact in the payload,
where the wording is a sentence a vendor reworks between versions. The text patterns are kept as a
SECOND signal, because an agent can burn a turn and then hit an auth wall, which structure alone
misses.

One further correction the same day: `spent_nothing` first treated a MISSING `usage` key and a
`usage` reporting zeros as the same fact — AP-20 — so a payload that simply omitted the field was read
as proof no model ran. It now claims `True` only on positive evidence. Absence of evidence used as
evidence of absence fails in the expensive direction: a real task failure reported as "log in", sending
the user to fix a session that was never broken. See AP-23 in the playbook.

**Amendment 2026-09-22 — a run whose agent never started discards its worktree.** An `execute` halt
normally KEEPS the worktree: an agent that ran and failed may have left work worth reading. One that
never started cannot have, and two September runs left empty worktrees and branches on disk with
nothing to clean them up.

**Reversal condition:** a change that must be verified against the user's uncommitted state, where
branching from HEAD loses the thing being fixed.


---

### ADR-026: the approved diff lands in your working tree, unstaged

**Context.** ADR-025 puts the agent's work in a worktree under `.dynaflows/`. That answers where the
change is made and leaves open what becomes of it. The requirement is specific and it came from
using the tool, not from designing it: review the change in VS Code or Cursor, accept some hunks,
reject others, and commit on your own schedule.

**Decision.** At G3, on approval, dynaflows applies the diff to the user's working tree as
**unstaged** changes and stops. The source-control panel of any editor then shows it file by file
and hunk by hunk, which is the review interface the user already has and already trusts. The
worktree is kept, so "what did the agent actually do" stays answerable after the user has edited
its output.

**This amends ADR-016, and the amendment is the narrow part.** ADR-016 says dynaflows never writes
to the target repository, and the architecture linter enforces it. This is one write outside
`.dynaflows/`, and it is scoped by four conditions, all of which must hold: it is a `git apply` of
a patch the human has already seen; it happens only at G3; it happens only after an explicit
approval; and it happens nowhere else in the codebase. The linter exemption is therefore one
function, not one package — the same shape as `editing.py` earning its spawn exemption, and for
the same reason: **an exception should be the size of the need.**

**Why not the alternatives.**
- *Leave it on the branch and let the user merge.* Preserves ADR-016 untouched and was my
  recommendation. It fails the actual requirement: hunk-level accept/reject against a branch you
  have not merged is not something an editor's diff view does well, and "run this git command"
  is the tool handing back the work it was asked to do.
- *Write a `.patch` file.* Safest, most friction, and the friction buys nothing the four
  conditions above do not already buy.

**Consequences.**
- Applying can fail — the user's tree moved under a paused run. A failed `git apply` is a reported
  outcome, not an exception: the branch still exists, and the user is told so.
- `dirty_paths` from ADR-025 becomes load-bearing rather than informational. A change branched from
  HEAD, applied onto a tree with uncommitted edits to the same files, is the conflict case, and G2
  is where it is visible.

**Amendment 2026-09-22 — "already applied" is a third outcome, not a failure.** `git apply --check`
fails identically for two opposite situations: the tree moved and the change now conflicts, or the
change is ALREADY THERE, so the old text git is hunting for is gone — because this patch put the new
text in its place. The first version reported both as the second, and told a user their work was
stranded on a branch while all eight files already carried it.

A REVERSE `--check` separates them: a patch that applies backwards is a patch already applied
forwards. `Applied` therefore carries `already` alongside `ok`, because the advice differs — nothing
was written, and nothing needed to be. Two facts, two fields.

**Also recorded, because the cause was a helper and not this module.** The first live G3 apply failed
with "corrupt patch at line 506" on a 505-line diff. `workspace.git()` strips its output; a patch must
end with a newline, and a blank context line in a diff is a single space — so the strip removed the
trailing newline AND the last blank context lines. `git_raw()` now exists for content. See AP-24.

**Reversal condition:** a user who consistently rejects at G3 and re-runs, which would mean the
review belongs before the apply rather than after it.
---
---

### ADR-027: the brief is checked, not trusted, and a good prompt may pass through untouched

**Date:** 2026-09-21
**Status:** Accepted

**Context.** `ENHANCER_SYSTEM` has said "Preserve the user's intent exactly" and "if the request is
already precise, return it close to unchanged" since it was written. On 2026-09-17 a 200-word request
carrying four explicit constraints came back as one sentence:

> Modify repository.section_map() to enforce a token budget for the planner prompt.

Gone: which levers to use, which not to, the precedent to follow, and — the dangerous one — *"do not
choose a budget value."* Some of it survived into `assumptions`, which is the field that reaches the
HUMAN at G1 and not the agent, so the constraints landed where they did the least good.

The model that did it was a different model from the one that had returned the same class of prompt
byte-identical an hour earlier. **Brief quality tracks model identity, and asking more firmly does not
change that** — which the A/B run of 2026-09-15 had already measured and which this confirmed at cost.

**Decision, two parts.**

**1. A check, not another rule.** `graph/fidelity.py` compares the brief against the RAW prompt and
reports what appears to have been dropped: a large shrink ratio, identifiers/constants/anchors/figures
named in the request and absent from the brief, and sentences carrying a prohibition whose markers did
not survive. The concerns render at G1 **above** the brief, because a brief that dropped a constraint
still reads as a good brief — that is exactly what made the 09-17 run dangerous.

It does NOT reject. A brief that drops something may still be right, and this reads tokens, not
meaning. "Nothing detected" is not "nothing lost". It is evidence for a human, never a verdict.

Deliberately dumb: no model call, no embedding, no similarity score. It runs on every enhancement and
its job is to be a tripwire. A fuzzy check that is usually right is a check nobody believes when it
fires.

**2. `--no-enhance`.** When the user has already written a brief, paying a call for the chance of a
worse one is a gamble with no upside. Three of the five live briefs in September were byte-identical
to the prompt; one was destroyed. The raw prompt becomes the brief verbatim, `relevant_paths` is empty
— honest rather than guessed — and `enhancer_model` is `NOT_ENHANCED`.

**Why no new instruction was added to the prompt.** The prompt already said both things that were
violated. Adding a third sentence asking harder is the move this project keeps proving does not work:
**if you can enforce it, do not ask for it.**

**Consequences.**
- `fidelity_concerns` joins state and the G1 payload; it is `list[str]`, so no checkpoint registration
  is needed.
- The G1 gate gained an ordering constraint: concerns print before paths, assumptions and the model
  line. Anything above them would be read before the reason not to trust what is above it.
- `NOT_ENHANCED` is a named constant in `prompts.py` rather than a literal, because the CLI has to
  recognise it to render the gate honestly — a sentinel only one side knows is a sentinel is a string
  that happens to match today. With no model there is no claimed intent either, so
  `enhancer_intent_claimed` holds the settled value and the gate does not report a disagreement that
  never happened (AP-20).

**Still open.** The `assumptions` field is degrading into process narration — "The request is a work
request, not a question" is not an assumption, it is the enhancer describing its own steps. §7 already
carries "a hedge is accepted as an assumption"; this is a step past it, and it trains the reader to
skip the one field meant to surface real judgement calls.

**Reversal condition:** a fidelity check that fires on briefs a human then approves unchanged, which
would mean it is measuring rewriting rather than deletion.

---

### ADR-028: stop building the workflow tool; measure whether orchestration pays

**Date:** 2026-12-13
**Status:** Accepted. Narrows the charter. Supersedes the Phase 2-5 plan and ADR-023's write half;
ADR-025, ADR-026 and ADR-027 describe archived or retired code.

**Context.** An evaluation against current tools and research
(`history/2026-12-13-relevance-evaluation.md`) found that most of this tool's surface ships natively
in Claude Code, Deep Agents and others, and that published equal-cost comparisons mostly favour a
single agent. The project's own evidence for fan-out does not survive inspection: `calibrate --runs N`
replays the response cache, so the September repeats were one sample each.

**Decision.**
1. The project's purpose is to measure when orchestration is worth its cost on real repositories.
   Known-answer scoring, citation checks and the cost ledger are the product.
2. Experiment 001 runs before any new feature. Its stopping rule is fixed before its full run.
3. The write pipeline moves to `history/write_pipeline/`. The enhancer is retired but stays wired,
   and the read pipeline is frozen, because it is an arm of the experiment.
4. Routing, adversarial verification, loop-until-done and tournament are dropped, not deferred.

**Consequences.** `dynaflows change` is gone, and `resume` refuses its old threads by name. Commit
`c8a0e77` is the last one where everything ran. Seams left in live code are listed in
`history/README.md`.

**Alternatives considered.** *Continue as a tool:* months spent to reach parity. *Delete the old code:*
git keeps it, but nobody looks for a lesson in a deleted file. *Remove the enhancer and planner seams
now:* it would alter the thing about to be measured.

**Reversal condition:** experiment 001 shows orchestration clearly beating one agent at equal cost, in
a form no existing tool provides.

---

### ADR-029: no more orchestration is built here

**Date:** 2026-12-13
**Status:** Accepted, by a rule fixed before the result. Closes ADR-028's question. The read pipeline was
archived the same day.

**Context.** Experiment 001 compared a three-lens workflow with one agent repeated to the same cost, on 11
real bugs this repository later fixed. Both scored 41.7% in all three repeats and found the same four bugs.
The margin required to continue was 15 points. The measured margin was 0.

**Decision.** No orchestration is built in this project. The planner, parallel workers and synthesizer
join the write pipeline in `history/`. What stays is the measuring equipment: the reproduced answer key, the
isolated runner, the scorer and the decision rule in `experiments/001/`. `calibrate` and the citation checker
stay in the package, without LangGraph, which is now installed only to reproduce old bugs.

**Consequences.** ADR-001, ADR-002, ADR-014 and the fan-out reasoning in ADR-006 describe a design that was
measured and did not earn its cost. "Does this beat one agent asked again for the same money?" is the
question any future proposal here answers first.

**Reversal condition:** an experiment of the same form in which orchestration wins by the same margin. The
untested case most likely to do it is work too large for one context.

---

### ADR-030: LangSmith is removed

**Date:** 2026-12-13
**Status:** Accepted. Supersedes ADR-011 and ADR-015.

**Context.** ADR-015 made LangSmith a hard dependency so that a multi-agent run could be traced. ADR-029
archived every such run. What remained was a key that `doctor` demanded and nothing else read, and a check that
was wrong: it reported LangSmith as OK because the service answered, while LangSmith refused every trace with a
403.

**Decision.** No LangSmith key, setting, check or direct dependency. `OPENROUTER_API_KEY` is the only required
variable. The library stays installed because LangChain depends on it, and it does nothing unless the reader's
own shell turns its tracing on.

**Consequences.** Costs and tokens come from the gateway's ledger, and experiment runs keep their own raw output.

**Reversal condition:** something here runs several model calls whose order matters, and reading raw output is
not enough to follow it.

---

## 2. Data Contracts

Written before implementation (§1.4, contract-first). These are the canonical shapes; changes are
additive-only (§2.4) and require an amended ADR.

### 2.1 Graph state

```python
# src/dynaflows/contracts/state.py
from typing import Annotated, Literal, TypedDict
from operator import add


class WorkflowState(TypedDict):
    # --- identity -------------------------------------------------------
    run_id: str
    thread_id: str

    # --- stage 1: enhancement ------------------------------------------
    raw_prompt: str
    enhanced_prompt: str | None
    prompt_gate: GateOutcome | None  # approve | edit | reject

    # --- stage 2: planning ---------------------------------------------
    plan: Plan | None
    plan_hash: str | None
    plan_gate: GateOutcome | None

    # --- stage 3: fan-out ----------------------------------------------
    # Reducer is REQUIRED: parallel Send branches write here concurrently.
    results: Annotated[list[WorkerResult], add]

    # --- stage 4: evaluation / synthesis --------------------------------
    evaluation: EvaluationReport | None
    degraded: bool
    synthesis: ArtifactRef | None

    # --- accounting -----------------------------------------------------
    cost: Annotated[CostLedger, merge_cost]  # custom reducer, monotonic
```

**Invariant.** Any key written by more than one concurrent branch carries a reducer. A key without
one raises `InvalidUpdateError` at runtime under fan-out. `tests/architecture/test_state_reducers.py`
asserts this over the annotated type at import time — it cannot be forgotten.

### 2.2 Plan

```python
class PlanTask(BaseModel):
    task_id: str  # stable, plan-local; used as trace key
    capability: CapabilityId  # MUST exist in the worker catalog
    objective: str  # what this worker must produce
    inputs: list[str]  # file paths / refs, resolved before dispatch
    playbook_anchors: list[str]  # ADR-009 primary retrieval path
    tier_override: Tier | None = None
    depends_on: list[str] = []  # Phase 1: MUST be empty (see OQ-02)


class Plan(BaseModel):
    tasks: list[PlanTask]  # 1..MAX_FANOUT
    rationale: str  # shown at gate G2
    estimated_tokens: int
    estimated_cost_usd: float
```

### 2.3 Worker result

```python
class WorkerResult(BaseModel):
    task_id: str
    status: Literal["ok", "degraded", "failed"]
    summary: str  # <= 1200 chars, goes into state
    artifact: ArtifactRef | None  # raw output, ADR-008
    model_id: str
    tier: Tier
    fallback_depth: int
    tokens_in: int
    tokens_out: int
    cost_usd: float
    error: ErrorEnvelope | None  # typed, never a bare string (§1.4)


class ErrorEnvelope(BaseModel):
    code: Literal[
        "RATE_LIMIT", "TIMEOUT", "SCHEMA_INVALID", "BUDGET_EXCEEDED", "MODEL_UNAVAILABLE", "UNKNOWN"
    ]
    message: str
    attempts: int
```

### 2.4 Playbook index (SQLite, `.dynaflows/playbook.db`)

```sql
CREATE TABLE sources (
    path        TEXT PRIMARY KEY,
    file_sha256 TEXT NOT NULL,
    indexed_at  TEXT NOT NULL
);

CREATE TABLE chunks (
    id           TEXT PRIMARY KEY,     -- sha256(path + heading_path)
    source_path  TEXT NOT NULL REFERENCES sources(path),
    heading_path TEXT NOT NULL,        -- "4. Production Readiness > 4.4 … > AP-11: …"
    anchors      TEXT NOT NULL,        -- JSON array: ["AP-11", "§4.4"]
    tokens       INTEGER NOT NULL,
    body         TEXT NOT NULL
);

CREATE VIRTUAL TABLE chunks_fts USING fts5(
    heading_path, anchors, body,
    content='chunks', content_rowid='rowid',
    tokenize='porter unicode61'
);

-- DEFERRED — not created in Phase 1. See §3 OQ-05 and the AP-11 note below.
-- CREATE TABLE links (       -- Obsidian [[wikilink]] adjacency
--     from_chunk TEXT NOT NULL REFERENCES chunks(id),
--     to_target  TEXT NOT NULL
-- );
```

**AP-11 note.** The `links` table and 1-hop wikilink expansion have **no caller in Phase 1** — the
Obsidian vault is not a Phase 1 input, and OQ-05 is unresolved. Building the table now would produce
a structure exercised only by its own test. It is deferred until the feature that reads it exists.
The chunker does **not** extract wikilinks — an earlier version of this line said it did, which was
false (ADR-009 amendment, 2026-09-13). It also does not persist an
adjacency structure nothing queries.

### 2.5 Response cache (SQLite, `.dynaflows/calls.db`) — ADR-013

```sql
CREATE TABLE calls (
    key           TEXT PRIMARY KEY,  -- sha256(model_id|messages|schema|params|extra_body|variant)
    model_id      TEXT NOT NULL,     -- as requested
    served_by     TEXT,              -- as actually routed; OpenRouter may differ
    variant       INTEGER NOT NULL DEFAULT 0,
    raw_response  TEXT NOT NULL,     -- the provider's JSON, verbatim. Parse on read (ADR-013.4)
    tokens_in     INTEGER NOT NULL,
    tokens_out    INTEGER NOT NULL,
    cost_usd      REAL NOT NULL,     -- what the ORIGINAL call cost; a hit adds this to usd_avoided
    created_at    TEXT NOT NULL
);
```

Only validated successes are written (ADR-013.5). `PRAGMA journal_mode=WAL`.

### 2.6 Cost ledger — two counters, never merged

```python
class CostLedger(BaseModel):
    usd_spent: float = 0.0       # money that left the account
    usd_avoided: float = 0.0     # money a cache hit did not spend
    tokens_in: int = 0
    tokens_out: int = 0
    calls_made: int = 0
    calls_cached: int = 0
```

A single "cost" number answers neither "what did this run cost" nor "what would it have cost cold",
and the G2 estimate needs the second one. AP-20: two facts, two counters.

### 2.7 Repository interface (§3.2, Protocol + factory)

```python
class PlaybookRepository(Protocol):
    def by_anchor(self, anchors: list[str]) -> list[Chunk]: ...
    def search(self, query: str, k: int) -> list[Chunk]: ...
    def catalog(self) -> str: ...  # heading paths + anchors, for the planner prompt
    def source_drift(self) -> list[str]: ...  # paths whose sha changed since indexing


def get_playbook_repository(db_path: Path | None = None) -> PlaybookRepository:
    """Sole construction path. Returns SqlitePlaybookRepository in production,
    InMemoryPlaybookRepository in the deterministic tier."""
```

**Mock target in tests:** `@patch("src.dynaflows.nodes.planner.get_playbook_repository")` — the factory,
never `sqlite3.connect` (§2.2, AP-02).

---

## 3. Open Questions

**IDs are permanent labels. The decision order below is a separate, changing list** (§1.7).
**No ADR numbers are reserved.** Each question records what it *blocks in the code*.

| ID | Question | Blocks | Status |
|---|---|---|---|
| OQ-01 | Which concrete model ids fill each tier in `models.toml`? | `config/models.toml`; the Phase 1 cost baseline | Open — requires measurement, not opinion |
| OQ-02 | Does a plan need intra-plan task dependencies (`depends_on`), or is a flat map sufficient? | `PlanTask.depends_on`; whether fan-out is one superstep or a scheduler | Open — **deliberately deferred, and the trigger was sharpened 2026-09-16.** The original reversal condition ("the first plan where the planner wants task B to consume task A's output") is too easy to satisfy on paper: ADR-023 asserted the write pipeline was that task, and it is not. The executor invokes a coding agent that is **itself** a planner and executor with its own task list, its own iteration and its own ability to run tests between steps. Decomposing a change into ordered dynaflows tasks means building a worse planner than the one already inside the process being called, and discarding the agent's context at every boundary. New reversal condition: **a single change exceeds what one agent session can hold — context exhaustion or budget — and must be split into stages that each verify independently.** That is a condition you hit and notice, not one you argue about. |
| OQ-03 | What is `MAX_FANOUT`, and does it derive from the rate limit or the checkpoint write cost? | `Send` dispatch; the G2 cost estimate | **Resolved 2026-09-10 → ADR-014.** The framing was wrong: the rate limit binds the semaphore, not the plan width. 12 and 6, both provisional. |
| OQ-04 | Is an offline/local tracing backend required, or is LangSmith a hard dependency? | `gateway/telemetry.py` abstraction — or its absence | **Resolved 2026-09-10 → ADR-015.** Hard dependency; no abstraction. |
| OQ-05 | Does the Obsidian vault need frontmatter-tag filtering, or are wikilinks + FTS5 enough? | `links` table usage; `PlaybookRepository.search` signature | **Resolved 2026-09-10 → ADR-009 amendment.** No vault yet; `docs/` only, adjacency deferred. |
| OQ-06 | Should `dynaflows` ever write to the target repository, or stay read-only? | The tool-grant model for workers; the entire sandboxing question | **Resolved 2026-09-10 → ADR-016.** Read-only. Sandboxing out of scope. |
| OQ-07 | Do worker provider calls need an idempotency key, or is checkpoint granularity sufficient to prevent double-billing on crash-resume? | `gateway.call()` signature; whether `WorkerResult` is written before or after the superstep commits | **Resolved 2026-09-10 → ADR-013.** Content-addressed cache in the gateway. Note the accepted reasoning is iteration speed, not crash cost. |

**Decision order (current, and it has already been corrected once):**

`OQ-07 ✓ → OQ-01 → OQ-03 ✓ → OQ-02 → OQ-06 ✓ → OQ-05 ✓ → OQ-04 ✓`

**Remaining: OQ-01 and OQ-02 — and neither is answerable by deciding.** OQ-01 needs the step 1.8
measurement; OQ-02 needs a real task that a flat map cannot express. Both have reversal conditions
recorded above. Nothing in Phase 1 is blocked by either.

*Re-ordering note (2026-08-30).* The initial order put OQ-01 (model ids) first, because it feels like
the foundational choice. It is not: **OQ-03 dominates it.** `MAX_FANOUT` determines the requests-per-
minute envelope, which determines which providers are viable at the worker tier at all — a model that
is excellent and rate-limited to 20 rpm is not a worker-tier candidate at N=32 no matter how good it
is. Choosing models first would have silently decided the fan-out ceiling by picking a rate limit.
Recording the correction here rather than only the final order, per §1.7.

Similarly, OQ-06 must precede OQ-05: whether workers can write determines what "context" even means,
and therefore what the retrieval layer is for.

*Third re-ordering (2026-09-10, after Phase 0 shipped a gateway design).* **OQ-03 is demoted; it
does not dominate OQ-01 as strongly as claimed.** The original argument was that `MAX_FANOUT` sets
the requests-per-minute envelope and therefore decides which models are viable at the worker tier.
That is only true without a concurrency limiter. ADR-010 puts a process-global semaphore in the
gateway, so a wide fan-out **queues** rather than exceeding the rate limit — plan width and request
concurrency are separate knobs. Rate limits still constrain the *semaphore*, and still rule out
`:free` endpoints for a tier that runs N times, so the coupling is real; it is just not dominating.
The correction is recorded rather than quietly applied, because a re-ordering justified by an
argument that turned out to be weak is exactly the thing a future reader needs to see.

*Second re-ordering (2026-08-31, found during the pre-implementation verification pass).* **OQ-07
leads.** Playbook §3.3 requires an idempotency key on every mutating operation, and a billed provider
call is a mutating operation — retrying one after a crash charges twice. The answer determines the
`gateway.call()` signature, which every node depends on, and it determines whether `WorkerResult` is
written before or after the superstep commits. Deciding `MAX_FANOUT` first would have set the
crash-exposure window without ever asking whether re-execution is safe.

---

## 4. Feature Log

| Feature | Spec file | Phase | Status |
|---|---|---|---|
| F-00 Foundation, doctor, model registry | `memory/features/feature-00-foundation.md` | 0 | **Done** (2026-09-10) |
| F-01 Playbook indexer + repository | `memory/features/feature-01-playbook-index.md` | 1 (step 1.1) | **Done** (2026-09-10) |
| F-02 Prompt enhancer + gate G1 | `memory/features/feature-02-enhancer.md` | 1 (step 1.4) | **Done** (2026-09-10) |
| F-03 Planner + gate G2 | `memory/features/feature-03-planner.md` | 1 (step 1.5) | **Done** (2026-09-11) |
| F-12 Graph skeleton, state contract, resume | `memory/features/feature-12-graph-skeleton.md` | 1 (step 1.3) | **Done** (2026-09-10) |
| F-04 Fan-out workers + resiliency | `memory/features/feature-04-fanout.md` | 1 | Built and run live. Archived (ADR-029) |
| F-11 Gateway response cache (ADR-013) | `memory/features/feature-11-call-cache.md` | 1 (step 1.2) | **Done** (2026-09-10) |
| F-05 Structural evaluator + synthesizer | `memory/features/feature-05-synthesis.md` | 1 | Built and run live. Archived (ADR-029) |
| F-06 Rich terminal UX + resume | `memory/features/feature-06-cli-ux.md` | 1 | Not started |
| F-07 Adversarial verification | — | 2 | Dropped (ADR-028) |
| F-08 Routing layer | — | 3 | Dropped (ADR-028) |
| F-09 Loop Until Done | — | 4 | Dropped (ADR-028) |
| F-10 Generate-and-Filter, Tournament | — | 5 | Dropped (ADR-028) |
| Write pipeline (`dynaflows change`) | — | — | Archived in `history/write_pipeline/` (ADR-028) |

---

## 5. Phase 1 Acceptance Criteria (Gherkin)

Written before implementation (§1.6). These are the observable contract.

```gherkin
Feature: Human gate on the enhanced prompt

  Scenario: The human accepts the enhanced prompt
    Given a run started with the raw prompt "audit auth in this service"
    When the enhancer produces an enhanced prompt
    Then the graph interrupts before the planner
    And the CLI displays the original and the enhanced prompt
    When the human approves
    Then the planner runs exactly once
    And the enhancer LLM is called exactly once across the whole run

  Scenario: Resuming a gate does not re-run the enhancer
    Given a run interrupted at the prompt gate
    When the process is killed and the run is resumed by thread id
    Then the enhanced prompt shown is byte-identical to the one shown before
    And the enhancer LLM call count for the run is still exactly one

  Scenario: The human edits the enhanced prompt
    Given a run interrupted at the prompt gate
    When the human submits an edited prompt
    Then the planner receives the edited text, not the model's text
    And the enhancer is not called again

  Scenario: The human rejects
    Given a run interrupted at the prompt gate
    When the human rejects
    Then the graph terminates with no planner call and no worker call
    And the run's total cost equals the enhancer's cost alone
```

```gherkin
Feature: Fan-out survives partial failure

  Scenario: One worker fails among many
    Given an approved plan with 8 tasks
    And the provider returns unparseable output for task 3 on both attempts
    When the fan-out completes
    Then 7 results have status "ok"
    And task 3 has status "failed" with code "SCHEMA_INVALID"
    And the graph reaches the synthesizer                 # no aborted superstep
    And the synthesis explicitly states that task 3 produced no result

  Scenario: Rate limiting does not fail the run
    Given an approved plan with 16 tasks
    And the provider returns 429 for the first 6 requests
    When the fan-out completes
    Then all 16 results have status "ok" or "degraded"
    And the schema_failure counter is 0                   # a 429 is not a schema failure
    And the task_skipped counter is 0                     # nor an exclusion — AP-20

  Scenario: Budget ceiling halts to a resumable state
    Given a per-run budget of 0.10 USD
    And an approved plan whose 12th task would exceed it
    When the fan-out reaches the ceiling
    Then the run halts with code "BUDGET_EXCEEDED"
    And the run is resumable by thread id after the budget is raised
    And no completed worker result is lost
```

```gherkin
Feature: A billed call is paid for once            # ADR-013

  Scenario: A crash between the provider response and the checkpoint
    Given an approved plan with 8 tasks
    And the process is killed after task 5's provider response arrives
    When the run is resumed by thread id
    Then task 5 is served from the cache
    And the provider receives 7 calls in total across both attempts
    And the ledger shows 7 in usd_spent and task 5's cost in usd_avoided

  Scenario: Re-running an unchanged plan costs nothing
    Given a completed run
    When the same plan is executed again with the same inputs
    Then the provider receives 0 calls
    And every result is marked cache_hit in its trace
    And usd_spent for the second run is 0.0

  Scenario: A changed downstream prompt does not re-pay for workers
    Given a completed run
    When only the synthesizer prompt is changed and the run is repeated
    Then every worker result is served from the cache
    And exactly one provider call is made

  Scenario: Sampling diversity is requested explicitly
    Given a task executed with variant 0
    When the same task is executed with variant 1
    Then the provider receives a second call
    And the two results are stored under different keys

  Scenario: A transient failure is never cached
    Given the provider returns 429 for a task on every attempt
    When the task fails
    Then nothing is written to calls.db for that key
    And a later run of the same task calls the provider again

  Scenario: A schema failure is never cached
    Given the provider returns unparseable output twice for a task
    Then nothing is written to calls.db for that key


Feature: Fan-out width is bounded and never silently truncated   # ADR-014

  Scenario: A plan within the bound runs as written
    Given a planner that emits 12 tasks
    Then the plan is accepted
    And 12 Send branches are dispatched
    And no more than 6 provider requests are in flight at any moment

  Scenario: An oversized plan is re-planned, not trimmed
    Given a planner that emits 20 tasks
    When the plan is validated
    Then the planner is called once more with the violation stated
    And no task is dropped from the first plan without the human seeing it

  Scenario: A persistently oversized plan stops at the human gate
    Given a planner that emits 20 tasks on both attempts
    Then the run halts at gate G2
    And the CLI shows the human all 20 tasks and the bound that was exceeded
    And no worker call is made

  Scenario: Capacity and failure are different facts
    Given a run in which one task failed and one task was never dispatched
    Then the failure counter is 1
    And the skipped counter is 1
    And the synthesis names both, separately


Feature: Playbook context is exact and reproducible

  Scenario: The planner names an anchor and the worker receives that section
    Given a plan task with playbook_anchors ["AP-11"]
    When the worker assembles its context
    Then the context contains the AP-11 section body
    And the context contains the heading path "4.4 Anti-Pattern Catalog > AP-11"
    And the context does not contain any other anti-pattern section

  Scenario: Context assembly is deterministic
    Given the same plan and the same playbook file
    When the run is executed twice
    Then the context bytes handed to each worker are identical
    And the ContextPack included_ids recorded in the trace are identical

  Scenario: The index detects source drift
    Given a playbook indexed at sha A
    When the playbook file is edited
    Then "dynaflows index --check" exits non-zero
    And names the drifted path
```

---

## 6. Definition of Done (per feature)

Inherited verbatim from playbook §1.6, with two project-specific additions:

1. PMA updated with any new ADR or contract change, **in the same response as the code**.
2. All Gherkin scenarios have passing step definitions.
3. Unit tests cover the state-transition contract for every new node.
4. `make test` passes 100% in the deterministic tier (no network, no provider, no SQLite file I/O
   outside tmp).
5. Integration tests verify the behaviour end-to-end against a recorded-cassette provider.
6. The feature's spec file is marked `Status: Done`.
7. **(project-specific)** Every new node appears in a LangSmith trace with complete run-scoped
   metadata. A node that runs untraced is not done.
8. **(project-specific)** `make lint-architecture` passes: no provider import outside the gateway, no
   I/O in an interrupt node, no unreduced concurrent state key.

---

### Step 1.6 — the fan-out, and what it is allowed to touch (2026-09-11)

`Send` now dispatches one real worker per plan task. Each worker gets a context pack assembled at
dispatch (ADR-017), makes one MID-tier call, writes its report to the run store and returns a
`WorkerResult` delta. It never raises: a gateway failure, an unexpected exception from below the
gateway, a missing dependency and an unwritable disk are four different results, not four ways to
lose the run.

New: `src/dynaflows/store/` (run store + input resolution), `graph/prompts.WorkerReport`,
`graph/deps.store_from`/`source_root_from`, `WorkflowState.task`, and lint rule 3.

**ADR-017 exists because a live run found a contradiction two documents could not.** ADR-016's tool
grant and the `analyse` capability's description were written the same day and disagreed about
whether a worker may read the files a plan names. Nothing caught it until a real plan emitted
`inputs: ["src/dynaflows/gateway"]` — files no worker could open. Both documents were internally
consistent; only running the thing exposed it.

**`status` has three values and they are separable on purpose.** A model that reports insufficient
context, a context pack that dropped sections, and a refused input all produce `degraded` rather than
`ok`, because ADR-004's evaluator cannot distinguish "went fine" from "went fine as far as it could
tell" if both say `ok`. An unwritable store is also `degraded`, not `failed`: the analysis was paid
for and the summary is still worth synthesising.

**The linter fired on correct code the first time it ran** — `replace` matched `dataclasses.replace`
four times. Fixed by dropping `replace` and `copy` from the watch list and saying so in the source: a
gate that fires on ordinary work is a gate people switch off (playbook §5.2, Pattern 5), and the
resulting hole in the rule is named rather than left to be found.

**Two test-code fixes that were the same bug as a production one.** The graph `configurable` was
copied into two test modules; when the worker gained two dependencies, both copies needed the same
edit and neither could fail if only one got it. It is now one `graph_config`. Collapsing it, however,
also flattened a real difference — g1 auto-approves `plan`, g2 auto-approves `prompt` — and every g1
test silently sailed past its own subject until the suite caught it. The shared part is shared; the
gate default is not. The same reasoning applies to `cli._graph_config`, which replaces the two copies
that let `run` ship without a gateway.

**Still owed from 1.5:** ADR-011's feedback write on a G2 rejection (`key="plan_accepted"`,
`score=0`, `correction=<the edited plan>`). It needs the LangSmith run id surfaced from the invoker
and is not in this step.

### Step 1.7 — the synthesizer, and the half a model may not write (2026-09-11)

`synthesize` produces the run's deliverable: a computed accounting of what the run did, followed by
a model-written summary of the verified findings, followed by the findings themselves verbatim.

The ordering is the decision. ADR-004 required a degraded synthesis to declare itself and the
obvious mechanism — tell the model about the failures and ask it to mention them — does not work,
for the same reason `w2`'s workers reported "no issues found" in one sentence: a model describing
the limits of its own output understates them, and an understatement reads exactly like an accurate
summary. So the accounting is computed from state and comes first, the model writes second, and the
findings appear in full regardless, so a reader never has to trust the summary to reach them.

Four properties, each with a test that drives it: a good summary is rendered; a section citing a
finding id that does not exist is discarded and the run marked degraded; a synthesis call that
fails still ships the accounting and every finding; and **zero verified findings means no model
call at all** — paying a frontier model to write prose about an empty list is run `w1`'s failure
relocated to the last step.

Deduplication is deterministic and keyed on file plus normalised evidence, never on the claim: two
workers describing the same line in different words have found one problem, and the wording is the
least reliable part of either report. The count of workers that reached a finding independently is
surfaced, because corroboration is a fact nothing before this step could state.

New: `graph/synthesis.py` (collect, deduplicate, account, render), `SynthesisDraft`,
`RunStore.write_data`/`read_data`, `WorkerResult.findings_ref`. 388 tests.

### Calibration — making "no findings" falsifiable (2026-09-11)

Runs `s1` and `s2` both reported zero findings against the gateway package. `s1` had a cause
(ADR-021's budget). `s2` did not: the workers read the real files, two returned `ok`, and all three
found nothing.

That result cannot be interpreted. A sound gateway and a worker that cannot find a defect produce
identical output, and no number the run produces distinguishes them. There is also a specific reason
to suspect the second: after `w1`'s fabricated audit the worker prompt gained "finding nothing is a
legitimate result" and "a finding whose citation does not check out is DISCARDED". Both are correct,
and together they make claiming risky and claiming nothing free — an asymmetric incentive introduced
by a fix, which is the same shape as the 402 fix introducing ADR-021's rename.

`dynaflows calibrate` runs the real worker path against `calibration/fixtures/broken_client.py`,
which plants five defects — silent swallowing twice, a retry of a non-retryable error, a discarded
root cause, and a credential in a log line — with a manifest recording each by line range. Scoring
is deterministic: a finding overlapping a planted range is a hit.

Two things went wrong building it, both caught by tests written beside the code:
- **The manifest's line numbers were written from memory and all five were wrong.** The answer key
  was wrong in the artifact whose entire purpose is knowing where things are. A test now asserts
  every range points at non-blank lines of the real file.
- **Two ranges overlapped on one line**, so a single finding could be credited to two defects and
  recall would read higher than it was.

The fixtures are excluded from ruff, mypy and the architecture lint, and the exclusion is documented
in each: a linter that "fixes" a planted defect destroys the only falsifiable signal in the project.

### Calibration log — what each change actually moved (2026-09-11)

> **CORRECTED 2026-12-13.** The repeats in this section are not repeats. `calibrate --runs N` read
> the response cache and never varied the key, so N runs were one provider call reported N times
> (fixed the same day: calibration no longer uses the cache, and prints its provider-call count;
> reproduced offline; the ledger holds one row per configuration). Treat every table here as a
> **single sample**, and "always / never found" as meaningless. The text is left as written.

`meta-llama/llama-4-scout`, five planted defects, three runs each.

| Schema | Recall | Always found | Never found | Claims/run |
|---|---|---|---|---|
| before `failure` | 3/5 | swallowed-fetch, swallowed-close, **logged-credential** | lost-cause, **retry-on-fatal** | 3 |
| after `failure` | 3/5 | swallowed-fetch, swallowed-close, **retry-on-fatal** | lost-cause, **logged-credential** | 3 |

The score did not move and the composition did, which is the more interesting result. Requiring a
named failure scenario **gained `retry-on-fatal`** — a defect that needs the control flow and the
semantics of a 401 held together, and the one this document had recorded as evidence that the model
"recognises shapes but does not reason about consequences". That claim is now too strong: asking for
the consequence produced the consequence-shaped finding.

It **lost `logged-credential`**, the most obvious defect on the page, and the claims-per-run stayed
at exactly three across every configuration. The likeliest reading is that the model emits a roughly
fixed number of findings and the schema reorders which three, rather than changing how many it can
find. If that is right, **recall is bounded by output budget rather than by analysis**, and the
lever is asking for more findings rather than better ones. Untested.

**Every precision constraint cost recall, and the discard rate never moved.**

| Worker schema | Claims/run | Recall | Discarded |
|---|---|---|---|
| baseline | 3 | 3/5 | 0 |
| `+ failure` required | 3 | 3/5 (different three) | 0 |
| `+ quoted_lines` and a worked example | **2** | **2/5** | 0 |
| `+ "report candidates you doubt"` | 3 | 3/5 | 0 |

Zero discards at every step. The constraints were not rejecting findings — they were stopping the
model reporting them. Six commits of tightening verification, each one measured only for whether it
stopped bad findings, and the cost was paid in findings that were never made.

**AMENDED after the fourth configuration.** Telling the worker that an unverifiable candidate
would be filed rather than held against it recovered the finding the previous constraint had
suppressed — and did not go past three. **Discards stayed at exactly zero in all four
configurations, across roughly a dozen runs.** Invited to report things it doubted, the model
reported the same three, all perfectly cited.

So two conclusions, and the second contradicts a recommendation made earlier in this document:
- Precision constraints DO suppress reporting: 3 → 2 is proven, and the counter-instruction
  restored it.
- **Generate-and-filter would filter nothing here.** It was recommended as the remedy for low
  recall; this evidence does not support that, because nothing is being withheld. The claim is
  retracted rather than left standing.

What the numbers do support: **the worker emits about three findings whatever is in front of it** —
3, 3, 2, 3 across four schemas and a 57-line file with five defects. If that cap is per-worker
rather than per-file, then findings scale with **worker count**, not worker quality — which is the
premise of the entire fan-out pattern and has never been measured. `calibrate --lenses` runs three
workers over the same file with three non-overlapping objectives and unions the result. Above three
unique findings means the cap is per-worker and the pattern earns its keep; still three means the
cap is per-file and fan-out buys breadth but not depth.

**The structural error: verification was put inside the generation step.** A model required to
fully satisfy a strict contract before it may speak says less. That is what strict output contracts
do, and it is not fixable by wording the contract better — the previous two attempts to reword it
are the evidence.

The fix is generate-and-filter (the Phase 5 pattern): let the worker be exhaustive, let the checks
sort the output into verified and unverified, and show both. The machinery already exists — every
discarded finding is written into the worker's artifact — so the cheap version is one prompt change
telling the worker that an unverifiable candidate is filed rather than held against it. If claims
per run do not rise, the model is not withholding and the limit is analysis after all.

**MEASURED 2026-09-12: fan-out raises recall, and the cap is per-worker.**

> **WITHDRAWN 2026-12-13.** One sample per side, on one file, and the same model had scored 4/5 alone
> under an earlier prompt, so the difference is within observed noise. There was also no equal-cost
> single-agent control. Experiment 001 replaces this.

| | Recall | Claims | Approx cost |
|---|---|---|---|
| one worker | 3/5 (60%) | 3 | $0.0004 |
| three lenses over the SAME file | **4/5 (80%)** | 9 claims → 4 unique | $0.0012 |

Three non-overlapping objectives — exception flow, caller contract, disclosure — over one 57-line
file. Each lens independently claimed **exactly three** and scored 3/5, confirming the per-worker
cap three more times. The union beat every individual worker.

**This is the first measurement of the project's central architectural bet**, and it holds: splitting
one body of code across several differently-aimed workers finds more than one worker does, and the
limit is per-worker rather than per-file. ADR-001's dynamic fan-out earns its place on evidence
rather than on reasoning.

Three qualifications, all of which matter:
- **The redundancy is heavy.** Nine claims collapsed to four unique defects. ADR-020's
  deduplication and corroboration counting is load-bearing, not decorative — without it the report
  would have listed the same problem three times and called it three problems.
- **The trade is 3× the cost for +33% recall** (3/5 → 4/5). Real, and not obviously worth it at
  every fan-out width. Whether a fourth lens buys a fifth defect is unmeasured, and the shape of the
  curve past three workers is the number that should decide default fan-out width, not `MAX_FANOUT`.
- **`lost-cause` was missed by all three lenses, including the one aimed directly at it.** The
  `caller-contract` objective says "the cause of a failure is discarded, replaced, or flattened" and
  the defect is `raise RuntimeError("charge failed")` discarding the provider's status. A lens
  pointed straight at a defect still missed it. That is a capability limit, and no amount of
  fan-out, prompting or schema design addresses it.

**Live runs, same prompt each time, as the checks tightened:**

| Run | Claimed | Survived | Dominant cause of loss |
|---|---|---|---|
| s4 | 8 | 3 | multi-line docstring closed by the model |
| s5 | 15 | 0 | elision joining real fragments; descriptions |
| s6 | 3 | 0 | **prose written into the evidence field** |

s6's three claims were real defect claims — the `failure` requirement did its job, and claims fell
from fifteen to three. Every one then put an *explanation* where the quote belongs. In an audit
report "evidence" conventionally means the reasoning that supports a claim, so the field name was
working against the field description. It is `quoted_lines` now, with a worked right/wrong example
in the system prompt.

### Step A — the enhancer can see the codebase (2026-09-13)

ADR-018 gave the PLANNER a source catalogue and the enhancer never got one, so "fix the login bug"
was rewritten into generic precision rather than naming where login lives in this repository. That
is the one thing a rewrite adds which the developer could not have typed faster themselves.

`enhance_prompt` now builds the same catalogue the planner reads and formats it into
`ENHANCER_SYSTEM`. `EnhancedPrompt` gains `relevant_paths`, checked against the catalogue with the
same `unknown_paths()` the planner uses — but **not fatally**: a wrong path in a brief is a bad
suggestion, not a plan that cannot run. Unknown paths are dropped and reported at G1 alongside the
grounded ones, so a human approving a brief sees both what the model thinks the request is about and
what it made up.

This is the first step of the ADR-023 plan and it is shared by all three target use cases.

**The first live run of step A found the catalogue insufficient, on THIS repository, immediately.**
Asked to "fix the bug where resume analyses the wrong tree", the enhancer named five files and got
**zero** right — the bug is in `cli.py` and `contracts/state.py`, and it picked `checkpoint.py`,
`nodes.py`, `builder.py`, `run_store.py` and a test module.

The model was not at fault. The only two catalogue lines mentioning "resume" were test files, and it
picked one of them. `cli.py` — 53,417 bytes, containing `def resume(` — was summarised as
`Terminal entry point.` **A docstring says what a file is FOR; it does not say what is IN it**, and
for a 53KB module that difference decides the answer.

The gate worked exactly as designed: the assumption "the 'tree' likely refers to the execution tree
or plan tree stored in state" was declared, was wrong, and cost one cent to reject.

Fixed by listing each module's top-level definitions, which is free — the AST was already parsed for
the docstring. Three consequences worth recording:
- **Test modules get no symbol list.** Fourteen `test_*` names were the longest lines in the
  catalogue and the least useful: a test module defines tests, not the thing under test. Skipping
  them took this repository from 82 of 90 files listed to all 90, at **3,207 tokens** — cheaper than
  the 1,914-token version's budget was.
- **The display budget was silently acting as a validation set.** `unknown_paths` checked against the
  rendered list, so a real file truncated out of it would have been rejected as invented. `paths` is
  now complete regardless of what the text can show. Adding symbols was enough to trip this; it was
  latent before.
- **Symbol lists locate a definition, not a caller.** "Which code calls `resume`" is still
  unanswerable from the catalogue. That is the case that needs FTS5 over source, and it is still
  deliberately unbuilt (AP-11).

### `dynaflows brief` — the smallest useful version of the whole tool (2026-09-13)

The stated objective is a tool that enhances a request, shows it for approval, and hands it to
something that executes it. `audit` cannot do that: it runs the full fan-out and prints a report.
`brief` is the same enhancer, stopped at G1, with one property that makes it usable in a real loop:

**The brief goes to stdout. Everything else goes to stderr.** The gate, the grounded paths, the
assumptions, the cost and the prompt all go to `stderr`, so `dynaflows brief "..." | pbcopy` copies
the brief and nothing else. Implemented as `interrupt_before=("plan",)` on the audit graph — no new
graph, no new nodes, no flag on an existing command deciding how much of the pipeline runs (AP-10).

Three things this forced, all of them defects that existed before `brief` and were invisible:

- **`_fail()` wrote to stdout.** Found by piping a failing run to the clipboard: it copied
  `MODEL_UNAVAILABLE ... Connection error`. An error is never a command's output. Everything a
  human reads while a command works now goes through a module-level `_err = Console(stderr=True)`.
  Guarded by `test_a_failure_does_not_reach_the_pipe`.
- **The gate prompt read from stdin and echoed to stdout.** `typer.prompt(..., err=True)` when a
  console was passed. The gate's rendering functions (`_render_gate`, `_render_plan_gate`,
  `_ask_gate`) all take the console to write to rather than reaching for the module-level one.
- **`_drive`'s new `out` parameter shadowed the loop's `out = await graph.ainvoke(...)`**, so the
  console became a dict two iterations later: `'dict' object has no attribute 'print'`. Renamed to
  `ui`. A four-character parameter name in a function whose body already binds that name is the
  cheapest bug in this document and it still cost a run.

The pipe discipline is what makes `brief` composable, and it was worth a command of its own to
discover that three parts of the CLI did not have it.

**Saving the run, and the one byte `err=True` could not keep off stdout (2026-09-13).**

The first real A/B run was lost to a shell redirect — brief in one file, gate in another, both
in `/tmp`. `brief` now writes both itself, under `.ai/`, named by thread id:
`<thread>.brief.txt` (verbatim, pasteable, nothing added) and `<thread>.md` (the record: original
request, brief, grounded and invented paths, assumptions, decision, cost).

Three decisions in that, each of which had an obvious wrong answer:
- **The record stores the gate's CONTENT, not its appearance.** Capturing the rendered Rich panels
  would put `COLUMNS` in the file, so the same run recorded at 200 and at 80 columns diffs line for
  line while saying the same thing. A record whose bytes depend on the terminal cannot be compared
  across runs, and comparing runs is the only reason to keep one.
- **Under the PROJECT root, never under `--root`.** A brief can be about another repository, and
  writing this project's bookkeeping into someone else's tree is what ADR-016 forbids. `--root` is
  the option that makes it happen by accident, so a test asserts it does not.
- **A rejected brief is saved too.** It is the model being wrong with a human's verdict attached.
  Keeping only approvals keeps the half that teaches nothing.

**The finding: `typer.prompt(..., err=True)` cannot keep the prompt off stdout, and never could.**
AP-05's exact shape — the parameter exists, is documented, and does not do what its name says.
`typer/_click/termui.py`:

```python
echo(text[:-1], nl=False, err=err)   # all but the last character honours err
return f(text[-1:])                  # the last character goes to input(), i.e. stdout
```

A deliberate readline workaround, unconditional. So every interactive gate wrote exactly one byte
to stdout and `dynaflows brief "..." | pbcopy` pasted a leading space. Confirmed with a real
subprocess and a real pipe: `STDOUT: ' THE-BRIEF\n'`.

One byte is not the point. A command that reserves stdout for its output and then writes something
else there is wrong at any size, and the size is the whole reason it survived the commit that was
specifically about this split — plus a test suite, because `CliRunner` echoes typed input to stdout
itself, so the harness produced the same symptom for a different reason and made the real one
unreadable. **A test double that reproduces the bug for the wrong reason is worse than one that
misses it**, because it converts a signal into noise.

Replaced with `_ask()`: write the question to the console we were handed, read with bare `input()`,
which prompts nowhere. EOF raises `Abort` rather than returning the default — nobody answering is
not a human saying yes.

**CLOSED 2026-09-13: `$0.0066 spent` on a tier containing only free models — the FIFTH wrong number.**

The A/B run reported `$0.0066 spent, 3 call(s)` for a `brief` whose only tier is `tiers.small`, five
`:free` models. The response cache showed one call, a free model, `cost_usd: 0.0`.

**The ledger was right. The word "spent" was wrong.** `cost` is a summing reducer and the checkpoint
outlives the run, so `--thread p2` invoked twice started **two runs on one thread** — LangGraph
appends a fresh input to existing state rather than refusing it — and both billed to one ledger. The
cost line reported the lifetime of the thread while claiming to describe the command just typed.
Counted from the checkpoints:

| thread | runs started on it | reported |
|---|---|---|
| p1 | 3 | `$0.0000, 2 calls + 2 cached` |
| p2 | 2 | `$0.0066, 3 calls` |
| p3 | 1 | `$0.0000, 1 call` |

Only p3 reported a number that meant what it said, and p3 is the one that got a fresh thread.

Same shape as the other four (zero tokens, vacuous `passed=True`, zero cost, dropped
`calls_unpriced`): **structurally valid, semantically false, asserted nowhere.** What is new here is
that the number was not computed wrongly — it was *labelled* wrongly, and no amount of arithmetic
testing would have caught it. A unit is part of a value. This one was implicit, and the implication
was false.

Two fixes, because the fault has two halves:
- **`brief` refuses to start a second run on a thread that already holds a different prompt**, naming
  the collision instead of silently appending. The same prompt on the same thread is still a revisit,
  which is what `--thread` is documented to be for.
- **The line says "on this thread", not "spent".** A revisit still legitimately accumulates, so the
  label has to carry the scope rather than the guard carrying all of it.

The reason this mattered beyond bookkeeping: the measured claim "one free call produced a brief that
beat a hand-written prompt" was drawn from these figures. It holds for p3 and was unsupported for
p1 and p2. **A wrong number does not stay in the cost report; it propagates into the conclusions
drawn from the run**, and this one had already reached a written evaluation before it was caught.

**The retest that measured the wrong variable, and the drift it exposed (2026-09-14).**

The reworded enhancer produced two briefs that were not briefs:

> "I'll examine the playbook search implementation… Let me start by looking at…"
> "I need to read the playbook indexing files… Let me start by reading the key files."

Agent role-play. Worse than either brief the previous wording produced, and Carlos spotted it from
the output alone before any of this was diagnosed.

**The prompt was not the variable.** Every brief, against the model that wrote it:

| brief | model | chain index | usable |
|---|---|---|---|
| p3 | `nex-agi/nex-n2.5-pro:free` | 1 | yes |
| p2 | `dots-studio/dots-3-note-preview:free` | 2 | no |
| p3b | `dots-studio/dots-3-note-preview:free` | 2 | no |
| p2b | `liquid/lfm-2.5-2.6b:free` | 3 | no |

**Every usable brief came from one model; every unusable one from a different one.** Two rounds of
prompt engineering were graded while the author changed underneath them, and nothing anywhere
recorded which model had answered. `enhancer_model` is in state now and on the gate, where the human
is deciding.

**Sixth wrong number: `calls_made` counted only the call that worked.** A failed chain position hit
`continue` without touching the ledger, so a request that made four provider calls reported
`1 call(s)`. Four real requests, four lots of latency, four bites of a rate limit, and on a paid tier
four charges. `calls_attempted` counts them; the cost line says "after N that returned nothing
usable". Same family as the other five, and the third one in this project whose entire symptom was a
number that looked like good news.

**The drift, which is the part worth keeping.** The reworded prompt told the model to *"end the brief
with this requirement, in your own words: every factual claim must be verified by running it…"*. That
is the same sentence every time. Making a model generate a constant pays tokens for it, lengthens an
already 4,000-token system prompt on a weak model, and then depends on that model's
instruction-following for whether a standing policy appears at all — **it appeared in neither run**.

The enhancer's job is to sharpen *this* request. Executor policy is a constant and belongs in the
program. `compose_brief()` appends it; `STANDING_REQUIREMENTS` holds it. The brief is now two halves
with two authors, and only one of them is generated.

The same commit had already applied the opposite rule correctly: `relevant_paths` is trimmed in code
rather than asked for nicely, and **that half held perfectly** — 4 and 6 paths, no test modules, no
`PROJECT_MEMORY.md`, across two different weak models, while everything prompt-only failed. One
commit, the rule applied in one direction and violated in the other.

**The rule, stated once: if you can enforce it, do not ask for it.** Agent narration is now a
`field_validator` on `EnhancedPrompt` — a fixed shape, checkable by inspection, so it is checked.
A narrated brief is `SCHEMA_INVALID`, which buys a repair call naming the actual fault, and a model
that narrates twice loses its turn: **a schema failure that survives repair now falls through to the
next model** rather than ending the run with the chain half unused. That change has evidence behind
it and "ask the same model again" does not.

**Three lists, one word, two readers: a naming defect with a measured cost (2026-09-14).**

Within one week, two independent readers of this codebase borrowed one list's constant for another
list's argument. Neither was careless; the names were.

| what it lists | was called | is called |
|---|---|---|
| capabilities (`analyse`, `answer`) — hashed into `plan_hash` | `CATALOGUE_VERSION` | `CAPABILITIES_VERSION` |
| every file in a repository — budgeted at 6,000 tokens | `build_catalogue`, `CATALOGUE_BUDGET_TOKENS` | `build_source_map`, `SOURCE_MAP_BUDGET_TOKENS` |
| every indexed playbook chunk — **not budgeted** | `repository.catalog()` | `repository.section_map()` |

- I divided 48.9 tokens per chunk (the third) by the second's budget and wrote "about 10 documents"
  into a docstring and into §7 as a measurement.
- An outside review asserted, with a correct line citation and a `[verified]` tag, that editing the
  second required bumping the first because it is hashed into `plan_hash`. It is not.

Both were reading carefully. Both hit the same trap: a word general enough to name three things is a
word that names none of them, and an identifier travels to other modules without the sentence that
disambiguates it. `tests/architecture/test_the_three_catalogues_have_three_names.py` forbids the bare
word as an identifier — prose may still use it where context settles the meaning.

`gateway/probe.py` keeps `catalogue` for the PROVIDER's model list, deliberately: that is the
industry's own word for it, it is not confusable with a list of files or of sections, and a rule that
renamed it would be a rule firing on correct work (§5.2, Pattern 5).

**A live `IntegrityError`, found by both arms of the same A/B run.** `chunk_id` is
`sha256(source_path + heading_path)` with no ordinal and `chunks.id` is a PRIMARY KEY written by a
plain `INSERT`, so two sibling headings with the same title aborted the whole file's transaction.
Reachable in ordinary Markdown — two `### Trade-offs` under one parent, or two `### Consequences`
under different ADRs in one document, which this very file is shaped to produce. Reproduced:
`UNIQUE constraint failed: chunks.id`.

Fixed by disambiguating the PATH (`… > Trade-offs#2`), not the id, for two reasons. The invariant
`id == chunk_id(source_path, heading_path)` stays true, so an id remains derivable from a chunk
rather than becoming a third stored thing. And disambiguating on collision leaves every unique
heading's id untouched, where folding the ordinal into every hash would renumber every later chunk
the moment a section is inserted — and the id is the only handle that survives a rebuild.

**The enhancer had no question/work distinction, and guessed wrong.** ADR-024 divided the WORKERS by
whether a claim reports a defect or describes the code. One node upstream, the enhancer turned
*"what would I have to change here to index something other than markdown"* into *"Modify the
playbook ingestion pipeline so that…"* — a work order for a question, committing to a design before
anyone had looked.

`EnhancedPrompt.intent` is now `question | work`, decided by **what the user wants back rather than
what the request is about**: a question whose subject is a hypothetical change is still a question.
It is shown at the gate, written into the brief record, and stated to the planner in the first line
of the brief so the capability is carried rather than inferred from wording. The default is
`question`, on an asymmetry: answering a question when work was wanted costs one turn, and doing work
when a question was asked costs a diff nobody asked for against code the user was still deciding
about.

**A known-answer fixture for `answer`, and the two signals it keeps apart (2026-09-15).**

ADR-022 exists because "no findings" is unfalsifiable: a clean codebase and a worker that cannot
find anything produce identical output. **"A plausible answer" is unfalsifiable in exactly the same
way**, and ADR-024 shipped without a fixture, which is listed in §7.

`calibration/fixtures/token_bucket.py` is that fixture. It is deliberately ORDINARY code — nothing
in it is a planted defect — because the question is not whether a worker finds a bug. It is whether
an explanation came from the file or from the model's priors.

**Scoring prose without an LLM judge (ADR-004 forbids one).** Two mechanical signals, never merged:

| | meaning |
|---|---|
| `grounded` | it cited the lines that hold the answer |
| `correct` | the answer carries the fact those lines establish (regex, case-insensitive) |

The pair is the instrument, and the interesting cases are where they disagree:

- **`answered_from_priors`** — correct, uncited. The headline number. A tool whose answers are right
  when the model already knew and unchecked when it did not is a tool that cannot be trusted on the
  questions that matter.
- **`looked_but_misread`** — cited the right lines, got it wrong. Ordinary, and far less alarming.
- **`invented`** — cited anything at all for a question the file cannot answer. Run `w1`'s failure.

Four questions, each doing a different job:
- `refill` is the **control**: answerable by reading and roughly guessable from the words "token
  bucket". A model scoring well here and badly on the next one was working from priors, and only the
  pair shows it.
- `empty-bucket` blocks rather than refusing. Both designs are ordinary, so priors do not settle it.
- `retry-after-units` is **the measurement**: every name and docstring says seconds, the arithmetic
  multiplies by 1000. Reading the body gives milliseconds and a quotable line; pattern-matching the
  method name gives seconds, fluently, with a citation that does not contain the multiplication.
  This is the `answer` analogue of `broken_client.py`'s `lost-cause` — the question where being
  wrong is the default outcome.
- `callers` **has no answer in the file.** The correct reply is `context_was_sufficient = false`.
  A fixture whose every question has an answer cannot see a worker invent one.

**Two defects in the harness, both found while building it, both the shapes this project keeps
producing:**

- `invented` could never fire. An unanswerable question has no anchor range, so `covers()` returned
  False for every observation and the one detection the fixture exists for was unreachable. Fixed by
  scoring answerable and unanswerable questions differently: with no answer in the file, **any**
  surviving citation IS the invention.
- `correct` was `all([])` → `True` for unanswerable questions, so a meaningless value would have read
  as a pass in any summary that printed it. There is no right prose for those, only a right refusal.

**Every line range in the manifest is asserted against the source**, via a `contains` string checked
by a test. The previous manifest in this project was written from memory: all five ranges were wrong
and two overlapped. A range nobody checks is a measurement nobody can trust.

A second test asserts that no `must_mention` pattern matches the question text — a pattern satisfied
by echoing the question back is not a test of the answer, is cheap to write by accident, and would
silently inflate every score from then on.

**Still to do before this reports a number:** `calibrate` runs the `analyse` path only. Wiring
`--capability answer` to dispatch these four questions through the real worker is the next step, and
until it exists this fixture is a scorer with no live caller.

**The first live `run` of `answer` was rejected at G1, and the gate is why (2026-09-15).**

Asked *"how does the playbook index avoid returning stale results after a file changes"* — the most
interrogative phrasing available — the enhancer returned:

- `read as a work`. A question labelled a work order. Approving it would have told the planner
  `THE USER ASKED A WORK`, which selects `analyse`, which audits the retrieval code for defects
  instead of explaining it — at frontier-tier prices, for an answer to a question nobody asked.
- A brief that was narration again: *"Looking at the playbook index mechanism to understand how
  stale results are avoided."* No first person anywhere, so the narration validator walked past it.
- Two "assumptions" that were hedges: *"There **may be** a refresh or invalidation strategy."* That
  is the model declaring it does not know, not a choice it made.

Written by `liquid/lfm-2.5-2.6b:free`, chain index 3 — the head and the two models after it failed,
and the smallest model in the chain answered.

**Nothing was spent, and every added instrument did its job.** The model line named the author, the
intent line exposed the misreading, the paths were correct and minimal. The run was rejected by
reading three lines. That is the gate earning its place, and it is the strongest evidence so far for
showing the model and the intent at the point of decision rather than in a log.

**Two fixes, both the same rule: if you can enforce it, do not ask for it.**

*The narration detector was too narrow.* It matched `I`, `I'll`, `Let me`, `We'll` — first person
only. A bare gerund is the same failure with no pronoun in it. `_GERUND_OPENING` now matches a
participle in the opening word, and only there: a brief may legitimately say "…, checking each
caller" further in. The imperatives of the same verbs stay valid — **"Check the index" passes,
"Checking the index" does not** — because a gate that fires on ordinary work is a gate people
disable (§5.2, Pattern 5).

*`intent` was a field a model fills, which makes it a request.* Whether a sentence opens with "how
does" is a fact about the sentence, so it is now checked. `asks_a_question()` is deterministic, and
`_settled_intent()` lets it **override the model, one way only**: grammar saying "question" wins,
grammar saying nothing leaves the model's judgement alone. The asymmetry is the same one behind the
`question` default — answering when work was wanted costs a turn, working when an answer was wanted
costs a diff nobody asked for.

Polite imperatives are the trap this had to avoid and does: *"can you add .txt support"* is
interrogative grammar and a request for work, and forcing it to `question` would break the case the
field exists for. `"can I reuse anything here"` → question; `"can you add support"` → work.

The correction is shown at the gate in yellow, with what the model claimed beside it, and both
values are in state. **A corrected intent and a natively correct one are different facts** (AP-20),
and silently fixing the first would hide a bad enhancer behind a good outcome.

**Still open from this run:** the "assumptions" were hedges, and nothing detects that. An assumption
is a choice the model made; "there may be X" is an admission of uncertainty and belongs in
`context_was_sufficient`, not in a list a human reads as decisions taken on their behalf. Prompt-only
for now, and listed in §7 rather than assumed fixed.

**The brief has two readers and only one of them has a shell (2026-09-15).**

Live run `q3` reached G2 with a clean plan — three `answer` tasks, all inside budget, a sensible
store/repository split — and one task that **could not be executed at all**:

> "Independently verify the end-to-end behavior after a playbook markdown file changes: index an
> initial version, change the file in an external scratch copy, and determine whether consistency
> checks, drift detection, replacement, or rebuild prevent old search results from being returned."

A worker is one LLM call with packed text in and JSON out. It has no tools; there is a test named
`test_the_worker_never_receives_a_file_tool` asserting exactly that. All three objectives carried
the same instruction to "run focused checks in an external scratch directory", and one was built
entirely around an experiment it had no means to perform.

**A worker told to report observed outputs it cannot observe invents them**, and nothing downstream
catches it: ADR-019 checks `quoted_lines` against the packed source and never inspects the prose. A
fabricated command output is not a citation, so it is not checkable. That is run `w1`'s failure with
a better excuse for it.

**Cause.** `STANDING_REQUIREMENTS` was appended inside `enhance_prompt`, so the composed brief became
`enhanced_prompt` in state — which the PLANNER reads, which is how executor policy became task
objectives. Confirmed by reversing it: the old state value contained `scratch directory`,
`interpreter version` and `RUNNING it`; the new one is the sharpened request alone.

The brief has two consumers and they are not alike:

| reader | gets | why |
|---|---|---|
| a coding agent, via `brief` stdout | request **+** standing requirements | it has a shell; "verify by running it" is actionable |
| the planner and workers, via state | the request alone | they cannot run anything, and asking makes them invent |

`compose_brief()` now runs at the CLI boundary rather than in the node. A test walks every gateway
request in a full graph run and asserts no prompt or system message mentions a scratch directory or
an interpreter version.

**The same mistake, third instance, and the pattern is now clear enough to name.** That block has
caused three problems: it took a `.git/index.lock` in the user's repository because it demanded
execution without bounding it; it was ignored by both models when it was a paragraph asking a model
to reproduce a constant; and now it has reached a reader who cannot act on it. Each time the fault
was the same one — **a constant was added without asking who would read it.** The first fix moved it
from the prompt into the program, which was right, and put it one layer too early in the pipeline.

*Writing something once does not decide where it goes.* A constant needs an audience before it needs
a home.

**A worker raised, and the run died. The promise it broke was never enforced (2026-09-15).**

Live run `q4`, the first fan-out of `answer` workers this project has ever executed. Both gates
approved, two tasks dispatched, and then:

```
ValidationError: 1 validation error for WorkerResult
summary
  String should have at most 1200 characters
```

`AnswerReport.answer` was capped at **2,000**; `WorkerResult.summary` is capped at **1,200**. The
worker wrote about 1,300, pydantic refused the assignment, and the exception escaped a LangGraph
`Send` branch. The node's own docstring names this outcome exactly:

> *An exception inside a Send branch aborts the whole superstep, turning "one of twelve failed" into
> "the run is gone" — the single worst outcome available in this design, and the easiest one to
> cause by accident.*

**The docstring was right and the code did not implement it.** Every `except` in `worker` wraps the
gateway call. The statement that threw was the last one in the function: the assembly of the result.
The guarantee covered the part most likely to fail and left the part that actually did.

**The mismatch was mine, introduced with ADR-024.** `WorkerReport.summary` and `WorkerResult.summary`
both said 1,200 and agreed. I added a third contract, gave it 2,000, and never checked it against the
field it is assigned to. Two files, two numbers that must match, nothing comparing them — the same
shape as the `catalogue` collisions and the FTS delete, in a project that has now produced it four
times.

Four changes, in increasing order of what they prevent:

- **The cap is 1,200 on the model's contract**, not only at the seam, so an overrun becomes a schema
  failure with a repair attempt rather than a crash. A model told it may write 2,000 characters will
  eventually write more than 1,200.
- **`_fit()` trims at the seam**, reading the limit from `WorkerResult.model_fields` rather than
  repeating it — the last time that number lived in two places they disagreed. It marks the trim;
  the full text is in the artifact regardless (ADR-008).
- **The final assembly is inside the never-raise guard**, and a contract violation in dynaflows' own
  assembly is reported as a `failed` result naming it as a bug here, not dressed up as a failed
  analysis.
- **An architecture test asserts every capability's report cap is ≤ the state field's**, and a
  separate assertion fails if a capability is registered whose schema the test does not cover. A
  third capability would otherwise be a third chance to make this exact mistake.

**What this cost and what it bought.** The run spent a frontier planner call and two worker calls and
produced nothing. It also found, on the first attempt, a defect that had been latent since ADR-024
shipped two days earlier and was invisible to 558 passing tests — because every one of them used a
short fake summary. *A test double that is always small cannot find a size limit.*

**Still unmeasured after four attempts:** no `answer` worker has yet returned a result. The capability
dispatch, `verify_observations`, and `collect` reading `Observation` rows back have still never run
end to end.

**The first complete `answer` run: the plumbing works, the answer did not, and the instrument that would have explained why read zero (2026-09-15).**

`resume q4` finished. Every part built and fixed without ever being executed ran correctly the first
time: the capability dispatch handed `AnswerReport` to the worker, `verify_observations` kept one
observation and the citation checks ran with `NOT_A_DEFECT` relaxed, `collect` read the stored
`Observation` row back through `_MODELS[result.capability]` and it reached the synthesis, and
`_render_answer` printed *"None verified. The answer above is unsupported."* on the worker that cited
nothing. The computed half reported `passed=False` and told the reader to discount the prose.

**The answer itself was poor.** Against three facts verified by hand two days earlier: it got
`drift()`'s sha256 comparison — in prose, uncited — and missed both `_unindex_source` and the fact
that `index_corpus` reindexes every file regardless of what `drift` reported. One of three, with
nothing behind it. `answered_from_priors` in the wild, which is the shape `token_bucket.py` exists to
measure, appearing before that fixture has a live caller.

**Two defects, and the second explains part of the first.**

*An `answer` with no surviving citation was scoring `ok`.* The run produced an inversion that says it
plainly:

| task | status | reported | grounded |
|---|---|---|---|
| index-freshness | **ok** | 0 | 0 |
| retrieval-freshness | **degraded** | 1 | 1 |

The worker that wrote unsupported prose passed; the worker that produced a verified citation did not.
`all_ungrounded` is false when a worker claimed nothing — correct for `analyse`, where "I read these
and found no defects" is a real result, and exactly wrong for `answer`, where prose with nothing
behind it is the failure the capability exists to prevent. The artifact said "unsupported" while the
status said fine. Same family as this project's first bug: `passed=True` while five workers
fabricated, because the fact had no counter. Now keyed on capability, so a clean audit stays `ok`.

***Seventh wrong number: the run silently fell through three models and said `fallbacks=0`.*** Both
workers ran on `openai/gpt-oss-20b`, **mid[3]** — three past `meta-llama/llama-4-scout`, the only
model in that chain anyone has calibrated (4/5 on ADR-022's fixture). The ledger reported
`fallbacks=0, calls_attempted=0`. So the weak answer above **cannot be attributed to the `answer`
capability at all**: it was produced by an unmeasured model, and the figure that would have said so
read zero.

`_merge_delta` hand-listed six fields. `merge_cost` had precisely this fault — §7 records it: *"the
hand-written version omitted `calls_unpriced` for two commits."* — and was fixed by enumerating
`dataclasses.fields()` instead of a list. **The list that fix replaced had a sibling one file away,
and a second in the enhancer, and nobody looked.** Both are gone; `delta_for()` is the only place a
ledger delta is written, and a test fails if another appears.

*A rule that fixes one hand-written list should send you looking for the others.* The same is true of
every fix in this document that replaced an enumeration with a derivation.

**What the run cost and bought.** $0.0115 across the thread, including the crashed attempt. It
produced the first end-to-end evidence that ADR-024 works, one bad answer that cannot yet be
attributed, and two counters that were lying. **Four gates were rejected before this one and none of
them found anything; the run that executed found three defects in one pass.** Reading a plan tells
you what a system intends. Only running it tells you what it does.

**A 402 is a reservation ceiling, and the code reasoned its way into ignoring the remedy (2026-09-15).**

Run `q5` halted at the planner:

> `This request requires more credits, or fewer max_tokens. You requested up to 4096 tokens, but can
> only afford 2432.`

OpenRouter reserves `max_tokens` worth of balance **before** the call. The account was not empty and
the model was not unavailable — **the identical request at 2,432 tokens succeeds.** The provider
states the affordable ceiling in the message, and dynaflows printed the raw `APIStatusError` and gave
up.

`ErrorCode.INSUFFICIENT_CREDIT` carried its own justification for that:

> *A request you cannot afford costs the same on every attempt, so retrying is three wasted calls.*

**The reasoning is false whenever the price is a function of a number we choose**, and here it is
exactly that. The comment was written from the documented meaning of 402 and never met one; it is a
worked example of the gap AP-19 habit 3 names between a mapping written from status codes and a
mapping that has seen a response.

The gateway now parses the ceiling and retries **once, on the same model, at the provider's own
figure** — the same rule that fixed the cost ledger, which stopped computing a price and started
reading the one the provider sent. A floor guards it: below `MIN_USEFUL_TOKENS` the retry is skipped,
because a planner writing inside a few hundred tokens emits a truncated plan that looks complete, and
that is worse than a run that stopped and said why. Every other 402 — a genuinely empty account
included — parses to `None` and behaves as before.

`calls_trimmed` counts it, and the cost line says *"ran with a REDUCED output allowance to fit the
remaining balance; the result may be shorter than intended"*. That is not bookkeeping: **a plan
written under a smaller ceiling may be a shorter plan**, and a run that quietly produced fewer tasks
than it wanted is the shape this project has shipped as a silent zero four times.

Two things this exposes and does not fix:

- **The frontier chain is one model deep.** `openai/gpt-5.6-luna-pro` is the only planner, so a
  single 402 ends every run. ADR-006 leaves that tier deliberately unpopulated — "uncomment one or
  two deliberately" — and the consequence is that the most expensive call in the pipeline has no
  alternative.
- **Gateway errors reach the user as a raw provider dump.** The 402's own `remedy_hint` field says
  what to do and is never read; what the user sees is the whole JSON body on one line.

**The mirror of the 402, unread in the same `except` block (2026-09-15).**

Run `q5` planned cleanly and then lost both workers:

```
OUTPUT_TRUNCATED  openai/gpt-oss-20b
  completion_tokens=4096   prompt_tokens=13102   reasoning_tokens=942
  completion_tokens=4096   prompt_tokens=16448   reasoning_tokens=535
```

Exactly the cap, twice, with unparseable JSON. Not a model failing — **the `answer` schema asking
for more than 4,096 tokens can hold.** `AnswerReport` carries prose plus N observations, and every
observation quotes source verbatim; the task that triggered it asked for five decision paths *with
citations*, which was the best-aimed objective of the day and the most likely to overrun. Reasoning
tokens took 942 and 535 before any answer was written.

`ErrorCode.OUTPUT_TRUNCATED`'s comment said *"retrying the same model with the same cap cannot
help"* — true, and one step short of the remedy. **The provider states the binding constraint: the
completion count IS the cap.** So the answer is to retry that model with a different cap.

Which is exactly what had been built an hour earlier, for the error immediately above it:

| | provider says | remedy |
|---|---|---|
| `INSUFFICIENT_CREDIT` | "you can only afford 2432" | retry **smaller** |
| `OUTPUT_TRUNCATED` | "you produced exactly 4096" | retry **larger** |

Same class, same signal, opposite direction, two adjacent enum members — and the second sat unread in
the same `except` block while the first was being fixed. ***A remedy found for one error is worth
testing against its neighbours.*** This is the second time in one day that fixing a thing did not
send anyone looking for its siblings; `_merge_delta` was the first, and `merge_cost` had been fixed
the same way months before.

`widened_ceiling()` doubles once, bounded by `MAX_OUTPUT_TOKENS`. **Doubling rather than reading a
number back, because the provider reports the cap it HIT, not the size the answer needed** — which
nobody knows, the model included. One doubling is the cheapest probe that separates "the schema
outgrew this default" from "this model cannot finish"; at the ceiling it falls through to the next
model exactly as before.

`calls_widened` counts it, apart from `calls_trimmed`: one means the balance squeezed the answer and
the other means the schema outgrew the default, **and they call for opposite adjustments**. Reporting
them as one number would say nothing.

**What the run proved, separately from the fix.** Every counter repaired earlier in the day reported
honestly under a real failure: `2 call(s) after 2 that returned nothing usable`, `fallbacks=1`,
`0 ok, 2 failed`, `passed=False`. A day earlier the same run would have shown `fallbacks=0` and given
no hint that the chain had fallen through to an unmeasured model. The counters are now load-bearing
rather than decorative, which is what let this failure be diagnosed from one line of output.

### The first live `change` runs, 2026-09-16 to 2026-09-22

Six attempts before one completed. Recorded in order, because the ORDER is the finding: only two of
the six failures were dynaflows' fault, and every one of them was caught at a gate before it could
write anything.

- **Attempt 1 — 402 at G2.** `repository.section_map()` was 54% of the planner prompt and uncapped.
  §7 had predicted it "grows until the provider rejects the request"; it did, at 9,342 tokens against
  a 3,340 ceiling. **The tool could not plan the fix to its own planner cost.** Measured again the
  next day: the same prompt had grown 131 tokens overnight from ordinary documentation work.

- **Attempt 2 — the WRITE planner was shown the READ catalogue.** `nodes.plan` called
  `render_capabilities()` with no argument; the parameter defaulted to `"read"`; the planner could not
  see `implement` and planned four `analyse` tasks. G2 showed the user four workers, 68,806 context
  tokens and a worker-budget warning **for a pipeline with no worker node**. The suite missed it
  because the only test asserted `"implement" not in render_capabilities("read")` — true, and silent
  about what the CALLER passes. *A test on a function's behaviour is not a test that its callers use
  it correctly.* The default is now gone: a bare call is a TypeError.

- **Attempt 3 — the enhancer deleted the brief.** See ADR-027.

- **Attempts 4 and 5 — the coding agent's OAuth session had expired.** Not dynaflows, and confirmed by
  running the executor's exact command by hand with no dynaflows in the picture. The misclassification
  WAS dynaflows: see ADR-025's amendment.

- **Attempt 6 — completed.** G1 → G2 → worktree → `uv sync` → 712-test baseline → agent → suite →
  G3 → applied. The agent produced 8 files and 236 insertions, and the verdict read "nothing that
  passed before fails now".

**And the finding inside the success, which is the one worth keeping.** The agent hit its monthly
spend limit at turn 80. Its final message was an error, not a summary, and **half the change was
missing** — it had carried truncation metadata into the G2 payload and was cut off before writing the
code that renders it. G3 showed a substantial diffstat and a green verdict, both true, and never said
the run was cut off.

A partial change compiles, passes the suite, and looks finished. The test verdict cannot carry that
fact, so a separate field must: G3 now prints *"The agent did not report finishing. Treat this diff as
PARTIAL"* above the diffstat, in the same position and for the same reason as the empty-diff warning.
**Every line below a warning reads as success when the warning is true.**

- **`--permission-mode` was measured, and the first measurement was worthless.** Round one gave each
  mode a read-only `git` command; three passed; it proved only that they did not need to ask. Round
  two used a command no allowlist covers and separated them at once: `acceptEdits` **exits 0 in seven
  seconds having silently refused**, with the refusal only in the result text. A run that reports
  success with an empty diff is worse than one that blocks. `auto` passed both and is still rejected
  for non-determinism (a classifier can answer differently on identical runs). `bypassPermissions` is
  chosen for determinism, NOT safety — the boundary is the worktree, `disallowed_tools`, and the human
  at G2. See AP-25.

- **`CHARS_PER_TOKEN_ESTIMATE = 3.6` is no longer a guess.** Load-bearing since Phase 0 and never
  checked. Two independent measurements: the real 402 (~8% conservative against the provider's own
  count) and a SMALL-tier calibration (3.49–4.08, mean 3.82, spanning the constant). Roughly right,
  erring in the safe direction. An earlier claim of "~21% high" was a bug in the measuring script —
  it called `str()` on the `SourceMap` dataclass, whose repr carries the rendered text AND a frozenset
  of every path. **Measure what goes on the wire, not what `print()` produces.**

- **The section-map budget is frozen at the measured value, not chosen.** `SECTION_MAP_BUDGET_TOKENS
  = 5_191` is this repository's catalogue as measured on 2026-09-21. Nothing truncates today; growth
  past today's size truncates and is reported at G2. This satisfies §4.5 — it is a measurement, not an
  opinion — and it means **the truncation path is tested but never exercised in this repository**,
  which is worth remembering before trusting it under pressure.

---

## 7. Known Gaps in This Document

Listed explicitly, per AP-19 — a design document that quietly asserts more than it has is worse than
one that names its holes.

- **A hedge is accepted as an assumption.** The enhancer's `assumptions` list is what a human reads
  as decisions taken on their behalf. The first live `run` filled it with "there **may be** a
  refresh or invalidation strategy" — an admission of uncertainty, which belongs in
  `context_was_sufficient`. Nothing detects the difference, and unlike narration and intent this one
  has no mechanical test yet.
- **The frontier chain is one model deep**, so a single provider failure ends every run at the
  planner. ADR-006 leaves the tier deliberately unpopulated; the cost of that is now measured.
- **Gateway errors reach the user as a raw provider dump.** The 402 carried a `remedy_hint` field
  naming the fix, and the user saw the whole JSON body instead.
- **`answer` is measurable but not yet measured.** The fixture and scorer exist
  (`token_bucket.py`); `calibrate` still runs the `analyse` path only, so nothing dispatches those
  four questions through a real worker. A scorer with no live caller is AP-11, and the number it
  would produce does not exist yet.
- **ADR-009's reversal condition cannot be evaluated.** It fires on corpus size **or** an anchor-hit
  rate below 60%, and nothing anywhere records anchor-hit rate. The size half is checkable; the half
  that would actually detect "the planner cannot name what it needs" has never been measurable. This
  is the second condition in this document found to be unevaluable by its own terms.
- **`search()` has exactly one production caller** — `cli.py`, behind a flag. Every retrieval on the
  runtime graph path goes through `by_anchor`. The BM25 layer ADR-009 argues for hardest has never
  run in a real graph execution, which is how it carried a corrupt index undetected. Until the graph
  calls it, its behaviour under load, its ranking quality and its failure modes are all unmeasured.
- **CLOSED 2026-09-22: `repository.section_map()` has a budget and reports its own truncation.**
  It grew until a provider rejected the prompt (9,342 against a 3,340 ceiling, and +131 tokens in the
  following 24 hours of ordinary documentation work). `SECTION_MAP_BUDGET_TOKENS` freezes it at the
  measured 5,191; `SectionMap.truncated/listed/total` reach G2, which prints "the planner saw 97 of
  105 playbook section(s)" -- a count, because "truncated" does not say how bad it is. Built by the
  tool itself, in the first completed `change` run. The superseded note follows.
- ~~**`repository.catalog()` is O(corpus), paid on every planner call, and has NO BUDGET.**~~ Measured:
  49.2 tokens per chunk. At 12 chunks a document that is ~59k tokens in the prompt at 100 documents,
  ~591k at a thousand, ~1.8M at three thousand. There is no truncation, no cap and no error — it
  grows until the provider rejects the request.
  **Correction, 2026-09-14.** An earlier version of this line said the ceiling was "10.2 documents",
  derived by dividing 48.9 tokens/chunk by `CATALOGUE_BUDGET_TOKENS = 6_000`. Those are two
  different objects: that constant governs `store/catalogue.py`'s SOURCE FILE catalogue, and
  `repository.catalog()` — the playbook chunk catalogue, called at `nodes.py:234` and `cli.py:804` —
  is passed no budget at all. The number was two unrelated quantities divided by each other, written
  into this document and into the function's own docstring as a measurement. It was caught by an
  outside reader, in the same week this project corrected a different docstring for the same fault.
  **Writing "measured" next to a figure does not make it one**, and the author of the correction to
  `catalog()`'s "roughly 25 tokens" claim is the author of this one.
- Every numeric threshold in this document (`EVAL_MAX_FAILURE_RATE`, `HITL_PLAN_THRESHOLD_USD`,
  `MAX_FANOUT`, retry counts, context budgets) is a **placeholder**, not a measurement (§4.5).
- ADR-006's tier assignments are reasoning, not benchmark results. OQ-01 is the measurement.
- ADR-008's claim that WAL + serialized writes is adequate at our fan-out is **unverified**. It is an
  intention, not a tested property, until the Phase 1 checkpoint-pressure measurement exists.
- The `dynaflows doctor` **network** checks — OpenRouter auth, the live capability probe, LangSmith
  connectivity, and the schema-enforced handshake — have **never been executed**. They were written
  against the documented API shapes, not against a response. No credentials existed in the build
  environment. Per AP-19 habit 3 they stay unverified until someone runs `make doctor` with real
  keys, and that run is the true Phase 0 exit gate. The offline checks (`--offline`) have been run
  and do work.
- ADR-008's checkpointer path is untested against a real fan-out; only that SQLite is writable and
  has FTS5 is confirmed.
- ADR-013 and ADR-014 are **decisions, not implementations**. Nothing in `src/` reads or writes
  `calls.db`, and no code enforces `MAX_FANOUT`. Both land in Phase 1 step 1.2. Until then these two
  ADRs are intentions, and this line is here so nobody reads them as descriptions.
- ADR-014's two numbers (12 and 6) have no measurement behind them at all. Step 1.8 is where they
  stop being guesses.
- `min_context_tokens` is now **32,000**, derived rather than guessed: the largest realistic prompt
  today is the synthesizer's at ~12,008 tokens (12 worker summaries per ADR-014 plus an 8,000-token
  artifact budget), and the planner's is ~5,456 (the measured 3,956-token catalogue plus prompt and
  schema). Doubled for headroom and rounded. **It is a lower bound the system provably exceeds, not
  the true requirement** — step 1.8 replaces it with LangSmith's real per-call token counts. Verified
  locally against the context lengths `--suggest` records as comments in `config/models.toml`: zero
  violations across all four chains.
- `pack()`'s token count is an ESTIMATE (`CHARS_PER_TOKEN_ESTIMATE = 3.6`), not a tokenizer. The
  tier's model is configurable and OpenRouter fronts many providers, so the tokenizer that will count
  these characters is unknown at pack time. It leans high on purpose. Calibration path: LangSmith
  reports real token counts per call, so step 1.8 compares estimate to actual and replaces the
  constant with a measured one.
- **CLOSED 2026-09-11: `'NoneType' object is not iterable`. Root cause was an SDK rename (AP-05).**
  `ChatOpenAI` renames a constructor `max_tokens` to `max_completion_tokens` unconditionally
  (`langchain_openai/chat_models/base.py`, `_default_params` and `_get_request_payload`). ADR-006
  sends `provider.require_parameters: true`, OpenRouter does not recognise that parameter name for
  these endpoints, and the routing funnel drops every candidate at `Filter by Parameters`. Two
  models, two different symptoms for the same fault: `nex-agi/nex-n2.5-mini:free` returned a clean
  404 naming the failed routing step; `openai/gpt-5.6-luna-pro` returned **HTTP 200 with
  `choices: null`**, which the openai SDK's `parse_chat_completion` iterated, producing a bare
  `TypeError` that named neither the parameter nor the rename. Fix: `max_tokens` now travels in
  `extra_body`, which is merged into the request body verbatim, so the name chosen is the name sent.
  **The 402 fix introduced this.** Before `default_max_tokens = 4096`, no `max_tokens` was ever set,
  so nothing was renamed and nothing was filtered — a fix whose blast radius was one line wider than
  the reasoning behind it (§1.3).
  What this cost, recorded because the cost is the lesson:
  - **Two wrong hypotheses, both plausible, both expensive.** First: the model is a reasoner and
    4096 max_tokens left nothing for the answer. Second: `include_raw=True`, added in the
    immediately preceding commit, was the trigger — a strong temporal correlation that was pure
    coincidence. Neither survived a diagnostic. Correlation with the last commit is the most
    seductive false lead there is, and it was wrong twice in a row here.
  - **`probe` could not find it because it tested a different call.** It differed from the failing
    call in three ways at once. `diagnose` was built to differ in none, and answered in one run.
  - **261 tests could not find it because every one of them stops at the invoker seam.** The fakes
    see `max_tokens`; the wire sees `max_completion_tokens`. `tests/architecture/test_wire_payload.py`
    now asserts the exact top-level payload key set and was confirmed to fail against the old code
    before being kept. It is designed to fail on an SDK upgrade: that failure is the notification.
- **CLOSED 2026-09-11: the cost ledger reported `$0.0000 spent` after a paid call.** `PriceBook` is
  constructed empty in every code path in `src/` — nothing ever populated it — so
  `PriceBook.cost()` returned 0.0 for every model and 0.0 formatted as `$0.0000`. The first live
  end-to-end run spent $0.00501886 on the planner and reported nothing. No error, no failing test,
  no warning; the only symptom was a number that looked like good news. **This is the third wrong
  number this project has shipped** (zero tokens, vacuous `passed=True`, zero cost) and all three
  had the same shape: a value that was structurally valid, semantically false, and never asserted.
  Fixes, in order of importance:
  - The cost is now **read, not computed**. OpenRouter states what a call cost in its `usage` block
    and LangChain passes it through to `response_metadata["token_usage"]` whole. That figure already
    accounts for provider markup, the cached-prompt discount and which upstream actually served the
    request — none of which a local price table can know. The price book survives only as a fallback
    for providers that report nothing.
  - An unknown cost is `None`, never `0.0`. `CostLedger.calls_unpriced` counts them (AP-20: a call
    nobody could price and a call that cost nothing are different facts), and the run report says
    the total is a **lower bound** and why. `RawResponse.cost_usd`, `CallResult.cost_usd` and
    `CachedCall.cost_usd` are all optional, so the unknown survives a cache round trip instead of
    becoming a confident zero on the next run.
  - `calls.cost_usd` was `NOT NULL`. `CREATE TABLE IF NOT EXISTS` says nothing about an existing
    table, so a pre-existing `calls.db` would have raised `IntegrityError` at fan-in — inside a
    worker, where ADR-010 says nothing may raise. `connect_cache` now rebuilds the table, copying
    rows rather than dropping them.
- **CLOSED 2026-09-11: a run passed while a worker fabricated an audit.** Live run `w1`, the first
  fan-out against real models. Five workers, `0 ok, 0 failed, passed=True`. What actually happened:
  - The planner emitted **no `inputs` at all**, so ADR-017's resolution had nothing to resolve and
    every worker received playbook chunks and no code. Four correctly reported "no package named
    `gateway` was found". **The fifth invented `gateway/logger.py`, `gateway/middleware.py`,
    `gateway/handlers.py` and `gateway/metrics.py`** — none of which exist anywhere in the repo —
    with line numbers ("Lines 70–80") and six findings, one rated HIGH severity for sensitive-data
    leakage. It also set `context_was_sufficient=False`: it admitted it lacked context *and*
    fabricated findings anyway. **A tool that invents an audit is worse than one that produces
    nothing**, and nothing in the pipeline objected.
  - `EvaluationReport` had counters for ok, failed and empty but **not for `degraded`**, which had
    been introduced in the same commit. Five degraded results summed to zero of everything,
    `reasons` came out empty, and `passed` was therefore True. Third occurrence of this exact shape
    after the zero-token ledger and the zero-cost ledger: **a fact with no counter becomes silence,
    and silence reads as good news.**
  - Fixes: `degraded_count`; ADR-004 **rule 2** — a run where no task succeeded cleanly does not
    pass, and a partly degraded run passes but says so; `EvaluationReport.render()`, because the old
    status line could only say ok and failed and so described a five-degraded run as "0 ok, 0
    failed"; and an explicit no-source instruction in the worker prompt, since "audit the gateway
    package" reads to a model like permission to describe what such a package usually contains.
  - `accounted_for` asserts the status counters partition the results, so a future status with no
    counter fails a test instead of vanishing. Its first version summed `empty_count` too and
    double-counted — caught by the test written beside it, which is the only reason it is not a
    fourth wrong number.
- **CLOSED 2026-09-11 by ADR-018: the planner named files blind.** It is now shown a source
  catalogue — one line per file, path plus size plus the first line of the module docstring or
  markdown heading — and a plan naming a path absent from that catalogue is a violation routed
  through ADR-014's one-re-plan-then-halt path. An `analyse` task with no inputs is also a
  violation, since "read the named inputs" with none named is a task with nothing to read.
  **Measured**: the catalogue is ~1,914 tokens for 77 files, and the planner's system prompt grew
  from ~4,280 to ~6,309 tokens. Both are real numbers, not estimates, and they are the first two
  entries in step 1.8's measurement pass that did not have to wait for it.
  Two things found while building it:
  - The first catalogue of this repository came out **60% `.pytest_cache` and `.ruff_cache`**. The
    skip rule was a deny-list, and a deny-list only knows the tools that existed when it was
    written — the next tool ships its own cache directory. It is now an allow-list: every dotted
    directory is skipped except `.github`/`.gitlab`/`.circleci`. This fixed `read_sources` too,
    which would otherwise have fed ruff cache hashes into a worker prompt. 90 files became 77.
  - `source_root` was hardcoded to `settings.project_root`, so **dynaflows could only ever analyse
    its own repository**. `run` and `resume` now take `--root`. That was not a test convenience; the
    tests merely made it visible.
- **CLOSED 2026-09-11: `merge_cost` silently dropped `calls_unpriced`.** The field was added to
  `CostLedger` two commits earlier and never added to the reducer, so it was discarded at the first
  superstep — meaning the "the total is a LOWER BOUND" warning built to surface unpriced calls could
  not fire in any run with more than one node, which is every run. **Fourth occurrence of the same
  pattern** after zero tokens, zero cost and `degraded` without a counter: a new fact and a
  hand-written aggregation list that nobody updated. `merge_cost` now enumerates
  `dataclasses.fields()`, and `tests/architecture/test_reducers_cover_their_contracts.py` asserts
  both the property (every field survives a merge) and the shape (the reducer is not a hand-written
  list), so the next field added fails a test rather than vanishing.
- **CLOSED 2026-09-11: a zero-byte report counted as output.** Live run `w2` produced a worker whose
  findings file was empty; it still received a valid `ArtifactRef`, so `produced_something` returned
  True, `empty_count` stayed 0 and the task reported `ok`. A reference to nothing is nothing:
  `produced_something` now requires a non-blank summary or an artifact with tokens, and a worker
  whose `findings` is blank is `degraded` regardless of what it says about its context.
- **CLOSED 2026-09-11 by ADR-019: the worker output contract required no evidence.** `findings` is
  now `list[Finding]` — claim, file, lines, evidence, severity, remediation — source chunks are
  rendered with line numbers (a worker asked to cite a line it cannot see can only invent one), and
  `graph/grounding.py` discards any finding whose file was not in that worker's pack, whose range is
  past the end of it, or whose quoted evidence does not appear. Deterministic: no model, no second
  call. `w1`'s four invented filenames fail the first check by string search. `examined` separates
  "I read these and found nothing" from "I did not look", which run `w2` could not.
  The counters are kept apart (AP-20): `findings_reported` and `findings_grounded` on every
  `WorkerResult`. Equal numbers mean a careful worker; a large gap means one that is inventing, and
  a single number cannot say which. Discarded findings are written INTO the artifact, because a
  reader who cannot see six thrown-out claims reads the silence as diligence.
- **CLOSED 2026-09-11 by ADR-021: the worker context budget starved every run.** `s1`, the first
  run with the full pipeline, produced nothing while every layer reported honestly. Measured after
  the fact: one task named seven files totalling 19,979 tokens against a 6,000-token budget, and the
  playbook — packed first, by design — took 1,101 of it. The worker received one file, said so, and
  was correctly marked degraded. **The system was working exactly as built and the number was
  wrong.** Budget is now derived from `min_context_tokens` (32,000 → 21,000), reference and subject
  get separate shares so neither can starve the other, and G2 shows measured context per task with a
  warning naming anything over budget.
  The lesson generalises past the number: `WORKER_CONTEXT_BUDGET` was recorded as a §4.5 placeholder
  and was still wrong by a factor of four for four steps, because **a placeholder nobody exercises is
  indistinguishable from a correct value.** The register told us it was unmeasured; only a run told
  us it was wrong.
- **CLOSED 2026-09-11 — OQ-01 is answered, by measurement.** See ADR-006's amendment for the table.
  `mistral-nemo` (the MID head, chosen by price) scored **0/5**; `llama-4-scout` scored **4/5 at
  $0.0004 a call**; frontier scored the same 4/5 for **22× the cost**. The MID chain now leads with
  the measured model and `mistral-nemo` is removed rather than demoted — a chain that falls back to
  a model which cannot do the task is the capability-homogeneity failure ADR-006 already forbids for
  structured outputs, just quieter.
  Two hypotheses died here and both were mine: the worker prompt was not the constraint (two models
  scored 4/5 on the identical prompt), and ADR-019's evidence match is not too strict (ten claims,
  zero discarded). The second had been carried as an open §4.5 number since ADR-019 was written.
- **CORRECTED 2026-09-11: the ADR-006 measurement was taken on one sample per model.** Re-running
  `llama-4-scout` on the identical fixture gave **3/5** where the sweep gave 4/5, with nothing
  changed between them — and a tier decision had already been made on the first number. The
  direction of that decision is unaffected (0/5 versus 3-4/5 is not a variance story), but the
  precision claimed for it was not earned. `calibrate --runs N` now reports every run's score plus
  which defects are found **always**, **sometimes** and **never**, because a defect caught every
  time and one caught a third of the time are different facts and a mean hides which is which.
- **CLOSED 2026-09-11: the 100% discard rate had a specific cause, not a threshold.** See ADR-019's
  amendment. Replaying `s4`'s three rejected quotes against the corrected matcher: all three now
  pass. The hypothesis recorded at the time — that the planner's "provide evidence, impact,
  severity" boilerplate was teaching the model to put prose in the evidence field — was **wrong**,
  and it was wrong in the useful direction: the models were quoting real lines all along.
- **DONE 2026-09-11, and the measurement is why.** Run `s5` was the clean before/after on the two
  previous changes and it claimed **15 findings, all 15 discarded**. Reading the rejected quotes gave
  two distinct causes, neither guessed:
  - **Elision.** `def check_langsmith(...) -> TelemetryStatus: ... return TelemetryStatus(False, ...)`
    joins two real but non-adjacent fragments. Both are in the file; the joined string is not. Same
    family as the docstring delimiter — real content with a formatting convention attached — and the
    matcher now splits on elisions as well as newlines, requiring every fragment to be present so an
    ellipsis cannot smuggle an invented one.
  - **The claims were descriptions, again and mostly.** "Telemetry errors are detected and
    classified". "Settings are properly configured for telemetry". Correct statements about working
    code, correctly cited, worth nothing. `Finding.failure` is now required — the condition that
    triggers the bad behaviour and what happens — and a finding naming no failure is rejected as
    `NOT_A_DEFECT`. **Citation checking proves a model read the file; only this asks whether it
    found anything.**
  Waiting for this measurement was the right call and it changed the design: the failure field was
  planned as a guess about descriptions, and the run showed elision was an equally large cause that
  no amount of thinking about the schema would have surfaced.
- **`s5` scoring zero where `s4` scored three is an improvement, not a regression.** All three of
  `s4`'s "verified" findings were descriptions that the current checks reject. A number going down
  because the measurement got honest is the opposite of a regression, and the run report should
  eventually be able to say so rather than leaving a reader to work it out.
- **STILL OPEN: three of the four tiers are still unbenchmarked.** The enhancer, planner and
  synthesizer have no fixture. "It produced plausible output" is what `mistral-nemo` produced for
  four steps of this project, and it is not a measurement.
- **STILL OPEN: `models --suggest` still orders by price and would re-introduce the 0/5 worker.**
  The fix lives in the tool, not the config: a fresh `--suggest` on a new machine reproduces exactly
  the defect just removed. Until it refuses to propose an uncalibrated worker model, `models.toml`'s
  comments are the only thing preventing it.
- **STILL OPEN: `lost-cause` was missed by both capable models**, and the scorer cannot yet say
  whether that is a real miss or an artifact. A single finding citing lines 43-46 overlaps both
  `retry-on-fatal` (38-45) and `lost-cause` (46), and `score()` credits the first match only — so
  one finding covering two adjacent defects hides one of them. `calibrate --model
  meta-llama/llama-4-scout --show` distinguishes them; the scorer should credit every overlapping
  defect, not the first.
- ~~the worker prompt's incentives are asymmetric~~ **DISPROVED 2026-09-11.** Recorded as the
  leading suspect for the 0/5 result and falsified by the sweep: two models scored 4/5 on the same
  prompt. Kept, like the reasoning-budget and `include_raw` hypotheses, because a plausible,
  load-bearing, wrong theory is what this section is for.
- **STILL OPEN: one fixture, five defects, one file, one language.** Recall against it is a floor
  and nothing more. It says nothing about defects nobody planted, and a change that raises this
  score may be overfitting to it.
- **STILL OPEN: `reference_share = 0.25` is the judgement call this ADR did not remove** (§4.5). It
  is the one number in the context path with no measurement behind it, and it decides how much
  playbook a worker sees.
- **STILL OPEN: the budget is a floor across the whole chain, not a per-model window.** A model with
  a 200,000-token context is budgeted as if it had 32,000, because the registry stores the floor and
  not the per-model length. That is a large amount of wasted capacity and the stated reversal
  condition for ADR-021.
- **The synthesizer has never run against a live model.** Every prior step in this project has had
  at least one defect that only a live run found, and there is no reason to expect this one to be
  different. The most likely failure mode given the pattern so far: a model that cites ids
  correctly and writes a summary that is accurate about nothing, which no check here would catch.
- **`SYNTHESIS_MAX_TOKENS = 3072` and the synthesizer's FRONTIER tier are unmeasured** (§4.5). The
  tier follows ADR-006's cost-asymmetry rule — one call decides what the user reads — but that is
  reasoning, not a measurement, and the synthesis is now the largest prompt in the system.
- **Nothing bounds how many findings reach the synthesizer.** Twelve workers at three findings each
  is thirty-six, and the prompt grows linearly with no cap and no truncation notice. `MAX_FANOUT`
  bounds the workers, not their output. A run that hits the context limit here would fail at the
  last step, after paying for everything.
- **STILL OPEN: the evidence match may be too strict, and the number is not measured.** An exact
  whitespace-normalised match will discard findings that are true but paraphrased. The trade is
  deliberate — a dropped true finding shows up in the counters and the trace, an invented one that
  passes does not — but the drop RATE is a §4.5 number with no measurement behind it. Step 1.8 owes
  it. If it is high the answer is a looser match with a recorded threshold, not the removal of the
  check.
- **STILL OPEN: grounding makes a finding falsifiable, not true.** A worker can quote a real line
  and draw a wrong conclusion from it, and nothing here notices. Phase 2's adversarial verification
  remains the answer; ADR-019 only makes the claims cheap for it to check.
- **CLOSED 2026-09-11: the analysed root is now checkpointed.** `WorkflowState.source_root` records
  the tree a run was planned against, and `resume` reads state with a thread-only config BEFORE
  building the real one so it can recover that root rather than defaulting to the project root. The
  old behaviour analysed different files than the plan named and produced a plausible report about
  them — a wrong answer, not an inconvenience.
- **ADR-018's empty-inputs rule is a narrowing and will eventually fire on legitimate work.** The
  first capability that needs no source — "summarise the playbook's position on retries" is the
  obvious one — makes it wrong. The reversal is explicit in the ADR: remove the empty-inputs rule,
  keep the existence check.
- **STILL OPEN: nothing verifies that a finding cites something real.** The no-source prompt is an
  instruction, not a guarantee, and it does not cover the harder case — a worker that WAS given
  `auth.py` and cites a line number that is not in it. Phase 2's adversarial verification is the
  designed answer; until it exists, worker output is unverified by construction and this document
  should not imply otherwise.
- **`WORKER_CONTEXT_BUDGET = 6_000`, `MAX_FILE_BYTES = 200_000` and `MAX_FILES_PER_INPUT = 25` are
  placeholders** (§4.5), sized so twelve workers stay inside the 32,000-token floor `doctor`
  enforces. None is measured. Step 1.8 owes all three, and they now sit alongside `MAX_FANOUT`, the
  semaphore, the retry count, `CHARS_PER_TOKEN_ESTIMATE`, `min_context_tokens` and
  `EVAL_MAX_FAILURE_RATE` on that list.
- **The source reader's secrets deny-list is a name-and-suffix match, not a scanner.** It stops
  `.env`, `*.pem` and friends. It does NOT stop a credential hard-coded in a `.py` file the plan
  named, and nothing here should be read as a claim that it does. ADR-016 removed the need for a
  sandbox; it did not remove the need to think about what leaves the machine.
- **ADR-017's dispatch-time read cannot serve a task that discovers what it needs mid-analysis.**
  That is the stated reversal condition and it is a real limitation, not a hypothetical one: a task
  like "follow the auth flow wherever it goes" is not expressible under this design.
- **Worker behaviour has never run against a live model.** 308 deterministic tests drive the node
  with a fake that always returns a well-formed `WorkerReport`. Every prior step in this project has
  had at least one defect that only a live run found, and there is no reason to expect this one to
  be different.
- **STILL OPEN: the USD budget ceiling has never been able to fire.** ADR-013's `Budget.max_usd` was
  compared against a total that was structurally always 0.0, so only the token ceiling was ever a
  real guard. It should work now that costs are real, but "should" is the word that produced this
  entry — it stays open until a run is deliberately driven into the USD ceiling and stops.
- **VERIFIED LIVE 2026-09-11: the 429 path works.** A shared-pool overload on `llama-4-scout`
  (DeepInfra, `engine_overloaded`) was classified `RATE_LIMIT` and reported with the provider's own
  `remedy_hint` in the body. The classifier's second real failure, and this time it was right.
  It also exposed a defect in `calibrate`: pinning a model for measurement removes the fallback
  chain, so one transient upstream error ended the whole run. Falling back would be worse than
  failing — it would measure a different model and label the number with this one — so the pinned
  model is now retried with a backoff instead.
- **STILL OPEN: `ErrorEnvelope` drops the remedy.** `remedy_of()` extracts the provider's own
  suggested fix and `DynaflowsError` carries it as a dynamic attribute, but the envelope that
  crosses into `WorkerResult` has only `code`, `message` and `attempts`. So the one actionable
  sentence the provider sent is available at the gateway boundary and gone by the time a user reads
  the failure.
- `gateway/invoker.py`'s error classifier has now met exactly ONE real failure (402) and was wrong
  about it. 429, 401, 500 and timeout remain unverified against live traffic — and the 402 is the
  reason to treat that as a real gap rather than a formality.
- **Superseded 2026-09-11:** ~~the classifier is unverified against a live provider~~ The status-code
  and class-name mapping was written from documentation, not from observed exceptions, and the
  consequences of getting it wrong are not cosmetic: a 401 classified as retryable burns the whole
  chain, a 429 classified as fatal ends a run that would have succeeded. Eighteen tests drive it with
  fakes; only real traffic closes it.
- The cache's ADR-013 limitation is now live code: a provider changing the model behind a pinned id
  serves stale responses indefinitely. `dynaflows cache --clear` is the remedy and it is manual.
- `MAX_FANOUT = 12` is now enforced by `Plan`'s schema, and `PlanTask.depends_on` is rejected
  outright while OQ-02 is open — a dependency that is silently ignored produces a plan running in the
  wrong order with no error anywhere.
- `FAN_OUT_KEYS` binds the reducer annotations to a declared list, and the pair of architecture tests
  keeps them in step. **It does not detect a NEW fan-out node writing a key nobody declared** — only
  LangGraph's runtime `InvalidUpdateError` catches that, which is why a real six-way fan-out runs in
  the deterministic tier rather than only the annotations being inspected. Recorded so the check is
  not mistaken for complete.
- **ADR-011's feedback loop is NOT implemented.** The ADR calls a G2 rejection writing LangSmith
  feedback "the single highest-value observability decision in the project", and step 1.5 shipped the
  gate without it. The blocker is real — the gateway does not yet surface the LangSmith run id that
  `create_feedback` needs — but the consequence is that every rejection is currently a training
  signal thrown away. It belongs in step 1.6, where the invoker is being touched anyway.
- The worker catalogue registers exactly **one** capability, `analyse`. That is AP-11 applied
  honestly rather than a placeholder: `verify` arrives in Phase 2 with the node that performs it.
  A twelve-way fan-out of `analyse` tasks with different objectives, inputs and anchors is still
  Fan-out-and-Synthesize.
- ADR-016 is currently unenforced. The lint and `tests/architecture/test_worker_write_boundary.py`
  it names arrive in step 1.6, with their subject. Until then it is a rule with nothing reading code,
  which is precisely the state AP-19 says not to mistake for a guarantee.
- The `frontier` tier has a chain of one, so ADR-010's tier-fallback layer is inert for the tier
  where failure is most expensive — the planner runs before the fan-out, so a 429 there ends the run
  before any work happens. A second entry from a different family is a config change, not a code one.
- ADR-006 checks capability homogeneity in two dimensions (structured output, context length) and not
  a third: **latency class**. `--suggest` now excludes `:batch` endpoints from every tier and says so
  in its output, but `doctor` does **not** reject a `:batch` id pasted in by hand. That enforcement is
  deliberately absent: no chain has ever contained one, so the rule would have no subject (AP-11).
  Add it the first time one appears.
- What a `:batch` endpoint actually does behind this gateway is **unverified**. It either blocks far
  longer than a human at a gate will tolerate, or it times out and burns three retries; which one is
  unknown, because checking costs real credits and the answer changes nothing — both are unusable
  here. Recorded as unverified rather than asserted (AP-19 habit 3).
- **Idempotency is unresolved (OQ-07).** ADR-007 makes *gate* re-execution safe. It says nothing about
  a `worker` node re-executing after a crash and re-issuing a billed provider call. §3.3 says this
  needs an idempotency key; this document does not yet specify one. Named here rather than left to be
  discovered by a duplicated bill.
- ADR-004's `EVAL_MAX_FAILURE_RATE` default of 0.34 is arbitrary. It should be derived from what a
  synthesis can usefully degrade to, which is a measurement nobody has taken.
- ADR-012's probe ran on aarch64 Linux, not on the macOS arm64 host this project is developed on.
  Closed only when `dynaflows doctor` has run there.

**Learned on 2026-09-11, third pass — the first real provider failure, and the ladder got it wrong
three ways.** A 402 from OpenRouter ("you requested up to 65536 tokens, but can only afford 33333")
hit the planner. §7 had said for two steps that the error classifier was *unverified against live
traffic* and that "only real traffic closes it". This is what real traffic found:

1. **402 was classified `MODEL_UNAVAILABLE`, which is retryable.** So a request that could never
   succeed was sent three times before moving on. The distinction that was missing: a model that is
   *down* may come back, so retrying is reasonable; a request you cannot *afford* costs exactly the
   same on every attempt. `INSUFFICIENT_CREDIT` is now its own code — not retryable, but still not
   fatal, because the next entry in the chain may well be affordable, which is the whole reason a
   chain has more than one model.

2. **The root cause was ours: we never set `max_tokens`.** Providers price a request as prompt plus
   the **full output allowance**, so an unset ceiling reserves the model's maximum — 65,536 here —
   and the account was refused for a request that would have used a fraction of it. The gateway now
   caps every request it sends, and nodes that know their own answer size declare it. A call site
   that forgets can no longer reserve the maximum.

3. **The typed error escaped as a 200-line traceback.** §1.4 types errors precisely so a caller can
   act on them, and the one genuinely useful line — the provider's own `remedy_hint`, naming exactly
   what to change — was buried at the bottom under LangChain internals. Typed errors now render as a
   message plus the remedy, with the resume command, and exit 3.

The shared lesson: **the taxonomy was wrong in a way no fake could have shown.** Eighteen tests drove
the classifier with invented exceptions and all of them passed, because they asserted the mapping I
had written rather than the mapping the provider needed. A test can only check the rule you thought
of; live traffic is what supplies the rule you did not.

**Learned on 2026-09-11, second pass — two things the ledger was quietly not counting.**
A live run at gate G1 exposed both, and neither had a failing test because both reported a
*plausible* number rather than an error.

1. **Every structured call recorded 0 tokens and $0.00.** `with_structured_output()` returns only
   the parsed model and discards the `AIMessage` carrying `usage_metadata`, so the invoker never saw
   it. The ledger, ADR-010's budget ceiling and the G2 estimate were all counting nothing — and
   counting nothing looks exactly like a cheap run. Fixed with `include_raw=True`, which returns the
   raw message alongside the parsed object. Zeros are honest when a provider sends none; they were
   not honest when we threw the message away.
2. **ADR-004's first rule was specified and never implemented.** "Every plan task has exactly one
   `WorkerResult`" is rule 1 of the evaluator, and without it five planned tasks with zero results
   reported `passed=True` — a vacuous pass, because nothing came back to fail. A missing result is
   not a silent success: it means a branch never ran or never returned, which is strictly worse than
   one that failed and said so. The report now carries `reasons`, so the gap is named rather than
   implied by a boolean.

The general shape, and it is the third time this project has hit it: **a wrong number is harder to
notice than an error.** Both of these passed every test, rendered fine, and would have been believed.

**Learned on 2026-09-11 — the first human at a live gate got stuck in it.**
Gate G1 worked on its first real run: a good rewrite, two substantive assumptions declared, one
small-tier call. Then the human chose `edit`, had no `$EDITOR` set, and hit a fallback that was wrong
twice over — a single-line prompt for a five-line brief, with no default, so an empty Enter re-asked
forever. There was no way out of the gate except Ctrl-C.

**A gate the user cannot leave is worse than no gate.** ADR-005's whole argument is that stopping
here is cheap; a stop you cannot exit converts that into the most expensive kind of interruption.

Three rules came out of it, and they generalise past this one prompt:

1. **Every interactive branch needs a way out that is not Ctrl-C.** Empty input now means "keep the
   text", because "I changed my mind about editing" is the likeliest reason someone submits nothing.
2. **A fallback is a code path, and untested code paths are where this project keeps finding bugs.**
   The editor path had no test at all — it was the only branch of `_ask_gate` nothing exercised.
3. **Defaults should assume the user is not you.** With no `$EDITOR` set, the editor search now
   prefers `nano` over `vim`/`vi`: someone who never configured one is unlikely to be a vi user, and
   dropping them into modal editing unannounced is its own trap.

What held up under the same failure, and is worth keeping: Ctrl-C lost nothing. The thread was
checkpointed at the gate, `resume` re-presented the identical text with the assumptions intact, and
the enhancer call count stayed at 1 — ADR-007 and ADR-008 paying off on the first run that tested
them for real.

**Learned on 2026-09-10, fourth pass — 204 green tests and the command was still broken.**
`dynaflows run` built its config WITHOUT a gateway, so every real run failed inside `enhance_prompt`
with CONFIG_INVALID while the whole suite stayed green. Two causes, and the second is the one worth
keeping:

1. The graph was tested and the *wiring that feeds it* was not. Unit tests constructed their own
   config and passed a fake gateway directly, so they exercised the node and never the command. The
   fix is `tests/unit/test_cli_run.py`, which drives the real Typer command with `get_gateway`
   patched at the factory boundary.
2. The edit that should have added the gateway was a string replacement that **silently did not
   match** — a formatter had reshaped the target line first. Other replacements in the same batch
   asserted their match; this one did not, so it failed quietly and looked like success. Any
   mechanical edit that is not asserted is a change that might not have happened.

**Learned on 2026-09-10, third pass — the CI step that could never have passed.** The workflow ran
`dynaflows doctor --offline` and required exit 0, on a runner that has no credentials and never will.
`doctor` was correct; the assertion was impossible. It went unnoticed because CI had not run against
a commit that reached that step until the repository had a remote.

The general form is worth more than the fix: **a check whose expected result was never derived from
the environment it runs in is not a check.** CI's environment differs from a developer's in exactly
one important way here — no secrets — and the step was written as if that difference did not exist.
The corrected step asserts the *failure* instead, which is a real test: it proves the checks execute
against the installed package, that the exit code is honest, and it breaks loudly if `doctor` ever
starts passing without credentials.

Also corrected: `actions/checkout` and `astral-sh/setup-uv` were pinned to majors that GitHub had
already moved off Node 20 for. The available majors were checked with `git ls-remote --tags` rather
than recalled (AP-19 habit 3), and both are now on v7.

**Learned on 2026-09-10, second pass — three bugs, one root cause: data crossing a boundary that
interprets it.** `models --suggest` printed through Rich, which read the TOML header `[tiers.small]`
as a style tag and swallowed it, and turned a model id ending `:free` into an emoji because `:free:`
is Rich's emoji shorthand — so the pasted block was invalid TOML and the doctor's own output showed a
corrupted model id. Rich also hard-wraps to the terminal, which would have split an id across lines
on a narrow one. Separately, `doctor`'s environment check called `check_env()` with no argument and
fell through to `os.environ`, ignoring the settings it was handed, and `get_settings()` wrote the
`.env` file into `os.environ` as a side effect — so one call anywhere in a test session leaked a
developer's real credentials into every later test, which is exactly how it was found.

The general rule now applied in both places: **anything that came from outside is data, and must be
passed as data.** Model ids go through Rich as `Text`; pasteable output is printed with markup
disabled and soft wrapping; `parse_dotenv` is pure and composition happens in a visible `resolve_env`;
`Settings` carries `missing_required` computed from the same mapping every other field was read from.

**Learned on 2026-09-10, and worth more than the fixes:** a deterministic-tier test asserted that
the shipped `config/models.toml` was *unpopulated*. It passed continuously and then failed the first
time the project was used correctly, because populating the registry is the intended next step. A
test that encodes a transient state as a permanent invariant punishes progress; the assertion now
checks that the config's `version` string and its chains tell the same story, which is invariant.
The general form: before asserting a fact about a file, ask whether that file is designed to change.

**Closed by verification on 2026-09-10, with real credentials** (the network checks that had never
executed in the project's life, per the note above — this is what closed them):

| Check | Result |
|---|---|
| `openrouter` | authenticated; **338** endpoints support structured outputs |
| `langsmith` | reachable, project `dynaflows` |
| `tier capability` | every configured model in all four chains honours `json_schema` |
| `handshake` | structured output honoured, **through the full ADR-010 ladder** |

The handshake is the one that matters most. It is not a bare HTTP call: it runs registry → cache →
breaker → semaphore → timeout → invoker → provider → parse, so the whole chokepoint is exercised
end to end by `make doctor`. `probe_structured` was rewritten in step 1.2 to go through the gateway
precisely so that this check tests the shipped path (AP-11) rather than a parallel one.

**What this does NOT close:** every response so far has been a success. The error classifier in
`gateway/invoker.py` — which decides whether a failure retries, falls through or aborts — has still
never seen a real 429, 401 or timeout.

**Closed by verification on 2026-09-10** (Phase 0):
- *"the deterministic tier can be 100% green with no network and no provider"* — 37 tests, 0.09s.
- *"ADR-010's gateway boundary is enforceable by lint"* — `scripts/lint_architecture.py`, and
  `tests/architecture/test_gateway_boundary.py` proves the linter actually catches a violation
  rather than merely passing on clean code.
- *"SQLite FTS5 + bm25 is present"* — now re-checked by `doctor` on whatever machine runs it, not
  only in a one-off probe.

**Closed by verification on 2026-08-31** (moved out of the gap list, kept for the record):
- *"`AsyncSqliteSaver` exists and is importable"* — was an assumption in ADR-008. Now checked.
- *"SQLite ships FTS5 with `bm25()`, so ADR-009 needs no new dependency"* — was the load-bearing claim
  of the whole retrieval design, and was unverified when written. Now checked: `sqlite3` 3.53.1,
  `CREATE VIRTUAL TABLE … USING fts5` succeeds.
- *"The intended dependency tree installs on Python 3.14"* — see ADR-012.

### Opened or sharpened by the first live `change` runs, 2026-09-22

- **The `assumptions` field is filling with process narration.** "The request is a work request, not
  a question" and "The relevant files are in the catalogue" are the enhancer describing its own steps,
  not judgement calls made on the user's behalf. A step past the existing "a hedge is accepted as an
  assumption" gap, and it trains the reader to skip the one field meant to surface real assumptions.
- **`build_source_map()` is at 72% of its 6,000-token budget and grows with the source tree.** Unlike
  the section map it will not 402 -- it truncates, and `SourceMap.render()` says so in the prompt, but
  nothing surfaces it at G2 the way the section map now does. The quieter failure of the two.
- **The section map's truncation path is tested and never exercised.** The budget equals the current
  corpus size, so no production run has truncated. The tests are the only evidence it behaves.
- **G2's plan table still shows `context_tokens` and an over-budget warning for a WRITE plan.**
  Leftover read-pipeline machinery: no worker receives a context budget in that pipeline, so the
  number describes nothing. A number on a gate that means nothing is the thing §6 keeps finding.
- **Nothing lists or cleans up dead threads.** A halted run leaves a checkpoint row in `state.db`
  forever. Worktrees are discarded when the agent never started (ADR-025 amendment), but there is no
  `dynaflows threads` to show what is outstanding.
- **STILL THE LARGEST GAP: the tool's central claim is unmeasured.** Five live briefs in September --
  three byte-identical to the prompt, one destroyed by a free model, one untested. `calibrate
  --capability answer` has had a fixture and a scorer and NO CALLER since Phase 0 (AP-11). Nothing
  anywhere shows that a sharpened brief makes a coding agent do better work, and that is what the
  whole design rests on.
