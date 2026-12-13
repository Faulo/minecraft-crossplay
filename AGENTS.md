# Agent instructions

Read README.md before making changes.

## Repository boundaries

This repository owns workspace configuration, build orchestration, Jenkins,
packaging, and integration server configuration. The repositories under sources/
are independent Git submodules. Keep Java fixes, upstreamable build fixes, and
their tests in the relevant fork. Keep Slothsoft infrastructure in this repository.
Preserve upstream package names and licenses.

Read the applicable AGENTS.md and contribution instructions within each submodule.
Geyser's AGENTS.md links its organization-wide AI policy. Follow its requirements
for human testing, AI disclosure, and human-authored upstream discussions and PRs.
The upstream policy is https://github.com/GeyserMC/.github/blob/master/AI_POLICY.md.

## Git

Git mutations require authorization for the current task. The user chooses branches.
Inspect branch and working-tree status in every affected repository before editing
and again before committing. Preserve unknown local changes. Keep commits cohesive
and use Conventional Commits. Read the configured author name and email before
committing, append ` (Codex)` once to the name, and pass that identity explicitly
with --author while retaining the configured email. Keep Git configuration intact.
Force-pushing, amending, rebasing, resetting, and discarding work require explicit
authorization for the specific operation.

Push submodule commits before pushing a parent commit that references them. CI must
use the recorded recursive submodule SHAs. Source updates are deliberate changes.

## Development and validation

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
