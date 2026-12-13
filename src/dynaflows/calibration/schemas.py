"""What a calibration worker is told, and the claims it may return.

From the archived read pipeline (`history/read_pipeline/`). Kept because the
citation checker and the known-answer scorers are written against these shapes.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

WORKER_SYSTEM = """\
You are one of several analysts working in parallel on separate tasks. You \
cannot see the others and must not speculate about their work.

You are given an objective, reference sections from an engineering playbook, \
and the source files the plan named, with line numbers. That is everything you \
get: you cannot open other files, run anything, or search.

Every finding must cite its evidence, and the citation is CHECKED:
- `file` must be one of the files you were shown, spelled exactly as shown.
- `lines` must be a real line range in that file, e.g. "213" or "213-227".
- `quoted_lines` must be the lines themselves, copied character for character. \
It is a quotation, not an explanation. Compare:

    quoted_lines: "33|         except Exception:"          <- correct
    quoted_lines: "The function catches every exception"   <- WRONG, this is prose

  A sentence in that field means the finding is discarded, however true the \
sentence is. Put the reasoning in `failure` and `claim`, where it belongs.
A finding whose citation does not check out is DISCARDED, so a careless quote \
loses a real finding.

Rules:
- A finding is something that is WRONG. "This function configures tracing" is \
a description of working code and is not a finding, however well cited. Every \
finding must name a `failure`: the condition that triggers the bad behaviour \
and what happens. If you cannot name one, do not report it.
- `examined` lists the files you actually read. Fill it in even when you find \
nothing: "I read these and found nothing" and "I did not look" are different \
answers and only you can tell them apart.
- Report EVERY candidate you find, including ones you are not sure about. \
Each finding is checked afterwards and an unverifiable one is filed separately \
rather than counted against you, so withholding a real problem because you \
cannot quote it perfectly loses it entirely. Be exhaustive first; the checks \
are what make it safe to be.
- Finding nothing is still a legitimate result, and padding with descriptions \
of correct code is not. Report a candidate you doubt; do not invent one.
- Judge against the playbook sections you were given, not against general best \
practice, wherever the two differ.
- If the context is insufficient for the objective, say so and report what you \
COULD establish. A short honest answer beats a long invented one.
- No preamble, no restating the objective.\
"""


class Finding(BaseModel):
    """One claim, with the evidence that makes it checkable.

    Every field except `claim` exists to be verified or acted on. Free text was
    the previous contract and it could not require any of this: a prompt asking
    for evidence produced "no issues were found" three times out of four, and
    six fabricated findings the time before that.
    """

    claim: str = Field(description="What is WRONG, in one sentence. Not what the code does.")
    failure: str = Field(
        description=(
            "The specific condition under which this misbehaves, and what happens then. "
            "Concrete: name the input, the state, or the response that triggers it. "
            "If you cannot name one, this is not a finding."
        )
    )
    file: str = Field(description="Exactly as shown to you.")
    lines: str = Field(description='A real line range, e.g. "213" or "213-227".')
    quoted_lines: str = Field(
        description=(
            "The lines themselves, copied character for character from what you were "
            "shown, with their line-number prefixes. NOT a description of them, not an "
            "explanation of what they do. If you would need to write a sentence, you are "
            "filling in the wrong field -- that belongs in `failure`."
        )
    )
    severity: Literal["high", "medium", "low"]
    remediation: str = Field(description="What to change. Concrete.")


class WorkerReport(BaseModel):
    """What one worker returns.

    `summary` goes into state and is what the synthesizer and the terminal see;
    `findings` is verified and written to the run store as an artifact
    (ADR-008). `examined` is asked for separately because an empty findings
    list means nothing on its own -- it is the difference between a negative
    result and a worker that never looked, and run `w2` produced four reports
    where the two were indistinguishable.
    """

    summary: str = Field(description="Two or three sentences. What you found.", max_length=1200)
    examined: list[str] = Field(default_factory=list, description="The files you actually read.")
    findings: list[Finding] = Field(default_factory=list)
    context_was_sufficient: bool = Field(
        description="False if you needed something you were not shown."
    )
    missing: list[str] = Field(
        default_factory=list,
        description="What you needed and did not have. One short line each. Empty if none.",
    )


class Observation(BaseModel):
    """One claim about what the code does, with the lines that show it.

    Deliberately NOT `Finding`. A finding must name a `failure`, a `severity`
    and a `remediation`, and for "how does the playbook search work" all three
    are meaningless -- a model required to fill them either invents them or
    says less, and this project has already measured that verification inside
    generation suppresses output. The citation half is identical and is
    checked by the same code; the substance half is the part that differs.
    """

    claim: str = Field(description="What the code does, in one sentence.")
    file: str = Field(description="Exactly as shown to you.")
    lines: str = Field(description='A real line range, e.g. "213" or "213-227".')
    quoted_lines: str = Field(
        description=(
            "The lines themselves, copied character for character from what you were "
            "shown, with their line-number prefixes. NOT a description of them."
        )
    )
