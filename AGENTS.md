# Working on FCCeeOpticsAndDynamicsTuning

Start with the [README](README.md) and the [guide sections](PROJECT_CONTEXT.md#scope-and-current-state)
relevant to the task. Use the [source record](PROJECT_HISTORY.md#inspected-software-and-data)
when comparing an implementation with upstream work.

## Scope and approval

- Explain proposed changes and obtain approval before applying them, including trials of new
  corrector layouts or matching designs on temporary lines. Continue work already approved.
  A diagnosis request covers checks of the existing design.
- For new physics or a source adaptation, explain the original behaviour, the proposed change
  and any conflict. Follow the constructor sequence in `FCCeePerformanceStudies/studies/construct_lattice.py`.
  Flag differences in physics or magnet selection before implementation.
- Preserve other contributors' work and leave sibling repositories untouched. Get explicit authorization
  for commits, pushes, public tags, other publication, new companion repositories and upstream requests.

## Implementation and verification

- Keep the numbered interactive cells, ordinary package imports and intended future interfaces.
  Put study helpers in this project’s supporting modules. Give each helper a short docstring
  with its purpose and relevant units, return value or effect on the line.
- Use [project naming conventions](PROJECT_CONTEXT.md#run-and-environment). Prefer explicit steps
  when they clarify the physics. Keep formulas next to their controls.
  Preserve defaults, correlations, units and the order of corrections.
- Inspect the selected native JSON and definitions before drawing conclusions about the machine.
  Check dispersion suppressor limits against the last dipole. Confirm the source and applicability
  of any supplement to the latest agreed input tables.
- Run the [relevant checks](PROJECT_CONTEXT.md#checks-and-test-outputs). Report changes and
  verification using exact filenames, function names and units. Identify any remaining limitations.
- Keep input guidance and source citations beside the active YAML entries. Record durable behaviour
  in the [guide](PROJECT_CONTEXT.md) and the reasons and sources in the [decision record](PROJECT_HISTORY.md).
