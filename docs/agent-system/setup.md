# Setup and staged activation

**Scheduled runs now use [budget mode](cost-saving.md).** For small daily feature commits, use [daily feature setup](daily-features.md). Start with budget mode for cost controls, paid manual opt-in, default one-call daily triage and three-call weekly development. The original ten-role workflow below is retained as an advanced opt-in profile; its eight/nine-call topology is no longer the scheduled default.

Start with [the baseline](repository-baseline.md). The automation is a separate
Python subsystem; it does not require rewriting or retraining the poker model.
Use the existing checkout in each isolated cloud task. Do not create additional
Git worktrees unless explicitly requested.

## Local verification

Use Python 3.12 and the project's existing environment, or create a virtual
environment and install `requirements.txt`. Automation logic primarily uses the
Python standard library; its tests use the existing pytest installation.

```bash
python -m pytest tests/automation -q
AI_AUTOMATION_DRY_RUN=true python -m automation.orchestrator prepare --mode daily --output .ai-run
AI_AUTOMATION_DRY_RUN=true python -m automation.orchestrator report --mode daily --run-dir .ai-run
```

The `prepare` and `report` commands do not demonstrate that a live Codex task
completed. Tests using controlled fixtures exercise orchestration and validation,
not the external provider's model quality. Run the full application test suite
with `python -m pytest -q` before reviewing integration changes.

For actual AI execution use the role-specific scheduled workflow or configure a
supported Codex CLI installation and authentication for the local execution
layer. Never copy a secret into prompts, source code, reports or command logs.
An installed Codex CLI alone is not proof of authenticated API access.

## GitHub configuration

Review and merge the automation PR through the repository's normal review
process. Scheduled workflows run from the default branch; a workflow merely
present in a development branch is not an active schedule.

In GitHub repository **Settings → Secrets and variables → Actions**, add:

- Secret `OPENAI_API_KEY`: a key with access to the desired Codex model/provider.
  Enter its value in GitHub, never in chat or a tracked `.env` file.
- Variable `AI_AUTOMATION_ENABLED`: initially `false`; set to `true` only for
  the stage being tested.
- Variable `AI_AUTOMATION_DRY_RUN`: initially `true`. Leave true through the first
  successful hosted inspection and evidence review.
- Variable `AI_AUTOMATION_STAGE`: initially `readonly`; later stages are `issues`,
  `repairs`, and `features`.
- Optional variable `AI_AUTOMATION_MODEL`: a model ID actually available to your
  API project. Leave unset to use the official Codex action's supported default.

Optional environment limits are `AI_MAX_ISSUES`, `AI_MAX_REPAIRS`, `AI_MAX_PRS`,
`AI_MAX_RETRIES`, `AI_MAX_AGENT_SECONDS`, `AI_MAX_RUN_SECONDS`,
`AI_MAX_AGENT_CALLS`, and `AI_MAX_OUTPUT_TOKENS`. Defaults are conservative;
consult `automation/config.py` before changing them. These Config/CodexRunner limits apply to the standalone execution layer. The
hosted Actions topology instead has fixed call ceilings (eight daily, nine
weekly) and step/job timeouts. The official Action does not expose per-call
usage/billing here; no hard hosted token or dollar cap is claimed. Observed usage
limits are not a substitute for provider-side spending limits.

With `AI_AUTOMATION_ENABLED=false`, a manual dispatch may inspect in dry-run
mode but cannot publish, even if the dry-run variable was set false. Scheduled
runs remain gated off. Enabling write stages requires both enabled true and
explicit dry-run false, plus the corresponding stage and publication checks.

The GitHub-generated `GITHUB_TOKEN` is scoped per job by the workflow, rather than
shared with every agent. Do not supply a broad personal token to analysis jobs.
If the organization disallows Actions-created PRs, a maintainer must enable the
appropriate repository setting through its normal policy; the automation must not
bypass it. Check Actions artifact retention and access before enabling a stage.

## Rollout checklist

1. **Readonly:** Dispatch daily maintenance with dry-run enabled. Confirm actual
   Codex outputs, valid structured results, useful tests and report generation.
   Confirm the time gate allows the intended local scheduled run and state is
   recovered from the previous trusted completed run.
2. **Issues:** Inspect fixture and hosted evidence first. Set stage `issues` and
   explicitly set dry-run false only after validating deduplication, sensitivity
   rejection and issue payloads. Monitor false positives and duplicate rates.
3. **Repairs:** Set stage `repairs` only after an independent QA rejection has
   blocked a controlled failure. Verify only dedicated branches and draft PRs are
   produced, required checks run, and no write token reaches candidate code.
4. **Features:** Set stage `features` after a safe feature pipeline passes its
   evidence checks. Review weekly scoring, acceptance criteria and scope.
5. **Monitoring:** Keep reviewing failures, retries, artifacts, task age, QA
   rejection, cost/usage data and unresolved private security review counts.

No stage permits automatic merge, production deployment, database migrations,
authentication/infrastructure changes, important asset deletion, purchases, or
repository-security changes. Configure branch protection and required checks as
a separate reviewed administrative operation. Current protection state could
not be inspected because this environment's repository REST requests returned
403; it must not be assumed absent or correctly configured.

## Current-instance limitations

The official Codex action's current README and `action.yml` were retrieved and
consulted. Requests to the general Codex documentation and GitHub documentation
sites returned 403 in this environment. GitHub repository/issue/protection REST
reads also returned 403. `OPENAI_API_KEY` was not present, so no authenticated
live Codex run or hosted schedule was claimed during local implementation.

Local dry-run results, source files, hosted workflow execution, publication of
issues/PRs and activation are separate claims. Only the steps supported by actual
evidence should be marked complete in a deployment report.

For a locally authenticated Codex CLI, execute one bounded role after `prepare`:

```bash
python -m automation.orchestrator run-agent --mode daily --run-dir .ai-run --role repository-intelligence
```

Each invocation is a fresh Codex process. Cumulative observed calls, tokens and
wall time are saved to `usage.json`; exhausted budgets block later invocations.
This command was protocol-tested with an explicit fake CLI, not billed against
a live provider in the implementation environment.
