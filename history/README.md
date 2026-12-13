# History: what was built, what was learned, what not to repeat

**Nothing in this directory is live.** It is not imported, linted, type-checked or tested. It sits
outside `docs/` on purpose: `docs/` is the tool's runtime retrieval corpus (ADR-009), and retired
material there would be fed to the planner as current guidance. One leak remains: when dynaflows
analyses its own repository, the file catalogue (ADR-018) still lists these files by name.

| You want | Go to |
|---|---|
| Why the project changed direction | [`2026-12-13-relevance-evaluation.md`](2026-12-13-relevance-evaluation.md) and ADR-028 in `docs/PROJECT_MEMORY.md` |
| What the experiment found | [`../experiments/001-orchestration-at-equal-cost.md`](../experiments/001-orchestration-at-equal-cost.md) |
| The full September record and every ADR | [`../docs/PROJECT_MEMORY.md`](../docs/PROJECT_MEMORY.md) |
| The archived write pipeline | [`write_pipeline/`](write_pipeline/) |
| Raw run artifacts | [`evidence/september-2026.tar.gz`](evidence/september-2026.tar.gz) |
| Everything running as it did in September | `git worktree add ../dynaflows-sept c8a0e77` |

## What was built (2026-08-31 to 2026-09-22, 79 commits)

| Part | Reached | Status now |
|---|---|---|
| Gateway: fallback chains, retries, response cache, cost ledger | Live, several real failures handled | **Live** |
| Playbook retrieval: anchors, then BM25 | Live. BM25 `search()` never ran inside a graph | **Live** |
| Read pipeline: enhance → G1 → plan → G2 → parallel workers → evaluate → synthesize | Completed live runs | **To be archived** (ADR-029). Experiment 001 said stop |
| Citation checking (ADR-019) | Live | **Live, distinctive** |
| Known-answer calibration (ADR-022) | `analyse` ran live; `answer` scorer never had a caller | **Live, distinctive.** Its repeats were broken until 2026-12-13 (lesson 1) |
| Prompt enhancer and `brief` | Live, unreliable | **Retired, not removed.** Use `--no-enhance`. Still wired into the read graph |
| Write pipeline: worktree → coding agent → test comparison → G3 → apply | Completed once, in six attempts, with a partial change | **Archived here** |
| Routing, adversarial verification, loop-until-done, tournament | Never started | **Dropped.** Do not build; they exist elsewhere |

### The write pipeline archive

`write_pipeline/` holds the code as of `c8a0e77`. Whole files are verbatim; `cli_change.py` and
`builder_write.py` are fragments cut from `cli.py` and `graph/builder.py`. **It does not run from
here.** Check out `c8a0e77` to run it.

Left in live code deliberately, to be removed (or not) after experiment 001, because cutting into the
read pipeline right before measuring it would change what is measured:

- `pipeline="write"` in `nodes.plan`, `_write_plan_violation`, `WRITE_PLANNER_SYSTEM`
- the `implement` capability, and the write-only types in `contracts/state.py`
- `repo`/agent/suite dependencies in `graph/deps.py`, and the worktree line in `cli._report`

Not residue: `executor/agent.py` and `executor/workspace.py` stay because the experiment runs
`claude -p` through them.

## Lessons: check here before trying something again

Each was paid for once. The number in brackets is where the evidence is.

### About measuring

1. **`calibrate --runs N` replayed one answer N times.** It read the response cache, and nothing
   varied the key. Fixed 2026-12-13; `tests/unit/test_calibrate_repeats.py` guards it. Reproduced offline on 2026-12-13: three runs, **one** provider call, against three
   calls with the cache off. So the September "three runs each" tables are single samples, and
   "always found / never found" meant nothing. The ledger agrees: one row per configuration. *Any
   repeat measurement must prove that it reached the provider N times.*
2. **"Fan-out finds more" is not established.** The claim was 3/5 for one worker against 4/5 for three
   (2026-09-12). Both are single samples of one 57-line file, and the same model had already scored
   4/5 alone, under an earlier prompt. The gain is inside the noise already observed. It also had no
   control spending the same money on one agent.
