# dynaflows

**Is a team of AI agents worth what it costs, compared with giving the same money to one agent?**

This repository asks that question about finding bugs, and keeps everything needed to check the answer.

| Approach | Known bugs found | Cost per round |
|---|---|---|
| One agent | 37.5% | $0.51 |
| **One agent, repeated** until it cost what the workflow did | **41.7%** | **$1.36** |
| **A workflow**: three agents in parallel, then a checker | **41.7%** | **$1.38** |

The workflow and the repeated agent found the same 4 of 11 real bugs, in three rounds out of three. That is one
model, one workflow and one codebase, in December 2026. [What it does not show](experiments/001-orchestration-at-equal-cost.md#what-this-does-and-does-not-show)
matters as much as the number.

- **The story, in 800 words:** [I built an agent orchestrator. Then I measured it against asking twice.](experiments/001-article.md)
- **The full record:** [plan, rules and result](experiments/001-orchestration-at-equal-cost.md)

## What you can do with it

You need Python 3.14 and [`uv`](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/carlosost/dynaflows.git
cd dynaflows
make install
```

### Check the answer key (free, no account)

Every bug in the experiment happens in the old code and is gone in the fixed code. This proves it:

```sh
uv run --group experiments python experiments/001/reproduce.py
```

### Test whether a model can find known defects (OpenRouter key, under a cent)

`calibrate` gives a model one file with five planted defects, throws out any claim whose quote is not in the file,
and scores the rest. It is how a cheap model that found 0 of 5 was caught.

```sh
cp .env.example .env            # then add OPENROUTER_API_KEY
uv run dynaflows index          # builds the search index over docs/, once
uv run dynaflows calibrate --runs 3
uv run dynaflows calibrate --sweep openai/gpt-6-luna,meta-llama/llama-4-scout
```

One file and five defects is a floor, not a verdict on a model.

### Run the experiment again (Claude Code, about $10)

It uses whichever account Claude Code is signed in to, and starts no run that could pass the ceiling you set.

```sh
uv run python experiments/001/runs.py /tmp/my-run --ceiling 20
uv run python experiments/001/decide.py /tmp/my-run
```

To test your own idea, change the workflow in [`experiments/001/workflow.js`](experiments/001/workflow.js). Tests
pin the original prompts and answer key, so copy the directory rather than editing it in place. It audits this
repository's history only; pointing it at another one means writing a new answer key.

## Commands

| Command | What it does |
|---|---|
| `calibrate` | Scores a model on a file whose defects are known |
| `models` | Lists current models that support structured output. `--suggest` prints candidates by price |
| `probe` | Makes one raw call to a model and prints exactly what comes back |
| `doctor` | Checks keys, models and the index. Also wants a `LANGSMITH_API_KEY`, which nothing above needs |
| `index`, `context` | Build the search index over `docs/`, and show what a model would be given from it |
| `cache` | Inspects or clears saved model responses. `calibrate` never uses them |

## What this was going to be

The project started on 2026-08-31 as something else, and that plan is kept here on purpose.

**The plan.** Claude Code can split a large task across many agents. dynaflows was to be a version of that you could
inspect and control: a command-line tool on LangGraph, with a model chosen for each step, a human approving each
expensive stage, every token traced, and your own engineering notes fed to the agents. It was also a way to learn
LangGraph. In the words of its charter, "a study instrument that happens to be useful".

| Phase | Planned | What happened |
|---|---|---|
| 0 | Foundation: model gateway, environment checks | Built. **Still here** |
| 1 | Plan a task, split it across parallel workers, merge the results | Built and run. Archived after the experiment |
| 2 | Agents that try to refute each other's findings | Not built here. The experiment's workflow had a checker |
| 3 | Route each request to the right kind of worker | Not built |
| 4 | Loop until the work is done | Not built |
| 5 | Generate many answers and filter them; tournaments | Not built |
| Added later | Sharpen the user's request before planning | Built, unreliable. Archived |
| Added later | Change code in an isolated copy, with tests before and after | Finished once in six attempts. Archived |

**Why it changed.** By December the same features had shipped in other tools, and nobody had measured whether
splitting the work helped. The evidence I thought I had turned out to be one cached answer counted three times. So
I tested the idea before building more of it, with a rule for stopping agreed in advance, and the rule said stop.

**Where it went.** Nothing was thrown away:

- [Before and after](history/before-and-after.md): what was removed, what stayed, and why
- [Lessons](history/README.md#lessons-check-here-before-trying-something-again): 23 things that cost something to learn
- [The evaluation](history/2026-12-13-relevance-evaluation.md) that started the change, with sources
- [The README as it was](https://github.com/carlosost/dynaflows/blob/c8a0e77/README.md), and
  [the whole project as it last ran](https://github.com/carlosost/dynaflows/tree/c8a0e77)

## What could come next

[A proposal](experiments/002-proposal-larger-than-one-context.md) for the case this experiment could not see: work too
large for one agent to read. It is a suggestion. Nothing is planned.

## For contributors

```sh
make check    # everything CI runs: lint, types, architecture rules, tests
```

| Where | What |
|---|---|
| `experiments/` | Plans, results and the code that produced them |
| `src/dynaflows/calibration/` | Planted-defect files, scoring, citation checks |
| `src/dynaflows/gateway/` | Model calls: fallbacks, retries, cache, cost. The only place a provider SDK is imported |
| `src/dynaflows/playbook/`, `store/` | Search over `docs/`, and source files as numbered lines |
| `config/models.toml` | Which models are used, with the measurements behind the choice |
| `docs/` | [Every design decision](docs/PROJECT_MEMORY.md) (start at ADR-028), and the [engineering playbook](docs/GENERAL_ENGINEERING_PLAYBOOK.md) |
| `history/` | Archived code, lessons and evidence. Nothing in it runs |

Built with [Claude Code](https://claude.com/claude-code). MIT licensed, see [LICENSE](LICENSE).
