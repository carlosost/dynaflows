export const meta = {
  name: 'audit-three-lenses',
  description: 'Three independent lenses over one package, merged in code',
  phases: [{ title: 'Find' }],
}

// Step 1 only: exactly three agents, the limit agreed for the meter check. The
// `verify` stage of arm W is added before step 4.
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

// Raw reports, not a merged list. `merge` in run_arm.py does that for every
// arm, so W and S×k are cut to five by the same code.
const done = reports.filter(Boolean)
return { agents: LENSES.length, reports: done }
