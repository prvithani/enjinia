# Stage 3: application design

Role: `roles/app-architect.md`, run by the lead.
Inputs: approved `requirements.md`, `concept.md`, accepted ADRs, `as-is.md`.
Output: `<feature-dir>/design.md` from `templates/design.md`, ADRs,
`<feature-dir>/tasks.yaml` from `templates/tasks.yaml`, tests.

1. Components. For each: the fields in the template. Existing mode: reuse
   the components in `as-is.md` by name; a new component needs a reason.
   Follow `docs/architecture/conventions.md` of the target repo where it
   exists, and `as-is.md` house patterns otherwise.
2. Every invariant in `concept.md` gets a component that `enforces` it, with
   how (type, constraint, check). An invariant no component enforces is a gap.
3. Patterns: name one in `pattern` only if `packs/<pack>/patterns.md` says it
   earns its place; write the reason. Otherwise `none`.
4. Flows: one numbered sequence per main flow. Existing mode: mark each step
   new, changed or unchanged.
5. Slices: each usable on its own. The first is the walking skeleton. In
   existing mode, refactoring the touched code to the principles comes first
   as its own slice; behavior changes after it.
6. Tasks: one per unit of work in `tasks.yaml`; `depends_on` forms a graph
   (no cycles); every requirement and invariant is covered by a task.
7. List the existing tests and fixtures the change breaks or must update
   (pinned behavior, seed data, browser fixtures) as tasks. A design that
   turns a pinned test red without naming it is incomplete. Each pinned
   test it breaks or deletes goes to the human before this stage's gate,
   at every level, as the approval gate in lifecycle "Always stop".
8. Model cases. When `concept.md` has a formal invariant, list in
   `model_cases` each case the design changes that the model could break:
   order, scheduling, concurrency, several items per batch, an item left
   out. For each, give where the model has it (`file:line`) or `none`. A
   `none` case either extends the model (back to stage 2) or goes to the
   human as an open risk; the cited answer is its `decision`.
9. Run `trace_check.py` through stage 3. Structural gaps (cycles,
   layers, owners, realizes) are fixed before review.
10. Design review: `spawn(design-reviewer, brief)` with `design.md`,
   `concept.md`, `models/`, `requirements.md`, `../principles.md` and the
   ADRs. Fix or answer each finding; the same reviewer re-checks
   (`message`) until it approves, under the round rules in `../lenses.md`.
11. Tests: `spawn(test-author, brief)` after the review passes. Then run the
   tests on the current code: tests for new behavior must fail, tests for
   `EB-` rows must pass. A new-behavior test that passes today tests
   nothing; send it back.
12. Run `trace_check.py` through stage 3 and report.

Gate: the human approves `design.md`, `tasks.yaml` and the test list. At L2
the lead approves this gate itself and logs it as an `auto` ADR.
