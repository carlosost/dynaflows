# Experiment 001: does orchestration find more real bugs than one agent at the same cost?

**Status:** steps 0 and 1 done, 2026-12-13. Two meter-check runs made; no scored run yet. Numbers marked *proposed* are settled at step 4,
before the full run, and not changed after it starts.

## The question

Given the same model, the same code and the same money, does splitting a bug hunt across several agents
find more **known, real** defects than one agent does?

**Why this one.** It is the claim the project was built on and never tested. September's only evidence
was withdrawn (lessons 1 and 2 in [`../history/README.md`](../history/README.md)). The equal-cost studies
reviewed cover building software and reasoning, not finding defects in an existing repository.

**What it cannot show.** It is small, uses one Python repository, and tests one kind of task. It can
justify stopping or looking further. It cannot prove a general law.

## Tasks: real bugs this repository later fixed

Each task is the source as it stood **before** a fix, with the bug's location and mechanism known from
the fix commit. This beats planted defects: nobody wrote these to be found.

| ID | Snapshot | Where | The bug | Fixed in |
|---|---|---|---|---|
| K1 | `c1fff87` | `playbook/store.py` 86-90, 129-133 | FTS5 delete is handed empty strings, so old index entries survive | `0a1cae7` |
| K2 | `c1fff87` | `playbook/chunker.py` 60-61, 94 | Two same-titled sibling headings get the same primary key and abort the file | `d2f4b6b` |
| K3 | `c1fff87` | `gateway/client.py` 205-211 | Failed fallback attempts never reach the cost ledger | `59d3046` |
| K4 | `c1fff87` | `graph/nodes.py` 251-264 | Hand-written ledger delta drops `fallbacks` and `calls_unpriced` | `9074999` |
| K5 | `623224e` | `contracts/state.py` 207-224 | The ledger reducer drops `calls_unpriced` | `6a0e5b9` |

The code for all five was checked at those commits on 2026-12-13. Two more candidates need checking in
step 2: the worker result built outside its never-raise guard (`f8374cf`), and the 402 ceiling that is
ignored (`58ff7a4`).

One run audits one package (`playbook`, `gateway`, `graph`, or `contracts`), and is told the scope but
not how many bugs there are or what kind.

**Keeping the answers out of reach.** Export with `git archive` into a temporary directory: no `.git`, no
`docs/`, no `history/`. Run with `--restricted`, `--strict-mcp-config` and only `Read`, `Grep` and
`Glob`: no shell, no web, no personal settings, and file access confined to the export. The shell stays
out because the answers are elsewhere on the same disk. So no arm can execute code, which limits every
arm equally. `experiments/001/run_arm.py` does this.
Comments in the source may still hint at something; that affects every arm equally.

## Arms: same model everywhere

| Arm | What runs | Why |
|---|---|---|
| **S** | One `claude -p` session | Baseline |
| **S+** | S plus one sentence: check each finding against the code, then look again for what you missed | The published study found one sentence recovered most of the multi-agent gain for one model |
| **S×k** | Independent S runs, merged, repeated until they cost as much as W | **The control that matters.** Otherwise W may win just by spending more |
| **W** | A fixed Claude Code workflow: three lenses in parallel, merge, verify | Orchestration you can use today |
| **D** | dynaflows' read pipeline with `--no-enhance`, every tier pinned to the same model through OpenRouter | The existing code. **Runs only if W beats S×k** |

D is last because it needs the most setup, spends real API money, and its workers have no tools. If
ready-made orchestration cannot beat one agent here, there is little reason to expect D to.

**Output, identical for all arms:** at most 5 ranked findings per run, each with file, lines, verbatim
quote and failure mechanism. The cap stops an arm from winning by listing everything. Merged arms are
cut to 5 as well, by a rule written in code: most runs agreeing first, then best rank.

## Scoring: no model as judge

- **Hit** = the finding overlaps the known lines **and** matches the mechanism pattern in the manifest.
  Both, because line overlap alone rewards vague findings. The two ideas exist separately in
  `calibration/harness.py` (`Defect.covers` and `Question.satisfied_by`).
- **Primary measure:** known bugs found, out of those in scope, at equal cost.
- **Also recorded:** cost, tokens, time, findings whose quote is not in the file, and how much repeats of
  the same arm disagree.
- **Not scored:** other findings. Some may be real bugs nobody knew about, so precision is not claimed.
- Near misses are listed and read by a person, but the score does not change.

## Steps, each with a way out

