# Proposal 002: does orchestration pay when the work does not fit in one context?

**Status:** a suggestion, not a plan. Nothing here is approved, built or budgeted. Costs are estimates
extrapolated from experiment 001.

## Why this one

Experiment 001 could not see the case where orchestration is most likely to win. Its largest package was about
2,500 lines, so one agent could read everything. [arXiv 2611.33893](https://arxiv.org/abs/2611.33893) found
gains from parallel subagents mainly on hard tasks, and from fresh context in very long sessions. ADR-029 names
this as the result that would reopen the decision.

## The question

On a codebase too large for one agent to read well, does a workflow find more known bugs than **a plain loop**
that sends a fresh agent to each part, at the same cost?

The loop is the important arm. If the gain comes only from fresh context, ten lines of shell script give you
that, and there is still no reason to build an orchestrator.

## Design

| Arm | What runs | What it isolates |
|---|---|---|
| **S** | One agent, whole repository, one long session | The baseline that should struggle |
| **L** | A loop: one fresh agent per package, no coordination | Fresh context alone |
| **L×k** | L repeated until it costs what W does | **The control that matters** |
| **W** | A workflow that plans where to look, searches, shares findings between parts, and checks them | Coordination |

**Keep from 001:** bugs proven before and after their fix, scoring without a judge, isolation, a cost-matched
control, the answer key and rule committed first, and a pilot that can end it.

**Change from 001:**

1. **Size.** At least 50,000 lines. First show that one agent cannot cover it: log which files S opens, and
   require that it misses a good part of them.
2. **More bugs, from other people.** At least 40, from 2 or 3 open-source repositories. In 001 one bug was
   worth about 9 points, so only a large effect could show.
3. **Bugs fixed after the model was trained.** Popular repositories are in the training data. Use fixes dated
   after the model's published cutoff, or the test measures memory.
4. **Bugs that cross packages, counted separately.** That is where coordination should help, if anywhere.
5. **Let agents run code**, in a container with no network. It is how people use them, and it may matter more
   than the number of agents. It needs real isolation: in 001 the answers were on the same disk.
6. **Measure precision.** A person, not told which arm produced what, judges a random sample of findings.

## Rule to agree before starting (proposed)

- **Continue** only if W beats L×k by at least 10 points, with a 95% interval, resampled over bugs, that stays
  above zero.
- **If L×k matches W**, publish "use a loop" and stop.
- **If S matches L**, the repository was not large enough. Stop and say so.

## Cost

In 001 one agent cost about $0.10 for each 1,000 lines of the largest package, and the workflow about 2.7 times
one agent. For 50,000 lines:

| Item | Estimate |
|---|---|
| One pass of S or L | about $5 each |
| One pass of W, and of L×k to match it | about $14 each |
| Three repeats of all four arms | about **$115** |
| Pilot, which can end it | about **$20** |

Letting agents run code would raise this, perhaps several times over. The larger cost is **time**: finding and
reproducing 40 bugs took most of the effort at 11. I would expect one to two weeks, and that is a guess.

## Cheapest first step

Do not build W. Take one repository and ten bugs, and run **S against L** only, for about $30. If a loop of fresh
agents does not beat one long session, context size is not the bottleneck and the rest is not worth doing.

## When not to do this

If you only want better results from agents today, skip it. The evidence so far favours one agent, a clear task,
and asking again. This experiment is worth running only if its answer, either way, is something you want to
publish.
