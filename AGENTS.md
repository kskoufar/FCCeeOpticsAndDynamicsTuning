# Instructions for agents working on FCCeeOpticsAndDynamicsTuning

Read [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) before planning or editing.
It records the user's requirements, source baselines, proposed roadmap,
approval status, scientific conventions, and outstanding decisions.

## Scope and style

- Build an Xsuite optics and performance tuning toolkit for the FCC-ee collider
  and booster.
- Use `../fccee_xsuite_tuning` as the starting skeleton and coding-style
  reference. Select useful elements from `../FCCeePerformanceStudies`.
- Keep functions clear, modules focused, settings explicit, and intermediate
  state inspectable. Prefer native Xsuite objects and explicit imports.
- Preserve the separation between correction modules and the workflow that
  evaluates Twiss, sequences corrections, accepts trials, and restores state.
- Keep improvements suitable for contributing back to `fccee_xsuite_tuning`.

## User approval requirement

The user explicitly requires discussion before implementation and their OK on
the information, quality, and implementation of each agreed increment.

- Before a code batch, present its bounded scope, affected files, inputs and
  outputs, physics assumptions, and proposed validation. Wait for explicit OK.
- After an approved batch, report the changes and actual validation results.
  Obtain the user's review before beginning another batch.
- Approval of a roadmap is not blanket approval to implement all phases.
  Apply requested amendments within the approved scope; propose expanded scope.
- Do not infer authorization to commit, push, or open a contribution from the
  long-term upstream goal. Obtain explicit authorization for those actions.
- Read-only review and maintenance of the requested discussion/decision
  documentation can proceed. Label new recommendations as proposals.
- As of the initial 2026-11-11 review, **no implementation phase is approved**.
  Check the context log and the current conversation for later approvals.
- The user subsequently selected GitHub hosting under personal account
  `kskoufar`, created the fork, and supplied its URL. Its upstream parent and
  local connection are verified, and `origin/main` has been fetched. Do not
  request fork creation or integration installation again for this setup.
  Toolkit code changes, new commits/pushes, and numerical studies still require
  their approval. Read the current context before continuing or requesting access.
- The user explicitly authorized the first baseline commit/push to their fork
  and an initial check on 2026-11-11. This covers publishing `development` with
  project documentation and retained artifacts, plus running the existing
  focused tests. It does not approve later toolkit implementation or upstream
  pull requests. Check the context for the actual result of that publication.
- Initial publication succeeded after the user completed GitHub CLI sign-in as
  `kskoufar`. `development` tracks `origin/development`; `main` remains the
  upstream baseline and the fork's default branch. The existing suite passed
  97 tests. Future work starts with the user's review of this checkpoint.

## Source and validation discipline

- Preserve existing user changes. The performance source contains modified
  files and untracked functionality; its HEAD is not the complete source state.
- Recheck source revisions and selected file contents before copying code.
  Preserve attribution and applicable license material.
- Preserve final `presentation/output/` decks, editable presentation build
  scripts, and historical `review/` material. The user authorized folder
  cleanup on 2026-11-11; generated presentation intermediates and `.DS_Store`
  were removed. Do not confuse source scripts with generated build output.
  Historical reviews and test reports are not validation of new work.
- Keep machine-specific identifiers and assumptions explicit. Do not assume
  that collider IPs, families, error recipes, or settings apply to the booster.
- State units and conventions, including emittance, multipoles, launch
  coordinates, RF/radiation/tapering, apertures, and random seeds.
- Keep calculation, tracking, plotting, and persistence separately callable.
- Reuse relevant tests and validate scientific behavior with meaningful checks.
  Report only tests and studies actually run; distinguish short checks from
  numerical physics validation. Agree numerical acceptance tolerances first.
- Distinguish survival maps, local momentum acceptance, RF acceptance, and
  lifetime models. Do not imply one calculation establishes another.

## Persistent handoff

Update `PROJECT_CONTEXT.md` when discussion changes the scope, a decision is
approved, a batch is completed, or validation adds material evidence. Record
what remains pending and the next authorized action. Keep user requirements,
assistant recommendations, and confirmed decisions clearly distinguished.
