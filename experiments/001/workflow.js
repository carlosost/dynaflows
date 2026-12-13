export const meta = {
  name: 'audit-three-lenses',
  description: 'Three independent lenses over one package, then one check of every finding',
  phases: [{ title: 'Find' }, { title: 'Verify' }],
}

// These three texts were committed in step 1, before anyone knew which bugs a
// single agent misses. A test compares them with that commit.
const LENSES = [
  ['data', 'Look hardest at data that is stored, updated, deleted or looked up: can it become wrong, stale or lost?'],
  ['inputs', 'Look hardest at unusual but legal inputs: duplicates, empties, repeats and ordering.'],
  ['failure', 'Look hardest at failure paths and at what callers are told: errors, partial work and wrong counts.'],
]

phase('Find')
const reports = await parallel(
  LENSES.map(([label, focus]) => () =>
    agent(`${args.prompt}\n\n${focus}`, { label, schema: args.schema }),
  ),
)

const done = reports.filter(Boolean)

// One fresh agent checks every finding. It can only reject: the wording, the
// lines and the order stay the finders', and `merge` in run_arm.py cuts W and
// S×k to five by the same rule.
const candidates = done.flatMap((report, from) =>
  report.findings.map((finding, rank) => ({ id: `${from}.${rank}`, ...finding })),
)
phase('Verify')
const checked = candidates.length
  ? await agent(
      `${args.verify}\n\nFINDINGS\n${JSON.stringify(candidates, null, 1)}`,
      { label: 'verify', schema: args.verdictSchema },
    )
  : { verdicts: [] }

return {
  agents: LENSES.length,
  reports: done,
  // null when the checker died, which is not the same as rejecting nothing.
  verdicts: checked ? checked.verdicts : null,
}
