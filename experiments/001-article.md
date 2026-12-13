# I built an agent orchestrator. Then I measured it against asking twice.

*Carlos Ost, December 2026. The experiment was designed, run and analysed with Claude Code. Code, answer key
and raw output are in this repository.*

In September I built a command-line tool that split a coding task across several AI agents: one planned,
several worked in parallel, one wrote the summary. It had 727 tests and 27 recorded design decisions. What
it did not have was any evidence that splitting the work was better than not splitting it.

So before building more, I tested that one claim. The result was a tie, and I stopped.

## The comparison most demos skip

A team of agents usually beats one agent for a dull reason: it spends more. The fair question is what one
agent does **with the same money**.

| Approach | What it did |
|---|---|
| One agent | One session, one answer |
| One agent plus a sentence | The same, told to check its findings and look again |
| One agent, repeated | Independent sessions, merged, until they cost what the workflow cost |
| The workflow | Three agents in parallel, each looking for a different kind of problem, then a fourth that could only reject findings |

Every agent used the same model, Claude Sonnet 5.5, and could read the code but not run it.

## Bugs nobody planted

The task was to find real bugs: eleven that this project had shipped and later fixed. Each agent got the code
as it stood *before* the fix.

I checked every bug both ways. A script makes it happen in the old code and confirms it is gone in the fixed
code. Two of my eleven checks were wrong at first, and that is how I found out.

Scoring used no AI judge. A finding counted only if it pointed at the right lines and described the right
mechanism. The answer key was committed before the first scored run, and the rule for stopping before the
runs it would judge: **the workflow had to find at least 15 percentage points more than the repeated agent.**

## The result

| Approach | Known bugs found | Cost per round |
|---|---|---|
| One agent | 37.5% | $0.51 |
| One agent plus a sentence | 44.4% | $0.55 |
| **One agent, repeated** | **41.7%** | **$1.36** |
| **The workflow** | **41.7%** | **$1.38** |

*Average over three rounds and four packages. 58 runs, $9.89 at list prices.*

The workflow's lead was zero, in all three rounds. It was not only the same score: both approaches found the
**same four bugs** every time, and neither ever found the other seven.

The checking agent was not the problem. It rejected 14 of 113 findings, and none of those was a known bug. The
three searching agents had simply never reported the missing seven.

The extra sentence did slightly better for almost nothing, but its lead over the plain agent was under seven
points and came partly from one lucky find. I would try it. I would not claim it works.

## What surprised me

**Bugs were found almost always, or never.** In the pilot, four bugs turned up in 15 of 16 chances and seven in
0 of 28. When results look like that, asking again cannot help much, whether you ask one agent or four.

**My own earlier evidence was an illusion.** In September I had "measured" that three workers beat one. The
repeat option was reading a cache: three runs were one answer counted three times. The test that should have
caught it did not exist.

**The score missed part of the value.** The agents also reported bugs that were not on my list. I confirmed
three of them in the current code and fixed them.

## What this does not show

This is one model, one workflow, one codebase by one author, and one kind of task. I did not measure whether
the workflow's other findings were better. Above all, every package was small enough for one agent to read
whole. [A larger study](https://arxiv.org/abs/2611.33893) found parallel agents added little on typical tasks at
equal cost, and helped on hard tasks and very long sessions. I tested neither.

So the conclusion is not "orchestration does not work". It is narrower and more useful:

> Before you build a team of agents, spend the team's budget on one agent and compare.

That took one day and $12.74, including the pilot. The orchestrator had taken three weeks.

## Try it

- [The plan, the rules and the full result](001-orchestration-at-equal-cost.md)
- [The answer key](001/manifest.toml), and [the script that proves each bug](001/reproduce.py)
- [What I would test next](002-proposal-larger-than-one-context.md)
