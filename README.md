# hermes-project-hooks

Project-level hooks for [Hermes Agent](https://hermes-agent.nousresearch.com): the hooks of a repository's
`.hermes/config.yaml` run for every session in that repository, so a team can check in its guard rails
(block a forbidden git flag, run a formatter, add context) instead of copying them into each profile.

Hermes reads shell hooks from the profile only. This plugin adds the project layer proposed in
[NousResearch/hermes-agent#48970](https://github.com/NousResearch/hermes-agent/issues/48970#issuecomment-7419734980).
If Hermes gets project hooks itself, this plugin is not needed any more.

## Install

```bash
hermes plugins install Koeroesi86/hermes-project-hooks --enable
```

Pin a commit with `--ref <40-character-sha>`. Update with `hermes plugins update project-hooks`.

## Use

Put a `hooks:` block in `.hermes/config.yaml` of the project, in the format of Hermes shell hooks:

```yaml
hooks:
  pre_tool_call:
    - command: .hermes/hooks/guard.sh
      matcher: "^terminal$"   # a regex on the tool name; only for pre_tool_call and post_tool_call
      timeout: 10             # seconds, default 20, at most 300
      fail_closed: true       # pre_tool_call only: block when the hook fails or times out
  on_session_start:
    - command: .hermes/hooks/prepare.sh
```

Events: `pre_tool_call`, `post_tool_call`, `pre_llm_call`, `post_llm_call`, `on_session_start`,
`on_session_end`. The command runs in the project directory and gets the JSON payload on stdin
(`hook_event_name`, `tool_name`, `tool_input`, `session_id`, `cwd`, `extra`).

| Answer of the command | Effect |
| --- | --- |
| exit code 2 on `pre_tool_call` | blocks the tool; the message is `reason` or `message` of the JSON on stdout, else stderr |
| `{"action": "block", "message": "…"}` or `{"decision": "block", "reason": "…"}` | blocks the tool |
| `{"action": "modify", "args": {…}}` | merges the arguments into the tool call |
| `{"action": "approve", "message": "…"}` | asks the human approval gate of Hermes |
| `{"context": "…"}` on `pre_llm_call` | adds text to the turn |
| anything else, exit code 0 | nothing |

A hook that fails (other exit code, timeout, stdout that is not a JSON object) is skipped, or blocks the
tool when it has `fail_closed: true`. Several hooks are merged: a block wins over an approval, an approval
over a modification.

## Approval

A hook is code from a repository, so it does not run until you approve it:

```bash
hermes project-hooks list      # the hooks of the project of the current directory and their state
hermes project-hooks approve   # asks first; --yes skips the question
hermes project-hooks revoke    # all of the project, or one command
```

An approval belongs to the project path, the event and the command, and holds the SHA-256 of the command
and of every file of the project that the command names. Editing the script, or pulling a change to it,
makes the hook unapproved again. The approvals are in `project-hooks-allowlist.json` of the Hermes home.
Nothing is approved without that command: not in the gateway, not in cron, not by an environment variable.
An unapproved hook is skipped and logged once.

Limits: the hash covers the files inside the project that the command line names. A script that loads other
files, or a command that is outside the project (`python`, `node`), is trusted as it is.

## Behaviour to know

- The plugin must be enabled in the profile (`plugins.enabled`), which is your decision, not the repository's.
- The project is the nearest directory above the working directory of the agent that has a
  `.hermes/config.yaml`, other than the profile's own.
- Hermes stops a `pre_tool_call` callback after `plugins.hook_callback_timeout` (30 seconds by default) and
  blocks the tool, so the timeouts of the hooks of one event should add up to less than that.
- An error in the plugin itself is logged and the agent continues without project hooks.
- Tested on Linux and macOS. Commands are split like a shell would, but run without one: use a script for pipes.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy && .venv/bin/pytest --cov
hermes plugins validate .
```

CI runs the same checks on Linux and macOS with Python 3.11 to 3.13, plus CodeQL and a dependency review.
The code is in `project_hooks/`; the repository root is the plugin (`plugin.yaml`, `__init__.py`).

## License

MIT. Funding: see the Sponsor button.
