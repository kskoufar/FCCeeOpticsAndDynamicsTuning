# Working on FCCeeOpticsAndDynamicsTuning

Read the [project guide](PROJECT_CONTEXT.md) first. It holds the current physics conventions, model support
and roadmap. The [decision record](PROJECT_HISTORY.md) identifies the upstream inputs used for comparisons.

- Follow the [working rules](PROJECT_CONTEXT.md#working-rules). For a new physics or source adaptation,
  explain the original behavior, the proposed change and any conflict, then obtain the user's approval.
  Proceed with work already approved.
- Keep the constructor interactive and modular. Preserve inherited formulas and intentional future
  interfaces. Inspect the selected native JSON before drawing conclusions about a model. Leave sibling
  source repositories untouched.
- Report what changed and what was verified. Update the applicable section of the project guide for durable
  changes. A future project skill should point to that guide.
- Publishing, pushing or proposing an upstream contribution requires explicit authorization.
