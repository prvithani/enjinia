---
name: review
description: Enjinia review of any branch: nine base lenses plus domain pack lenses, read-only, one consolidated table.
disable-model-invocation: true
argument-hint: [base ref] [spec or plan paths]
---

Read `${CLAUDE_PLUGIN_ROOT}/adapters/claude-code/operations.md`, then follow
`${CLAUDE_PLUGIN_ROOT}/core/lenses.md` for: $ARGUMENTS
The base defaults to the repo's default branch.

In Claude Code:
- Start all reviewers in parallel: one Agent call each, in one message.
  Model: opus for a reviewer holding lens 1, 2 or 8; sonnet for the rest.
- Lens 6: if the `complexity-analyzer` skill is available, the reviewer runs
  it over the diff and uses its findings table verbatim.
- Lens 9: if the `ponytail-review` skill is available, the reviewer runs it
  over the diff for the code side, its lines verbatim, including its
  `net:` total.
- Give the user a status line as each reviewer returns.
- Re-check with SendMessage to the same reviewer, one batched message after
  all fixes: a reviewer idle over 5 minutes reads its whole context again.