| # | Step | Done when | Stop or change if |
|---|---|---|---|
| 0 ✅ | **Fix the instrument.** `calibrate --runs N` must reach the provider N times. Get `make check` green | A test fails on today's code and passes after: 3 runs, 3 provider calls | |
| 1 ✅ | **Check the meter.** One S and one W on one task | `total_cost_usd` is confirmed to include workflow subagents, and isolation holds | Cost excludes subagents: count tokens from the transcripts |
| 2 | **Write the manifest.** K1 to K5 and candidates, with ranges and patterns | Tests assert every range against the source at its commit, and that each fix commit touches it | Fewer than 5 survive: find more before continuing |
| 3 | **Pilot S** once per package, 4 runs | S finds between 20% and 80% of known bugs | Outside that range: change the model once, then stop if it is still outside. The tasks cannot tell the arms apart |
| 4 | **Freeze.** Commit prompts, workflow script, model, budgets and the rule below | The commit exists before any full run | |
| 5 | **Full run** of S, S+ and W, then S×k matched to W's actual cost. 3 repeats *(proposed)* | Every run is saved, failures included | The spending ceiling is reached: report what there is as incomplete |
| 6 | **Write the result** in this file, whatever it says | Result, raw data and decision are recorded | |

Steps 0 to 3 are the cheap part, and any of them can end the experiment.

## The decision rule

The 15-point threshold was agreed by Carlos on 2026-12-13, before any run. The rest is fixed at step 4.

| Result | Then |
|---|---|
| W finds at least **15 percentage points** more than **S×k**, and is ahead in at least 2 of 3 repeats | Orchestration pays here. Run D, then repeat on a second repository |
| S+ is within 5 points of W at lower cost | The useful thing is the sentence. Publish that, and build no orchestration |
| Anything else | **Stop building orchestration.** Archive the read pipeline too, keep the harness and the result |

With about 5 bugs and 3 repeats, one bug is worth roughly 20 points in a repeat. So this detects only a
**large** effect. That is deliberate: a small one would not justify building a tool.

## Not being built

No dashboard, no new agent patterns, no general benchmark framework, no prompt enhancer, no support for
more providers. The runner is one script around the existing `executor/agent.py`.

## Open, for Carlos

1. **Spending ceiling** for step 5. Best set after step 1, when a run's real cost is known.
   `claude -p` runs count against your plan limits; D would be billed by OpenRouter.
2. **Model.** Suggested: Sonnet first, moving down if S finds nearly everything and up if it finds nearly
   nothing. Step 3 decides.
3. **A second repository** of yours with a history of real bug fixes, only if the first result is
   positive.

## Step 1 result: the meter works (2026-12-13)

One S and one three-agent W on `playbook` at `c1fff87`, with Sonnet 5.5 at medium effort. Raw output is in
`001/results/step-1.tar.gz`. **These are not scored runs** and are not reused in step 5.

| | S | W |
|---|---|---|
| Reported cost | $0.1144 | $0.2661 |
| Same, recomputed from tokens at published prices | $0.1144 | $0.2661 |
| Of which subagents | none | $0.1776 |
| Of which the main agent | $0.1144 | $0.0885 |
| Wall time | 31 s | 34 s |

**Does the cost include subagents? Yes.** W's total holds 39,191 tokens of 5-minute cache writes and
7,626 output tokens that the main loop's own usage does not. The
[documentation](https://code.claude.com/docs/en/agent-sdk/cost-tracking) says the same. Use
`total_cost_usd` or `modelUsage`, never `usage`, which covers the main loop only. These are client-side
estimates at list price, so they suit comparing arms, not checking a bill.

**Does isolation hold? Yes for what was observed.** S had three read tools and no MCP servers, and every
file it opened was inside the export. `/context`, which calls no model, lists no memory files with
`--restricted`, and lists the personal `CLAUDE.md` without it. **Not observed:** which files W's
subagents opened. Their transcripts were not saved, because the sandbox these runs were launched from
blocks writes to `~/.claude`. They had no shell or web tool to inherit. Check this in step 3.

**Defects found in the runner**, fixed and covered by `tests/unit/test_experiment_001.py`. The fixed W
path has not been run live yet:

1. The main agent altered a quote while relaying it (`>` became `&gt;`), which would score as an invented
   citation. Findings are now read from the workflow's own output file.
2. A run with a workflow emits two result events, and the first is empty. Only the last counts.
3. The merge compared first lines, so `87-89` and `86-90` used two of five places. It now uses overlap,
   and S×k and W share the same code.

**A third of W's cost was its main agent**, partly from repeating the findings. It no longer does. Some of
this overhead is real and stays in W's cost.

### A warning for step 3

S found **both** known bugs in this package, K1 and K2, as its first two findings. W also found both, at
2.3 times the cost. One run each is not a result, but if it repeats, S is above the 80% limit and Sonnet
is too strong for these tasks to show any difference between arms. Step 3 decides, under the rule already
written: change the model once, then stop.

Both arms also reported a real bug nobody had recorded: an underlined Markdown heading leaks its `=====`
line into the chunk body (`playbook/chunker.py`). It was reproduced on current code and is **not** added
to the task list, because a bug found by an arm would favour that arm.

## Result

*Empty until step 6.*
