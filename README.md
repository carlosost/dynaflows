# dynaflows

An experiment in one question: **when is orchestrating several AI agents worth what it costs, compared
with giving the same budget to one agent?**

**Answer so far, 2026-12-13: not for finding bugs in this repository.** A three-agent workflow with a checker
found the same 4 of 11 known bugs as one agent repeated for the same money, in three repeats out of three. That is one model, one workflow and one codebase.
[The result, with its limits](experiments/001-orchestration-at-equal-cost.md#result-stop-2026-12-13).

This began as a LangGraph reconstruction of Claude Code's dynamic workflows. That code is archived
([before and after](history/before-and-after.md)).

---

## Read this first

| Document | What it is |
|---|---|
| [`experiments/001-article.md`](experiments/001-article.md) | The short version of the story |
| [`experiments/001-orchestration-at-equal-cost.md`](experiments/001-orchestration-at-equal-cost.md) | The experiment: plan, rules and result |
| [`experiments/002-proposal-larger-than-one-context.md`](experiments/002-proposal-larger-than-one-context.md) | What could be tested next |
| [`history/README.md`](history/README.md) | What was built, what was learned, what not to repeat |
| [`docs/PROJECT_MEMORY.md`](docs/PROJECT_MEMORY.md) | Every architecture decision. Start at ADR-028 |
| [`docs/GENERAL_ENGINEERING_PLAYBOOK.md`](docs/GENERAL_ENGINEERING_PLAYBOOK.md) | The engineering standard, and the tool's retrieval corpus |

**Known broken:** every model in the `small` tier of `config/models.toml` has been retired by its provider.
So `doctor` fails its capability and handshake checks, and a JSON repair call has no model to go to.

**To check the experiment's answer key yourself** (no model is called):

```sh
uv run --group experiments python experiments/001/reproduce.py
```

## Requirements

- Python **3.14** (`.python-version`) — pinned and verified, see ADR-012
- [`uv`](https://docs.astral.sh/uv/)
- An OpenRouter API key and a LangSmith API key

## Setup

```sh
git clone https://github.com/carlosost/dynaflows.git
cd dynaflows
make install
cp .env.example .env      # then fill in your keys
make doctor
```

`make doctor` checks, cheapest first:

| Check | What it proves |
|---|---|
| `environment` | Required variables are set (playbook AP-05) |
| `sqlite` | SQLite is writable **and ships FTS5 with `bm25()`** — the premise of ADR-009 |
| `models.toml` | The tier registry parses, and the ADR-006 family-diversity rule holds |
| `langsmith` | Tracing is configured and the API answers |
| `openrouter` | The key authenticates, and how many endpoints support structured outputs |
| `tier capability` | Every configured model still exists and still honours `json_schema` |
| `handshake` | One real, traced, schema-enforced call — the whole path, end to end |

On a fresh clone `make doctor` reports the playbook index as **empty**, and fails the
tier capability check because of the retired models above. To build the index:

```sh
uv run dynaflows index          # build the retrieval index over docs/
uv run dynaflows index --check  # verify it still matches its sources
```

## Runtime context

The tool reads `docs/` as a retrieval corpus at run time, so the standards it is
held to are also the standards it applies. Retrieval is **lookup first**:

| Layer | Call | Why |
|---|---|---|
| 1 | `by_anchor(["AP-11", "§4.5"])` | Exact, deterministic, no LLM. `calibrate` names the rules it wants shown. |
| 2 | `search("idempotency retry")` | BM25 over SQLite FTS5 — no new dependency. The fallback, and how you find *mentions*. |
| 3 | `pack(chunks, budget)` | Deterministic assembly. Records what was included, dropped and truncated, all of which reach the trace. |

Anchors come from **headings only**: `by_anchor("AP-11")` returns the section
that *defines* AP-11, not the dozen that mention it. There are no embeddings and
no vector store — the corpus is ~84 sections with human-authored stable ids, and
an index would add staleness and nondeterminism to a system whose whole value is
traceability. ADR-009 records the reversal condition.

To see exactly what a model would be shown:

```sh
uv run dynaflows context AP-11 §4.5 --budget 2000
```

## Choosing models

No model ids are written to `config/models.toml` by guesswork: a renamed or retired provider id fails the way AP-05
describes — silently, with no error and no log line — and it invalidates every
LangSmith baseline recorded against it.

```sh
uv run dynaflows models              # the live structured-output catalogue
uv run dynaflows models --suggest    # a TOML block to paste, with prices
```

Cost order is a starting point, not a recommendation: the cheapest model that fitted
once scored 0 of 5 on a file with planted defects (ADR-006). Measure before choosing,
with `uv run dynaflows calibrate --sweep <model>,<model>`.

## Development

```sh
make check              # everything CI runs, in CI's order
make test               # deterministic tier only — must be 100%
make lint-architecture  # ADR-010: no provider SDK outside the gateway
```

Tests are split into two tiers (playbook §2.2). The **deterministic** tier
touches no network, no provider and no filesystem outside `tmp`; it is a hard
gate. The **system** tier uses real credentials and is never a pre-merge gate.

Mock at the factory boundary — `get_settings`, `get_model_registry` — never at
the library (`@patch("sqlite3.connect")` is the AP-02 mistake).

## Layout

```
experiments/                  plans and results, one file each
history/                      archived code, lessons, evidence. Nothing here is live
config/models.toml            tier → model chains (ADR-006)
docs/                         decisions and playbook; also the runtime retrieval corpus
scripts/lint_architecture.py  boundary enforcement
src/dynaflows/
  cli.py                      doctor, index, context, models, probe, calibrate, cache, version
  calibration/                known-answer fixtures, scoring, citation checks
  gateway/                    the ONLY place a provider SDK is imported
  playbook/                   chunker, FTS5 store, repository, packer
  store/                      source files as numbered, citable chunks
tests/                        unit (deterministic) and architecture
```

## License

MIT. See [LICENSE](LICENSE).
