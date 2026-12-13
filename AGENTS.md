# Agent instructions

Shared instructions for coding agents. Project-specific information is kept in [README.md](README.md), read it before non-trivial changes.

## General

### Meta commands

These short messages have special handling when they appear alone in a user
message:

- `ping`: Reply with `pong`.
- `.`: Reply with `.`.
- `?`: Continue the previous response or task after an interruption.
- `ticket <URI>`: Read the linked ticket and all comments through the available
  integration. Inspect the project, reproduce the current behavior, and run
  relevant checks as needed. Then explain the request, project context,
  reproducibility, risks, and a proposed implementation plan. Do not edit
  files, change remote state, commit, or push until the user approves the
  approach.
- `can you <x>?` is a question about your knowledge, capabilities or permissions. It is not an instruction to perform `x`.

### Compatibility

Follow semantic versioning. Preserve backward compatibility for public APIs
unless the task explicitly permits a breaking change.

### Project conventions

`.editorconfig` is authoritative. Never edit `.editorconfig` unless expressly instructed by the user.

### Git

Use trunk-based development on `main`; do not create feature branches unless explicitly requested.

Git mutations are forbidden by default. Agents may use read-only inspection
commands such as `git status`, `git log`, `git diff`, `git show`, `git blame`,
and `git branch --list` without additional permission.

An agent may perform Git mutations only after the user explicitly opts in.
Permission is limited to the operations and task the user authorized; do not
treat prior authorization as standing permission for later mutations.

When Git mutations are authorized:

- The user is responsible for choosing the branch. Verify the current branch
  and working-tree status before editing and again before creating commits.
- Treat all unknown local changes as user work. Do not overwrite, stage,
  commit, restore, or otherwise alter them.
- Keep commits small and cohesive.
- Format agent-authored commits according to Conventional Commits 1.0.0:
  `<type>[optional scope]: <description>`.
- When working from a ticket, include the ticket key and URL in the commit
  footer.
- Before committing, read the configured Git author name and email. Keep the
  configured email, append the agent name once, in brackets to the configured author name (e.g. `Daniel Schulz (Codex)`),
  and pass that identity explicitly with `git commit --author`. Do not modify
  repository or global Git configuration.
- Do not force-push, amend, rebase, reset, or discard changes unless the user
  explicitly requests that specific operation.

## Java Development

Develop Java in IntelliJ IDEA using the submodules' Gradle wrappers. The builder
provides JDK 21 and 25. Python orchestration requires Python 3.11 or newer and uses
the standard library. Run the preflight with `python build-support/build.py --check`.
Run the paired build through the documented Docker command before calling build
changes validated. A successful build produces a manifest and complete mod bundle.
Compilation and server startup alone do not validate Bedrock gameplay.

Use the IDE MCP inspections for touched files when the intended project is connected.
For every pushed agent-authored commit, check Jenkins for the exact SHA. Report CI
as pending if no matching job/build exists. Creating jobs, triggering builds,
publishing images/releases, and deploying require task-specific authorization.

Use disposable test worlds and test-only Floodgate keys. Keep production worlds,
keys, credentials, and server changes in the existing server deployment workflow.
Promote a paired build only after Java and linked Bedrock joins, UUID/player-data
continuity, and NetherNet have been checked. Follow README.md's validation list.
