# Before and after, 2026-12-13

"Before" is commit `c8a0e77`, the last of September. "Now" is the state after ADR-030.

| | Before | Now |
|---|---|---|
| Purpose | Run and manage multi-agent workflows | Measure whether orchestration is worth its cost |
| Commands | 14 | 8 |
| Package code | 11,542 lines in 54 files | 5,021 lines in 32 files |
| Experiment code | none | about 830 lines |
| Runtime dependencies | 11 | 7, with no LangGraph or LangSmith |
| Tests | 727, of which CI ran 687 | 367, all run by CI |
| `make check` | Failing (lint, format, types) | Passing |
| Evidence that fan-out helps | Claimed from cached, single samples | Tested: no gain at equal cost |

Line counts include comments and blank lines.

## What was removed, and why

| Removed | Why | Where it is |
|---|---|---|
| Planner, parallel workers, evaluator, synthesizer (`run`, `resume`) | Experiment 001: no gain over one agent at equal cost | `read_pipeline/` |
| Prompt enhancer, `brief` | Three of five live briefs came back unchanged, one lost every constraint | `read_pipeline/` |
| Write pipeline (`change`) | Completed once in six attempts; Claude Code does this natively | `write_pipeline/` |
| Coding-agent runner and worktrees | Served only the write pipeline. An earlier note said the experiment used them. It did not | `write_pipeline/` |
| `sources`, `diagnose` | Existed to inspect the planner | `read_pipeline/` |
| Human gates, checkpoints, graph state, LangGraph | Nothing left to coordinate | `read_pipeline/` |
| LangSmith tracing | Traced runs that no longer exist. Its check passed while every trace was refused | `read_pipeline/` |
| Routing, adversarial checks, loops, tournament | Never built, and available elsewhere | Dropped |

## What stayed

| Kept | Why |
|---|---|
| Known-answer tests and `calibrate` | Distinctive. Repeated runs now make real calls |
| Citation checking | Distinctive: a claim must quote a line that exists |
| Model gateway: fallbacks, retries, cache, cost ledger | `calibrate`, `probe` and `models` use it |
| Document search (`index`, `context`) | Works, and `calibrate` uses it. The weakest case for keeping |

## What is new

- `experiments/001/`: 11 bugs proven both ways, an isolated runner, a cost-matched control, a scorer without a
  judge, and a decision rule in code.
- Four fixed defects: repeated calibration runs, the model cooldown, JSON repair, and underlined headings.
- This directory: the code, the lessons and September's evidence.

## Known leftovers

- `section_map` in `playbook/repository.py` served the planner and now has no caller outside its tests.
- The `mid_high` and `frontier` tiers in `config/models.toml` are used by nothing. The registry expects four.

The `small` tier was refilled on 2026-12-13, with paid models measured on the job it does.