3. **A model changing underneath you looks like a prompt working.** Two rounds of enhancer tuning were
   graded while the fallback chain silently swapped the author. Record which model answered, always.
   [PMA, 2026-09-14]
4. **A tier chosen by price scored 0/5.** `mistral-nemo` could not find a bare `except: pass`.
   Capability is a gate; price breaks ties. [ADR-006 amendment]
5. **"No findings" is unfalsifiable** without a fixture whose answer is known. So is "a plausible
   answer". [ADR-022]
6. **A probe that cannot fail measures nothing.** The first permission-mode test used a command every
   mode allows. [ADR-025]
7. **At least seven numbers were structurally valid and false**: zero cost after a paid call, zero
   fallbacks after three, "spent" meaning the thread's lifetime. A unit is part of a value.

### About prompts and models

8. **The enhancer did not earn its place.** Of five live briefs in September's `change` week, three came back
   byte-identical and one deleted every constraint in the request, including "do not choose a budget
   value". Asking more firmly had already failed. [ADR-027]
9. **If you can enforce it, do not ask for it.** Code-side checks held on every weak model; prompt-only
   rules failed on most.
10. **Precision rules inside generation suppress findings.** Tightening the schema moved claims from 3
    to 2 and discarded nothing. Generate freely, check afterwards. *(Single samples; see lesson 1.)*
11. **A worker with no tools, told to run things, invents the output.** [PMA, run `q3`]
12. **A citation proves the file was read, not that anything was found.** Grounding makes a claim
    falsifiable, not true. [ADR-019]

### About running coding agents

13. **`acceptEdits` fails silently when headless**: exit 0, empty diff, refusal only in the prose.
    Judge the diff, never the exit code. [ADR-025; measured on September's CLI]
14. **A cut-off change compiles, passes the suite and looks finished.** Track "did the agent say it was
    done" separately. [PMA, 2026-09-22]
15. **Do not share a virtualenv with a worktree.** The editable install points at the original tree, so
    the suite goes green on code it never loaded. [ADR-025]
16. **Compare sets of failing tests, not counts.** [ADR-025]
17. **Splitting one change into ordered sub-tasks rebuilds a worse planner** than the one inside the
    agent being called. [OQ-02]

### About choosing what to build

18. **Free model ids rot in weeks.** All five `small`-tier models had zero endpoints by 2026-12-13,
    which breaks every command that uses the enhancer. Never put a `:free` model on a required path.
19. **Check what exists before rebuilding it.** Most of this tool's surface shipped natively elsewhere.
    The evaluation lists what, with sources and dates. Re-check them: they will age too.
20. **The central claim was left unmeasured for the whole build.** Measure the thing the design rests
    on first. That is why experiment 001 came before any new code.
21. **Three agents were worth one agent asked three times.** On 11 known bugs, at equal cost, a workflow and
    a repeated single agent found the same four, in three repeats out of three. Compare any multi-agent idea
    with the same money spent on one agent, or it wins by spending more. [Experiment 001]
22. **Repeating an agent reaches its limit fast.** Bugs were found almost every time or never. What was
    missed once was still missed after repeats, other lenses and a checker. [Experiment 001]
23. **Prove a known bug both ways**: it happens before the fix and not after. Two of eleven checks were
    wrong at first, and only that showed it. [`experiments/001/reproduce.py`]

## The evidence archive

`evidence/september-2026.tar.gz` (43 KB) exists because `.dynaflows/` and `.ai/` are gitignored and
lived on one machine.

| Path inside | What |
|---|---|
| `runs/<id>/` | Worker reports, findings and syntheses from the live runs |
| `runs/calib/` | Every calibration artifact |
| `runs/e47db208/` | The one completed write run, including `recovered.patch` |
| `briefs/` | The enhancer A/B: `p2`, `p3` and retests, with raw and enhanced results |
| `gateway_ledger.csv` | 86 cached calls: model, tokens, cost, time. $0.17 in total. Excludes the coding agent |

Left out: `.ai/p1*`, a brief about an unrelated idea; raw provider responses; the checkpoint database.
Scanned for key and email patterns before packing, with none found. It does contain local file paths.
