# Engineering automation architecture

The subsystem runs on GitHub-hosted runners, so scheduled execution does not
require a personal computer to remain online. This is an implementation design;
the presence of workflows does not establish that they are deployed or active.
See [setup](setup.md) and [operations](operations.md) for the activation gates.

## Roles and contracts

The ten role instructions live beside, but do not replace, the poker algorithms
under `agents/`. Each role receives a distinct task and produces a schema-checked
JSON envelope: `agent`, `status`, `summary`, `findings`, `features`, `task`.
Statuses are `ok`, `blocked`, `failed`; unused lists are empty and an unused task
is null. A nonnull task has exactly `title`, `description`, `acceptance_criteria`
and `affected_files`. Feature entries have `name`, `problem`, `user_benefit`,
`approach`, `complexity`, `risks`, `acceptance_criteria` and five integer `scores`
(`user_value`, `feasibility`, `reliability`, `maintenance`, `risk`). Strict validation is implemented in `automation/validation.py`.

| Role | Main input | Main output and validation |
| --- | --- | --- |
| Engineering Orchestrator | Repository context, validated results, persistent state, budgets | Bounded task selection, completion/recovery decisions; evidence and budget gates |
| Repository Intelligence | Checkout, changes, available issue/PR/CI metadata | `repository_analysis.json`; architecture/risk summary and relevant checks |
| Bug Hunter | Checkout, commands, known findings | `bug_findings.json`; full reproduction evidence; suspected is not confirmed |
| Security Auditor | Code, dependencies, available scanner evidence | `security_findings.json`; sensitive/private-review treatment, no secret output |
| GitHub Issue Manager | Validated confirmed defects and all-state issue metadata | Fingerprinted issue plans; open and closed deduplication |
| Autonomous Debugging | One eligible confirmed defect and acceptance criteria | Minimal repair and regression checks; isolated candidate patch |
| Feature Research | Project state, feedback, prior candidates | At least three scored proposals; one bounded selection or explicit deferral |
| Feature Development | Selected feature/specification | Scoped implementation, tests and documentation in a candidate patch |
| Independent QA | Exact candidate patch, baseline and acceptance criteria | Separate review/validation decision; rejection blocks publication |
| Documentation and Reporting | Validated results, state, publication receipts | `daily_report.md` or `weekly_report.md`; honest results and unresolved work |

`automation/orchestrator.py` coordinates phases. `daily_pipeline.py` and
`weekly_pipeline.py` express maintenance and feature policy. `codex_runner.py`
provides an execution layer for separate Codex tasks. GitHub Actions invokes the
official `openai/codex-action` independently for the configured roles; a single
Codex response is not treated as ten independent agents. Implementation and QA
are distinct passes. QA approval requires reviewer `status: ok`, no unresolved
findings, and the independently run trusted pytest gate passing for the exact
patch checksum. Custom model-authored approval flags are not accepted. Generated
claims do not replace trusted check results.

The deployed action inputs are based on the retrieved official action manifest
and README. The action manages its own API authentication/proxy for that step;
a following subprocess must not assume the step's provider proxy is still alive.
Local CLI execution requires its own configured Codex authentication.

A structurally valid blocked response is, for example:

```json
{
  "agent": "repository-intelligence",
  "status": "blocked",
  "summary": "Repository metadata could not be retrieved; remote issue state is unknown.",
  "findings": [],
  "features": [],
  "task": null
}
```

This illustrates the contract, not a successful model execution. In particular,
agent-produced `verification` fields are rejected. Only the trusted reproduction
phase may attach confirmation evidence after replaying an allowlisted command.

## Evidence and task lifecycle

1. Prepare repository context and restore state from a previous trusted completed run.
2. Run role-specific inspection tasks with read-only GitHub permissions.
3. Validate JSON structure, classifications, reproduction and sensitivity.
4. Deduplicate findings, generate issue plans and choose bounded repair/feature work.
5. Make candidate changes in a separate checkout without publishing credentials.
6. Review the exact changes independently and run required checks.
7. Pass approved plans/patches to deterministic publishers in fresh jobs.
8. Save resumable state and safe reports as workflow artifacts.

A failed or interrupted task retains its identity and retry count. Completed tasks
are not repeated solely because a runner restarted. Reconciliation with GitHub
issues/PRs is required when publication may have completed before state was saved.
Artifacts have finite retention and are not an infinite database; GitHub issue/PR
fingerprints and branch identities provide additional reconciliation points.

## Scoring and budgets

Weekly desirability is `0.30*user_value + 0.20*feasibility +
0.20*reliability + 0.15*maintenance + 0.15*risk`. All five inputs are
1–5; a larger maintenance/risk score means lower maintenance burden/risk. At most
one budget-fitting feature is implemented, and critical stabilization takes
precedence. A feature quota does not authorize unrelated work.

Default configured ceilings are three new bug issues, two repair attempts, two
draft PRs and two retries per defect. This initial orchestrator is more restrictive:
it selects at most one implementation per run and performs one independent QA
pass; a rejection remains unresolved for a bounded later retry instead of running
an unbounded revision loop. Weekly research requires at least three candidates.

The standalone `CodexRunner` enforces invocation timeouts/call counts and blocks
subsequent calls after its observed token allowance is reached. It cannot stop an
already billed in-flight call at an exact token or dollar boundary. The hosted
Action workflow uses fixed topology ceilings of eight Codex calls for a daily run
and nine for a weekly run, plus step/job timeouts. Its action does not expose
provider billing or usage to this control plane, and local Config token limits
are not a hosted hard token cap. Unavailable costs remain unknown, never zero.
Use provider project spending controls for a separate monetary limit.

## Publication boundary

`github_client.py`, `issue_manager.py`, `pr_manager.py` and `state_manager.py`
handle REST requests, deduplication, draft publication and durable state. Analysis
never receives a write-capable repository token. A publisher does not execute
agent-generated shell commands. Security findings and protected operations are
not public automatic issue/PR tasks. All created pull requests remain drafts;
merging and protected operations require human decisions.

## Default cost-saving profile

The daily/weekly wrappers call `ai-budget.yml`: deterministic checks first, then
one eligible read-only analysis call and, only when budget and acceptance gates
permit, one coding call and one independent QA call. Reporting/publishing use no
AI. The original ten-role graph remains reusable for explicit advanced use. See
[cost-saving.md](cost-saving.md) for cache reservations, manual opt-in, mode
limits and compact context. Logical responsibilities are combined in budget
analysis; this profile does not claim ten independent model executions.
