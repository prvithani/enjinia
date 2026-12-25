# Lifecycle

The authoritative design is `docs/specs/enjinia/spec.md`. This file is the
runbook the lead (the agent that talks to the human) follows.

## Operations

Stage files use five abstract operations. The adapter maps them to tools.

- `spawn(role, brief)`: start a fresh agent with the role file and a brief of
  file pointers. Never pass a transcript. The brief asks the agent to end
  its report with a "For the human" list, empty or not.
- `message(agent, text)`: continue an agent that is still running.
- `run_layer(tasks)`: run independent tasks in parallel.
- `gate(question)`: ask the human and wait.
- `stop(reason)`: end the run and say why.

## Feature folder

Every artifact of one feature lives in one folder, `<feature-dir>`. Default:
`docs/specs/<feature>/` in the target repo. Triage may choose another folder
(for example an ignored scratch folder when another session owns the
branch); it records the choice in `triage.md`. Another folder must be in a
search folder of the human's settings (the adapter says which), or no check
runs on it.

## Order

0. `stages/triage.md`
1. `stages/as-is.md` (existing mode only; may run beside step 2, and ends
   before step 2's non-goal check)
2. `stages/requirements.md`
3. `stages/concept.md` (calls `stages/spike.md` when a fact must be measured)
4. `stages/app-design.md` (stage 3)
5. `stages/implement.md` (stage 4), slice by slice
6. `stages/phase-review.md` (stage 5), per slice and at the end

## Autonomy

Triage proposes a level; the human confirms it at the requirements gate.

| Level | Human approves | Lead decides and logs as an `auto` ADR |
|---|---|---|
| L1 | every gate | nothing |
| L2 (default) | requirements, concept | design, plan, slice reviews |
| L3 | requirements, final review | everything between |

Every decision the lead makes for the human is an `auto` ADR, checked
against the approved requirements and concept before it is recorded (a
check skipped in the first trial let an auto ADR contradict an approved
concept). Each stage report lists the stage's `auto` ADRs.

When no human is available (an eval or replay run), every stop below is
recorded as an open gate in the stage report, with the default the lead
took; the run never passes one silently, and its results say which gates
were open.

Always `stop` and ask, at every level, when:
- a requirement or invariant would change;
- a decision would change behavior an existing test pins: a test green on
  the base turns red, is skipped, is deleted, or is rewritten. For all but
  rewritten tests, `trace_check.py` reports gap `pinned-test-lost` until
  the human approves the loss: a `gate` whose question names the feature
  label and each test by its full report id in backticks
  (`` `class/name` ``), with the answers `Approve` and `Reject`. An
  `accepted` ADR cites the `Approve` answer. A rewritten test is the
  peer-reviewer's check;
- implementation finds a case the design does not cover. The lead names it
  a design gap and goes back to stage 3, or to stage 2 when an invariant or
  the model is involved. The human gates the reopened stage at every level.
  It never becomes a later task;
- a role's report has an item in its "For the human" list;
- a key decision rests on an unverified hypothesis that a spike cannot
  check (for example a dependency whose source is not available);
- the model checker finds a violation that no design change fixes;
- a review disagrees on a judgment, or two rounds each find a new case in
  the same area (`lenses.md`);
- cost or time passes twice the estimate;
- the next step is a push, merge, deploy, or any write outside
  `<feature-dir>` other than a tracker status.

## Rules for every stage

- Evidence or label. Every claim about the code cites file:line, or is marked
  `hypothesis` with how to disprove it.
- Never edit the target repo's code before stage 4.
- The lead passes each item of a role's "For the human" list to the human.
- Each stage ends by running `<enjinia>/core/scripts/trace_check.py` on
  `<feature-dir>` and reporting the gaps the stage owns. The adapter runs
  it and chooses its inputs (the human's records, test dirs, reports,
  base), not the lead; it blocks a commit on a gap. Stage files name only
  the stage. A gap the stage cannot close is listed in the stage report,
  not hidden.
- A decision of the human is cited as `(user <id>)`: the id of the record
  of the human's answer or message (the adapter says how to find it).
  Never paraphrase the human as their decision; cite it. The stage report
  shows every cited record the checker prints.
- Board: one item per stage, with the feature label, in the session board.
