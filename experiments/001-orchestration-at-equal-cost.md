# Experiment 001: does orchestration find more real bugs than one agent at the same cost?

**Status:** finished, 2026-12-13. **Result: STOP.** The workflow found no more than one agent did for the
same money. See [Result](#result-stop-2026-12-13). Numbers marked *proposed* are settled at step 4,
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

The answer key is [`001/manifest.toml`](001/manifest.toml): 11 bugs in 4 packages.

| Package | Snapshot | Bugs | Needs two files |
|---|---|---|---|
| `playbook` | `c1fff87` | P1 stale search index, P2 key collision | |
| `gateway` | `45610d1` | G1 token usage lost, G2 out-of-credit retried as an outage, G3 failed calls not in the ledger | |
| `contracts` | `1fa0730` | C1 reducer drops a field, C2 empty report counts as output, C3 degraded runs pass | C1, C3 |
| `graph` | `1490a8c` | R1 long answer kills the run, R2 uncited answer is `ok`, R3 ledger delta drops fields | R1, R2, R3 |

Every one was **made to happen** at its snapshot and shown **not to happen** at its fix
(`001/reproduce.py`). Tests assert each range against the code at that commit.

*Changed in step 2, before any scored run:* the first plan listed five bugs, K1 to K5, three of them at
other snapshots. K1 and K2 are now P1 and P2, K3 is G3, K4 is R3 and K5 is C1. The six added are mostly
harder, because step 1 suggested the first set was too easy. One candidate was dropped: a price table that
was never filled, because the code's own comments defended it as intended.

One run audits one package, and is told the scope but not how many bugs there are or what kind.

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
| **S×k** | Independent S runs, merged, added while more than half a run's cost is missing to match W. The first one is arm S | **The control that matters.** Otherwise W may win just by spending more |
| **W** | A fixed Claude Code workflow: three lenses in parallel, one fresh agent that can only reject findings, then the same merge | Orchestration you can use today |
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
| 2 ✅ | **Write the manifest.** Bugs with ranges and patterns, each reproduced | Tests assert every range against the source at its commit, and that each fix commit touches it | Fewer than 5 survive: find more before continuing |
| 3 ✅ | **Pilot S** 4 times on each package, 16 runs, $6 ceiling. One W run, to see what subagents open | S finds between 20% and 80% of known bugs, averaged over packages | Outside that range: change the model once, then stop if it is still outside. The tasks cannot tell the arms apart |
| 4 ✅ | **Freeze.** Commit prompts, workflow script, model, budgets and the rule below | The commit exists before any full run | |
| 5 ✅ | **Full run** of S, S+ and W, then S×k matched to W's actual cost. 3 repeats, $20 ceiling | Every run is saved, failures included | The spending ceiling is reached: report what there is as incomplete |
| 6 ✅ | **Write the result** in this file, whatever it says | Result, raw data and decision are recorded | |

Steps 0 to 3 are the cheap part, and any of them can end the experiment.

## The decision rule

The 15-point threshold was agreed by Carlos before any run. The rest was fixed at step 4, after the pilot
and before any run it judges. It is code: [`001/decide.py`](001/decide.py). Recall is averaged over the
four packages in each repeat, then over the three repeats. Checked in this order:

| # | Result | Then |
|---|---|---|
| 1 | **S+** beats S by at least 15 points, **and** W is at most 5 points ahead of S+, **and** S+ costs less | The useful thing is the sentence. Publish that, and build no orchestration |
| 2 | **W** beats **S×k** by at least 15 points, **and** is ahead in at least 2 of 3 repeats | Orchestration pays here. Run D, then repeat on a second repository |
| 3 | Anything else | **Stop building orchestration.** Archive the read pipeline too, keep the harness and the result |

Fewer than three complete repeats is **incomplete**, and decides nothing.

*Tightened at step 4:* rule 1 first said only that S+ is within 5 points of W. If no arm beat another, that
would have credited a sentence that did nothing, so S+ must now also beat S.

With 11 bugs, 15 points is about two more bugs. So this detects only a **large** effect. That is deliberate:
a small one would not justify building a tool.

**Failed runs.** A run that errors, hits its cap ($0.75 for S and S+, $2 for W) or loses an agent is repeated
once. Its cost counts toward the ceiling, and not toward the arm. A second failure leaves that repeat
incomplete.

**Known biases.** All packages come from one author and one codebase. The S+ sentence and the checker's
instructions were written after the pilot was seen, unlike the three lens texts; both are generic and name
no kind of bug. Prompt caching makes later runs slightly cheaper than earlier ones, and W runs first in
each cell.

## Not being built

No dashboard, no new agent patterns, no general benchmark framework, no prompt enhancer, no support for
more providers. The runner is one script around the existing `executor/agent.py`.

## Open, for Carlos

1. **Spending ceiling** for step 5. Best set after step 1, when a run's real cost is known.
   `claude -p` runs are charged to whichever account Claude Code is signed in to. D would be billed by OpenRouter.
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

## Step 3 result: the tasks can tell arms apart (2026-12-13)

**S found 38.5% of known bugs, averaged over packages. The gate was 20% to 80%, so it passes**, with Sonnet
5.5 at medium effort and no model change. 16 S runs and one W run cost $2.25 of the $6 ceiling. The answer
key and scorer were committed first (`ea908c8`) and were not changed afterwards. Scores and raw output:
`001/results/step-3/`.

| Package | S recall | Found, out of 4 runs | Mean cost |
|---|---|---|---|
| `playbook` | 88% | P1 4, P2 3 | $0.08 |
| `gateway` | 33% | G1 4, G2 0, G3 0 | $0.12 |
| `contracts` | 33% | C1 4, C2 0, C3 0 | $0.07 |
| `graph` | 0% | R1 0, R2 0, R3 0 | $0.25 |

**The average hides the shape.** A bug was either found nearly every time or never: four bugs in 15 of 16
chances, and seven bugs in 0 of 28. Two consequences for step 5:

- **Repeating S adds almost nothing.** The four pilot runs merged score 41.7%, against 38.5% for one. So
  S×k will probably sit near 42%, and W wins only by finding some of the seven bugs S never finds.
- **The threshold is about two such bugs.** One more bug in a three-bug package moves the average by 8
  points.

**Isolation.** No tool call in any of the 17 runs pointed outside the export. That now includes W's
subagents, whose calls are logged by a hook; this was the gap left by step 1. The corrected W path worked
live. No finding in any run had an invented quote.

**The one W run**, on `contracts`, found C1 and nothing else in the key, as S did, at 3.1 times the cost. It
is one run and is not evidence either way.

**One near miss**, left unscored: a run explained P2 correctly and cited the wrong line of the right file.

### What the score does not show

S's other findings were often real. Two were reproduced on then-current code and are not in the key. Both
were fixed on 2026-12-13, with the heading bug from step 1:

1. **The circuit breaker never closes again.** Its default clock always returns 0.0 (`gateway/breaker.py`),
   so after three failures a model is skipped until the process ends.
2. **The JSON repair call sends the original question where the broken output belongs**
   (`gateway/client.py`, `_repair_request`). The bad output reaches the model only as the excerpt inside
   the validation error.

So "recall of known bugs" understates how useful a run is. It remains the measure because it can be scored
without a judge and treats every arm the same.

### Rules for step 4 that this result makes necessary

- **Do not tune W to the seven missed bugs.** They are known now. W's three lens texts stay as committed in
  `6316077`, before this pilot.
- **The primary measure is recall averaged over the four packages**, as used here.
- **Pilot runs are not reused.** Step 5 runs S again.

## Result: STOP (2026-12-13)

Three complete repeats, 58 runs, $9.89, no failed runs. The decision was made by `001/decide.py`, unchanged
since the freeze (`d445806`).

| Arm | Repeat 1 | Repeat 2 | Repeat 3 | **Mean recall** | Cost per repeat |
|---|---|---|---|---|---|
| S, one agent | 29.2% | 41.7% | 41.7% | **37.5%** | $0.51 |
| S+, one agent and one sentence | 50.0% | 41.7% | 41.7% | **44.4%** | $0.55 |
| S×k, one agent repeated | 41.7% | 41.7% | 41.7% | **41.7%** | $1.36 |
| W, the workflow | 41.7% | 41.7% | 41.7% | **41.7%** | $1.38 |

**Rule 1 fails:** S+ beat S by 6.9 points, not 15. **Rule 2 fails:** W beat S×k by 0.0 points, not 15, and was
ahead in 0 of 3 repeats. That leaves rule 3: stop building orchestration. Arm D is not run.

### What happened

**W and S×k found exactly the same four bugs, every time**: P1, P2, G1 and C1. Neither found any of the other
seven in any repeat. The seven are not one kind of bug. They include single-file ones (G2, G3, C2) and ones
that need two files (C3, R1, R2, R3).

**The extra money bought little.** W cost 2.7 times one agent and gained 4.2 points, all of it from one S run
that cited the wrong line for P2.

**W's checker is not to blame.** It rejected 14 of 113 raw findings, and neither it nor the cut to five
findings lost a known bug. The finders never reported them.

**One sentence found the only extra bug.** S+ found R1 once in three tries. That is one hit and proves
nothing, though S+ was also the cheapest way to 44%.

### What this does and does not show

It shows that for finding known bugs in packages of 600 to 2,500 lines, with Sonnet 5.5 at medium effort
and no ability to run code, **this** three-lens workflow was worth no more than asking one agent three
times.

It does not show that:

- **orchestration never pays.** One model, one workflow design, one kind of task, and one repository by one
  author. Every package fits in a single context. Work too large for one context was not tested, and that is
  where the published study saw gains.
- **the workflow's reports are no better.** Only known bugs were scored. Precision, and the real bugs outside
  the key, were not measured. Three of those were good enough to be fixed.
- **the arms are equal in general.** Four bugs were easy and seven were out of reach, so the test could only
  see W reaching one of the seven. It had 21 chances and took none.

### Evidence and cost

**Changed for publication.** Local paths in the raw output were shortened to `.../<file name>`, in every commit of
this branch, before it was pushed. That rewrote the commit hashes; order, dates and messages were kept, and the
hashes cited here are the published ones. Two things follow. The commit dates are the author's own record of what
was fixed before what, not independent proof. And the statement that no tool call left the export was checked on
the original output and cannot be rechecked from the shortened paths.

`001/results/step-5/` holds every run's findings, the raw output, the log and `decision.json`. No tool call
left the export, no quote was invented, and only Sonnet 5.5 answered. The whole experiment cost $12.74 at
list prices: $0.38 in step 1, $2.25 in step 3, $0.22 for the smoke test and $9.89 here. S×k cost 1.5% less
than W.
