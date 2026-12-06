# Claude Code operations

How the Claude Code adapter runs the abstract operations in
`core/lifecycle.md`.

- `spawn(role, brief)`: Agent tool, `subagent_type: general-purpose`. The
  prompt is the role file's text, then the brief (file pointers, the
  feature folder, the stop conditions). Name the model from the role file.
  State in the prompt: no commits, no pushes, no edits outside the feature
  folder unless the role allows them.
- `message(agent, text)`: SendMessage to the agent's id.
- `run_layer(tasks)`: one Agent call per task in the same response; the
  Workflow tool only when the human asked for workflows.
- `gate(question)`: AskUserQuestion when the answer is a choice; otherwise
  ask in plain text and end the turn. In the approval of a lost pinned test
  (lifecycle, "Always stop"), no label carries "(Recommended)".
- `stop(reason)`: end the turn with the reason and the board updated.

Paths: `<enjinia>` is `${CLAUDE_PLUGIN_ROOT}`. The model checker is
`${CLAUDE_PLUGIN_ROOT}/core/scripts/tlc`.

Trace-check: the plugin's hook `adapters/claude-code/check_hook.py` runs it
before each Bash command that makes a git commit and denies the command on
a gap; at each stop it shows the gaps to the human. Its docstring lists the
inputs it takes and the commands it cannot see. Search folders for a
feature folder outside `docs/specs/`: the human sets `ENJINIA_SPECS_ROOTS`
(colon-separated) in the `env` of `~/.claude/settings.json`. At a stage
end, run
`python3 ${CLAUDE_PLUGIN_ROOT}/adapters/claude-code/check_hook.py <repo>`,
or `<feature-dir>` before the branch has a `check:` entry. To cite a
decision, find its record by the question's text in the output of
`python3 ${CLAUDE_PLUGIN_ROOT}/adapters/claude-code/human_messages.py`;
its `id` goes in `(user <id>)`. Do not save that output in the feature
folder: it holds every record the human made.
