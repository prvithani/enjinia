# Review lenses

A read-only review of one diff: the nine base lenses below, plus the
lenses of each domain pack the diff touches (`packs/<pack>/lenses.md`).
Stage 5 runs it on each slice (`stages/phase-review.md`). A human can run it
on any branch.

Input: the diff (`git diff <base>...HEAD`), and the spec and plan it must
conform to, if any.

## Reviewers

- Each reviewer is a fresh, read-only agent. It gets its lens text, the
  diff and the spec sections, not the implementer's reasoning.
- Under 300 changed source lines: three reviewers, for lenses 1+2+5,
  3+6+8+9 and 4+7. Otherwise one reviewer per lens. Each pack gets one
  reviewer for its lenses.
- Reviewers that hold lens 1, 2 or 8 run on the strongest model.
- A reviewer reads the diff and the functions it touches. It reads other
  code only to prove a finding. It runs no test suite, because suites can
  share databases and ports. When a finding needs a test run, the reviewer
  asks the agent that started it.

## Base lenses

1. Correctness: edge cases, error paths, boundary inputs.
2. Concurrency and crash safety: races, ordering, and the state a crash at
   any step leaves behind.
3. Reuse and duplication: any logic that exists in two paths.
4. Tests: coverage of the changed behavior and fixture isolation.
5. Performance: regressions, measured.
6. Complexity: cyclomatic and cognitive complexity and nesting of the
   functions the diff touches, with the measured scores.
7. Docs and spec drift: docs, comments and spec text the diff makes false.
8. Design: mechanism vs policy ("if a second user appeared, would I have
   to refactor?"), separation of concerns and dependency direction,
   encapsulation, one representation per piece of knowledge, extension
   points with only one user (YAGNI), illegal states and fail fast, changes
   to extension points that other code relies on, one word for one meaning,
   and conformance to the approved spec and plan (each deviation recorded).
9. Deletion: what the diff can lose.
   - dead code, and functions the change stopped calling;
   - a fact said in two places, in code or prose: keep one, the other
     points to it;
   - comments that tell history (what it was before, what changed): that
     belongs in the commit message;
   - comments and docstrings that restate the code, or hold more than the
     objective and the reasoning behind decisions. How the code works
     belongs there only when the logic is complex. A why found nowhere else
     stays;
   - tests that cannot fail when the business logic changes;
   - reinvented standard library, unneeded dependencies.

   Each finding gives the lines to cut and what keeps the fact (or
   nothing). The lens ends with the net line count the diff could lose.

## Findings

- Each finding cites `file:line` and gives a repro or a measurement. No
  unverified root cause.
- Severity is Critical, Important or Nit. What counts as a finding: the
  review rules in Enjinia's spec, 7.3 (`docs/specs/enjinia/spec.md`).
- The review ends with one consolidated table: lens, severity, `file:line`,
  finding, evidence. Run on its own, it then stops for the human's go
  before any fix. In stage 5, step 5 says how fixes run.
- After all fixes, each reviewer re-checks its own findings: resolved,
  partly or not, with `file:line`, plus any defect the fixes added. Fixes
  and re-checks repeat until every reviewer approves the exact code that
  merges. An open question is not an approval. There is no round limit, but
  two cases go to the human (`gate`): a disagreement on a judgment, not a
  defect, with both positions; and two rounds that each find a new case in
  the same area, with a proposal for a read-only design pass. A lens with
  a Critical or Important finding re-checks; a Nit-only lens re-checks only
  when a fix touched its files, otherwise its approval stands.
