"""Terminal entry point: the environment, the models, the corpus, and `calibrate`.

`run`, `resume`, `brief`, `change`, `sources` and `diagnose` are archived with the
pipelines they drove (ADR-028, ADR-029; `history/README.md`).
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.table import Table
from rich.text import Text

from dynaflows import __version__
from dynaflows.contracts.errors import DynaflowsError, ErrorCode
from dynaflows.contracts.tiers import Tier
from dynaflows.doctor import Status, run_checks
from dynaflows.settings import get_settings

app = typer.Typer(
    name="dynaflows",
    help="Measure whether a model, or an orchestration of them, finds what is there.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()

_GLYPH = {Status.OK: "[green]OK  [/]", Status.WARN: "[yellow]WARN[/]", Status.FAIL: "[red]FAIL[/]"}


@app.command()
def version() -> None:
    """Print the version."""
    console.print(f"dynaflows {__version__}")


@app.command()
def doctor(
    offline: Annotated[
        bool, typer.Option("--offline", help="Skip every check that needs the network.")
    ] = False,
) -> None:
    """Verify the environment. Exits non-zero if anything blocking failed."""
    settings = get_settings()
    console.print(f"[dim]project root:[/] {settings.project_root}")

    table = Table(show_header=True, header_style="dim", box=None, pad_edge=False)
    table.add_column("", width=4)
    table.add_column("check", style="bold", no_wrap=True)
    table.add_column("detail", overflow="fold")

    blocking = 0
    warnings = 0
    for check in run_checks(settings, offline=offline):
        # Text() not str: a model id ending ':free' is Rich emoji shorthand,
        # and a detail containing '[' would be read as a style tag.
        table.add_row(_GLYPH[check.status], Text(check.name), Text(check.detail))
        blocking += check.blocking
        warnings += check.status is Status.WARN

    console.print(table)
    if blocking:
        console.print(f"\n[red]{blocking} blocking failure(s).[/] Phase 0 gate is not met.")
        raise typer.Exit(code=1)
    if warnings:
        console.print(f"\n[yellow]{warnings} warning(s).[/] Nothing blocking.")
        return
    console.print("\n[green]All checks passed.[/]")


@app.command()
def index(
    check: Annotated[
        bool,
        typer.Option("--check", help="Report drift and exit non-zero. Builds nothing."),
    ] = False,
    rebuild: Annotated[
        bool,
        typer.Option("--rebuild", help="Reconstruct the FTS index. Repairs orphan postings."),
    ] = False,
) -> None:
    """Build the retrieval index over docs/, or verify it still matches.

    `--check` is the drift guard AP-19 asks for: a generated artifact plus a
    check that it still matches its source makes staleness impossible rather
    than unlikely. Wire it into CI and a save hook.
    """
    from dynaflows.playbook import store
    from dynaflows.playbook.repository import SqlitePlaybookRepository, index_corpus

    settings = get_settings()
    connection = store.connect(settings.playbook_db)
    try:
        repository = SqlitePlaybookRepository(connection, settings.playbook_root)
        if check:
            report = repository.drift()
            consistent = store.fts_is_consistent(connection)
            if report.clean and consistent:
                console.print(f"[green]OK[/] {repository.count()} chunks, {report.summary()}")
                return
            if not consistent:
                # A separate failure from drift, with a separate remedy: these
                # postings have no chunk row left to subtract them, so
                # reindexing does not heal them (AP-20 -- two faults, two
                # messages, never one summary line).
                console.print(
                    "[red]CORRUPT[/] the search index disagrees with the chunk table"
                    " — run `dynaflows index --rebuild`"
                )
            if not report.clean:
                console.print(f"[red]DRIFT[/] {report.summary()}")
            raise typer.Exit(code=1)

        total = index_corpus(connection, settings.playbook_root)
        if rebuild:
            store.rebuild_fts(connection)
            console.print("[dim]search index reconstructed from the chunk table[/]")
    except DynaflowsError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    finally:
        connection.close()

    console.print(
        f"[green]Indexed[/] {total} chunks from {settings.playbook_root.name}/ "
        f"→ {settings.playbook_db}"
    )


@app.command()
def context(
    anchors: Annotated[list[str], typer.Argument(help="Anchors, e.g. AP-11 ADR-006 §4.5")],
    budget: Annotated[int, typer.Option(help="Token budget for the pack.")] = 2000,
    search: Annotated[str, typer.Option(help="Also BM25-search this text.")] = "",
) -> None:
    """Print exactly what a worker would receive for these anchors.

    This is the production caller for `pack()`. It exists now, in the same step
    as the packer, so there is never a window where the assembly code is
    exercised only by its own tests (AP-11) -- and step 1.6's worker will call
    the same function rather than growing a second one.
    """
    from dynaflows.playbook import store
    from dynaflows.playbook.pack import pack
    from dynaflows.playbook.repository import SqlitePlaybookRepository

    settings = get_settings()
    connection = store.connect(settings.playbook_db)
    try:
        repository = SqlitePlaybookRepository(connection, settings.playbook_root)
        chunks = repository.by_anchor(anchors)
        hits = len(chunks)
        if search:
            chunks += repository.search(search, k=5)
        packed = pack(chunks, budget)
    finally:
        connection.close()

    if not packed.included_ids and not packed.dropped_ids:
        console.print(f"[yellow]No chunk matches {anchors}.[/] Try `dynaflows index` first.")
        raise typer.Exit(code=1)

    console.print(packed.text, markup=False, highlight=False, soft_wrap=True)
    console.print(
        f"\n[dim]{packed.tokens}/{budget} tokens · {hits} anchor hit(s) · "
        f"{len(packed.included_ids)} included · {len(packed.dropped_ids)} dropped"
        + (f" · truncated {packed.truncated_id}" if packed.truncated_id else "")
        + "[/]"
    )


@app.command()
def probe(
    model: Annotated[str, typer.Argument(help="Model id to probe, e.g. openai/gpt-5.6-luna-pro")],
    max_tokens: Annotated[int, typer.Option(help="Output allowance to request.")] = 4096,
    structured: Annotated[
        bool, typer.Option("--structured/--plain", help="Ask for json_schema output.")
    ] = True,
) -> None:
    """Make ONE raw call to a model and print exactly what comes back.

    No LangChain, no ladder, no cache -- a bare chat/completions POST. When the
    stack cannot explain a response, the only honest next step is to look at
    the response rather than reason about it (AP-19 habit 3).

    Diagnostics it answers directly: does this model work at all on this key,
    does it honour json_schema, what `finish_reason` does it return, and how
    many of your max_tokens went to reasoning rather than to the answer.
    """
    import json as json_module

    from dynaflows.gateway.invoker import raw_completion

    settings = get_settings()
    schema = {
        "type": "object",
        "properties": {"ok": {"type": "boolean"}, "model_said": {"type": "string"}},
        "required": ["ok", "model_said"],
        "additionalProperties": False,
    }
    status, body = raw_completion(
        settings, model, max_tokens=max_tokens, schema=schema if structured else None
    )
    console.print(f"[dim]HTTP[/] {status}")
    if isinstance(body, str):
        console.print(Text(body[:2000]), markup=False)
        raise typer.Exit(code=0 if status == 200 else 1)

    choices = body.get("choices")
    if choices:
        first = choices[0]
        message = first.get("message") or {}
        console.print(f"[dim]finish_reason[/] {first.get('finish_reason')}")
        content = message.get("content")
        console.print(f"[dim]content[/] {'<empty>' if not content else ''}")
        if content:
            console.print(Text(str(content)[:1200]), markup=False)
        if message.get("reasoning"):
            console.print("[yellow]this model returned reasoning content[/]")
    else:
        console.print("[red]no choices in the response[/]")
    if usage := body.get("usage"):
        console.print(f"[dim]usage[/] {usage}")
    if error := body.get("error"):
        console.print(f"[red]error[/] {error}")
    console.print("\n[dim]full body:[/]")
    console.print(Text(json_module.dumps(body, indent=2)[:3000]), markup=False)


@app.command()
def calibrate(
    model: Annotated[
        str | None, typer.Option(help="Score one model instead of the tier's.")
    ] = None,
    sweep: Annotated[
        str | None,
        typer.Option(
            help="Comma-separated models to score side by side. 'tiers' uses each chain's head."
        ),
    ] = None,
    runs: Annotated[
        int, typer.Option(help="Repeat and report the spread. One run is a sample.")
    ] = 1,
    lenses: Annotated[
        bool,
        typer.Option("--lenses", help="Fan out over the same file with three lenses, and union."),
    ] = False,
    show: Annotated[bool, typer.Option("--show/--quiet", help="Print every finding.")] = False,
) -> None:
    """Run a worker against a fixture whose defects are known. ADR-022.

    "No findings" is unfalsifiable on its own: a clean codebase and a worker
    that cannot find anything produce identical output, and run `s2` produced
    exactly that against the gateway package.

    `--sweep` scores several models on the same fixture, which is how OQ-01
    stops being an opinion. ADR-006 assigned the cheapest paid model to the
    workers on a cost-asymmetry argument that never checked whether that model
    could do the work.

    It measures the worker, not the truth. Five planted defects say nothing
    about the defects nobody planted, and full recall here is a floor rather
    than a ceiling.
    """
    from dynaflows.calibration import fixture_paths, load_manifest

    settings = get_settings()
    source, manifest_path = fixture_paths()
    defects = load_manifest(manifest_path)

    if sweep:
        models = _sweep_models(settings, sweep)
        table = Table(show_header=True, header_style="dim", box=None, pad_edge=False)
        table.add_column("model", no_wrap=True)
        table.add_column("recall", justify="right")
        table.add_column("claimed", justify="right")
        table.add_column("discarded", justify="right")
        table.add_column("$", justify="right")
        table.add_column("missed", overflow="fold")
        for candidate in models:
            card, result, _ = _calibrate_once(settings, source, defects, candidate)
            if card is None:
                table.add_row(Text(candidate), Text("error"), "", "", "", Text(str(result)))
                continue
            table.add_row(
                Text(candidate),
                Text(f"{len(card.found)}/{card.planted}"),
                Text(str(card.reported)),
                Text(f"{card.discarded} ({card.discard_rate:.0%})"),
                Text(f"{result.call.cost_usd or 0:.4f}"),
                Text(", ".join(d.id for d in card.missed) or "—"),
            )
        console.print(table)
        console.print(
            "[dim]Five planted defects in one file. A floor, not a ceiling, and a score that "
            "rises after a prompt change may be overfitting to it (ADR-022).[/]"
        )
        return

    from dynaflows.calibration import aggregate, score

    if lenses:
        # The measurement the fan-out pattern has never had: does splitting one
        # file across three workers find more than one worker does? Every
        # configuration so far produced exactly three findings regardless of
        # schema, so if the cap is per-worker rather than per-file, three
        # workers should clear it.
        found: list[Any] = []
        claimed = discarded = provider_calls = 0
        for name, objective in _LENSES:
            card, result, calls = _calibrate_once(settings, source, defects, model, objective)
            provider_calls += calls
            if card is None:
                console.print(f"[yellow]{name}[/] failed: ", end="")
                console.print(Text(str(result)[:200]), markup=False)
                continue
            claimed += card.reported
            discarded += card.discarded
            found.extend(card.findings)
            console.print(
                f"[dim]{name:<16}[/] {len(card.found)}/{card.planted}  ({card.reported} claimed)"
            )
        union = score(found, defects, reported=claimed, discarded=discarded)
        console.print(
            f"[bold]union[/] {len(union.found)}/{union.planted} "
            f"({union.recall:.0%}) from {claimed} claim(s) across {len(_LENSES)} workers, "
            f"{provider_calls} provider call(s)"
        )
        console.print(f"[red]  still missed[/] {', '.join(d.id for d in union.missed) or '—'}")
        return

    cards = []
    provider_calls = 0
    for _ in range(max(runs, 1)):
        card, result, calls = _calibrate_once(settings, source, defects, model)
        provider_calls += calls
        if card is None:
            console.print(f"[red]calibration failed[/] {result}")
            raise typer.Exit(code=2)
        cards.append(card)
    card = cards[-1]
    rollup = aggregate(cards, defects)

    console.print(f"[dim]model[/] {result.call.model_id}")
    # Counted from the ledger, not from `runs`: a repeat that never left the
    # machine is the one thing this line has to be able to expose.
    console.print(f"[bold]recall[/] {rollup.summary()}, {provider_calls} provider call(s)")
    if rollup.runs > 1:
        # The spread IS the finding. A defect caught every time and one caught
        # a third of the time say different things about a model, and a mean
        # alone hides which is which. A tier decision was already made on one
        # sample before this existed.
        console.print(f"[green]  always found[/] {', '.join(rollup.always) or '—'}")
        console.print(f"[yellow]  sometimes[/]    {', '.join(rollup.sometimes) or '—'}")
        console.print(f"[red]  never[/]        {', '.join(rollup.never) or '—'}")
    console.print(
        f"[bold]citations[/] {card.reported} claimed, {card.discarded} discarded as "
        f"ungrounded ({card.discard_rate:.0%})"
    )
    if rollup.runs == 1:
        for defect in card.missed:
            console.print(
                f"[yellow]  missed[/] {defect.id} (lines {defect.start}-{defect.end}): ", end=""
            )
            console.print(Text(defect.kind), markup=False)
    if card.unplanted:
        console.print(
            f"[dim]  {len(card.unplanted)} finding(s) outside any planted range -- "
            "possibly real, possibly noise[/]"
        )
    if show:
        for finding in card.findings:
            console.print(
                Text(f"  [{finding.severity}] {finding.file}:{finding.lines} {finding.claim}"),
                markup=False,
            )
            console.print(Text(f"      evidence: {finding.quoted_lines[:160]!r}"), markup=False)
        for dropped in result.grounding.dropped:
            console.print(Text(f"  discarded {dropped.render()}"), markup=False)
            console.print(Text(f"      evidence: {dropped.finding.quoted_lines[:160]!r}"))
    if not any(c.found for c in cards):
        console.print(
            "\n[red]Zero recall.[/] This worker cannot find a bare `except: pass`, so "
            "'no findings' from a real run means nothing. The prompt or the tier is the "
            "subject, not the codebase."
        )
        raise typer.Exit(code=1)


# PLACEHOLDER (playbook 4.5): enough to ride out a shared-pool overload, not
# enough to turn a measurement into a long wait.
_CALIBRATION_ATTEMPTS = 3
_CALIBRATION_BACKOFF = 8


def _pin_worker(registry: Any, model_id: str) -> Any:
    """Score THIS model, whatever the MID chain says."""
    from dataclasses import replace

    from dynaflows.contracts.tiers import Tier
    from dynaflows.gateway.registry import TierChain

    return replace(
        registry,
        tiers={**registry.tiers, Tier.MID: TierChain(Tier.MID, "calibration", (model_id,))},
    )


def _sweep_models(settings: Any, sweep: str) -> list[str]:
    """Which models to score. 'tiers' takes the head of each configured chain."""
    if sweep != "tiers":
        return [m.strip() for m in sweep.split(",") if m.strip()]
    from dynaflows.gateway.registry import load_registry

    registry = load_registry(settings.models_config)
    heads = [chain.chain[0] for chain in registry.tiers.values() if chain.chain]
    return list(dict.fromkeys(heads))


# Three lenses over the same file, none of which names a planted defect. They
# are the split a planner would plausibly produce for "audit error handling",
# and they exist to test whether findings scale with WORKER COUNT rather than
# with worker quality -- which is the premise of the whole fan-out pattern and
# has never been measured.
_LENSES = (
    (
        "exception-flow",
        "Audit exception handling and control flow. Report every place an error is caught "
        "and not re-raised, retried when retrying cannot succeed, or allowed to change the "
        "meaning of a return value.",
    ),
    (
        "caller-contract",
        "Audit what a caller can learn when something goes wrong. Report every place the "
        "cause of a failure is discarded, replaced, or flattened into a value the caller "
        "cannot distinguish from success.",
    ),
    (
        "disclosure",
        "Audit logging, diagnostics and anything written out on a failure path. Report "
        "every place a secret, credential or sensitive value can reach a log, and every "
        "place a failure leaves no trace at all.",
    ),
)


def _calibrate_once(
    settings: Any, source: Path, defects: list[Any], model: str | None, objective: str | None = None
) -> tuple[Any, Any, int]:
    """One audit of the fixture.

    Returns (scorecard, audit, provider calls), with (None, error, calls) on
    failure. A model that cannot be reached is a row in the table, not the end
    of the sweep: the comparison is the point and one unavailable endpoint
    should not cost the other four.
    """
    import asyncio

    from dynaflows.calibration import score
    from dynaflows.calibration.worker import audit
    from dynaflows.gateway.client import get_gateway
    from dynaflows.playbook import get_playbook_repository

    # No response cache. A measurement that can be answered from the last one
    # is not a measurement: with the cache on, `--runs 3` made one provider
    # call and scored it three times, and re-running the command later to see
    # whether a model had drifted returned the old answer (ADR-028).
    gateway = get_gateway(settings=settings, cache_enabled=False)
    if model:
        gateway.registry = _pin_worker(gateway.registry, model)
    asked = objective or (
        "Audit error handling in this file. Report every place an error is swallowed, "
        "retried when it cannot succeed, stripped of its cause, or exposed in a log."
    )

    # Pinning a model for measurement removes the fallback chain, so a
    # transient upstream 429 ends the whole run -- which is what happened the
    # first time a provider was overloaded mid-calibration. Falling back to
    # another model would be worse than failing: it would silently measure a
    # different model and label the number with this one. So the same model is
    # retried, with a backoff, and only a persistent failure is reported.
    transient = {ErrorCode.RATE_LIMIT, ErrorCode.TIMEOUT, ErrorCode.MODEL_UNAVAILABLE}
    for attempt in range(1, _CALIBRATION_ATTEMPTS + 1):
        try:
            result = asyncio.run(
                audit(gateway, get_playbook_repository(), source, asked, ["AP-09", "§4.1"])
            )
            break
        except DynaflowsError as exc:
            code = exc.envelope.code
            if code not in transient or attempt == _CALIBRATION_ATTEMPTS:
                calls = gateway.ledger.calls_made + gateway.ledger.calls_attempted
                return None, exc.envelope.message, calls
            wait = _CALIBRATION_BACKOFF * 2 ** (attempt - 1)
            console.print(f"[dim]  {code} from the provider; retrying in {wait}s[/]")
            time.sleep(wait)

    card = score(
        list(result.grounding.kept),
        defects,
        reported=result.grounding.reported,
        discarded=len(result.grounding.dropped),
    )
    return card, result, gateway.ledger.calls_made + gateway.ledger.calls_attempted


@app.command()
def cache(
    clear: Annotated[bool, typer.Option("--clear", help="Delete every cached response.")] = False,
) -> None:
    """Inspect or clear the response cache (ADR-013).

    Clearing is the manual remedy for the limitation the ADR records: a
    provider can change the model behind a pinned id without changing the id
    -- AP-05's exact shape -- and nothing detects a silent behavioural change.
    """
    from dynaflows.gateway.cache import ResponseCache, connect_cache

    settings = get_settings()
    connection = connect_cache(settings.calls_db)
    try:
        store_ = ResponseCache(connection)
        if clear:
            removed = store_.clear()
            console.print(f"[green]Cleared[/] {removed} cached response(s).")
            return
        console.print(f"{store_.count()} cached response(s) in {settings.calls_db}")
    finally:
        connection.close()


@app.command()
def models(
    suggest: Annotated[
        bool, typer.Option("--suggest", help="Print a models.toml block from the live catalogue.")
    ] = False,
    limit: Annotated[int, typer.Option(help="Candidates to show per tier.")] = 5,
) -> None:
    """Inspect the live structured-output catalogue. Answers OQ-01 with data.

    Model ids are never hardcoded from memory: a renamed id fails silently
    (AP-05), so the only trustworthy source is the provider's live list.
    """
    from dynaflows.gateway.probe import ModelInfo, catalogue

    settings = get_settings()
    try:
        available = catalogue(settings)
    except DynaflowsError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc

    by_cost = sorted(available, key=lambda m: (m.prompt_usd_per_mtok, m.completion_usd_per_mtok))
    if not suggest:
        table = Table(title=f"{len(available)} endpoints supporting structured outputs")
        table.add_column("model id")
        table.add_column("in $/Mtok", justify="right")
        table.add_column("out $/Mtok", justify="right")
        table.add_column("context", justify="right")
        for model in by_cost:
            table.add_row(
                Text(model.id),
                f"{model.prompt_usd_per_mtok:.2f}",
                f"{model.completion_usd_per_mtok:.2f}",
                f"{model.context_length // 1000}k",
            )
        console.print(table)
        return

    # --suggest must not make a decision it cannot justify from this data.
    # Price tells you cost. It does not tell you reasoning quality, and it does
    # not tell you rate limits -- both of which decide two of the four tiers.
    #
    # Everything below is emitted with markup disabled. A TOML header like
    # [tiers.small] is valid Rich markup and gets swallowed as a style tag, and
    # a model id ending ":free" contains Rich's :emoji: shorthand. Output that
    # is meant to be pasted must be printed literally.
    # A :batch endpoint routes to a provider's asynchronous batch API. Its
    # latency class is different by design, and the gateway calls behind a 60s
    # timeout with a human waiting at gate G2. Whether such an endpoint blocks
    # for hours or times out immediately is UNVERIFIED -- both are useless
    # here, so it never appears as a candidate. This is ADR-006's homogeneity
    # rule in a third dimension the registry does not check.
    batch = [m for m in by_cost if m.id.endswith(":batch")]
    usable = [m for m in by_cost if not m.id.endswith(":batch")]
    # No :free endpoint in any tier. This used to put them first in `small`, and
    # all five it chose were retired within three months. They are also rate-
    # limited hard, so anything that repeats a call gets 429s, not savings.
    free = [m for m in usable if m.id.endswith(":free")]
    paid = [m for m in usable if not m.id.endswith(":free")]

    small = paid[:limit]
    mid = paid[:limit]
    mid_families = {m.family for m in mid}
    # ADR-006: diversity by construction, not by hoping the user notices.
    mid_high = [
        m for m in sorted(paid, key=lambda m: -m.context_length) if m.family not in mid_families
    ][:limit]

    lines: list[str] = [
        "# Paste into config/models.toml and bump `version`.",
        "# Order within a chain is preference, then fallback.",
        "# If you set min_context_tokens in [constraints], every model listed here",
        "# must hold at least that many tokens or `dynaflows doctor` fails.",
    ]
    # State the filter. A silent exclusion is indistinguishable from absence,
    # and the reader cannot tell what they were not shown (AP-20).
    if batch:
        lines += [
            f"# {len(batch)} :batch endpoint(s) excluded from every tier below.",
            "# They route to an asynchronous batch API; this CLI calls synchronously",
            "# and waits for the answer. `dynaflows models` still lists them.",
        ]
    if free:
        lines += [
            f"# {len(free)} :free endpoint(s) excluded from every tier below.",
            "# They are rate-limited and get retired without notice.",
        ]
    lines += [
        "# Ordered by PRICE, which says nothing about whether a model can do the work.",
        "# Check with `dynaflows calibrate --sweep <model>,<model>` before choosing.",
    ]

    def entry(model: ModelInfo, *, commented: bool = False) -> str:
        prefix = '    # "' if commented else '    "'
        return (
            f'{prefix}{model.id}",'
            f"  # in ${model.prompt_usd_per_mtok:.2f}"
            f" out ${model.completion_usd_per_mtok:.2f}"
            f" ctx {model.context_length // 1000}k"
        )

    for tier, candidates, note in (
        (Tier.SMALL, small, "cheapest PAID; repairs malformed JSON"),
        (
            Tier.MID,
            mid,
            "cheapest PAID; what `calibrate` measures",
        ),
        (Tier.MID_HIGH, mid_high, "longest context, family-disjoint from mid per ADR-006"),
    ):
        lines += ["", f"[tiers.{tier.value}]  # {note}", "chain = ["]
        lines += [entry(m) for m in candidates]
        lines.append("]")

    # The planner is the one tier this command refuses to choose for you.
    lines += [
        "",
        f"[tiers.{Tier.FRONTIER.value}]",
        "# NOT SUGGESTED. The planner needs reasoning quality, and nothing in the",
        "# catalogue measures that. Sorting by price would name the most expensive",
        "# model, which is a legacy-premium heuristic, not a good one.",
        "# Uncomment one or two deliberately. ADR-006: this tier runs ONCE per plan",
        "# but decides the cost and correctness of N worker calls.",
        "chain = [",
    ]
    lines += [
        entry(m, commented=True) for m in sorted(paid, key=lambda m: -m.context_length)[:limit]
    ]
    lines.append("]")

    for line in lines:
        # soft_wrap: Rich hard-wraps at the terminal width by default, which
        # would split a model id across two lines and break the paste on any
        # narrow terminal.
        console.print(line, markup=False, highlight=False, soft_wrap=True)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
