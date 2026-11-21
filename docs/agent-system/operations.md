# Operations

## Timing and concurrency

Daily maintenance targets **08:00 America/Indiana/Indianapolis**. Weekly feature
development targets **Sunday 10:00** in the same time zone. The workflows use two
UTC cron candidates per local time and a Python `zoneinfo` gate to select the
correct one across daylight-saving changes. Manual `workflow_dispatch` is
supported and does not require waiting for the scheduled hour. GitHub can delay
scheduled jobs; this is not a real-time execution guarantee.

Daily and weekly workflows share a concurrency group so they do not race issue,
branch and persistent-state publication. Budget exhaustion produces pending work
for a later run instead of extending the run indefinitely.

## Trigger and inspect

After the workflow files are merged into the default branch and secrets are
configured, open the repository's **Actions** tab, select the daily or weekly
workflow and choose **Run workflow**. Begin with dry-run enabled. Inspect each
role's status and actual execution evidence, not just a green orchestration job.

The orchestration CLI is `python -m automation.orchestrator COMMAND --mode
{daily,weekly} --run-dir .ai-run`. Supported phases include `prepare` (also
`--output .ai-run`), `agent-prompt --role ROLE`, `aggregate`, `plan`,
`publish-issues`, `publish-prs`, `report`, `restore`, `capture-patch`,
`apply-patch`, `qa-check`, `finalize`, `sanitize`, and `bind-issues`. `gate` handles scheduled time selection.
The workflows compose these phases; invoking a publisher manually still requires
its own dry-run/stage/validation checks and appropriately scoped credentials.

Intermediate contracts are `.ai-run/schema.json`, `prompts/{role}.md`,
`outputs/{role}.json`, `task.json` and `plans.json`. Treat these as data, never shell
scripts. Typical workflow artifacts carry context, role outputs, plans, candidate
changes, approved changes, state and safe reports. State/report retention is
90 days; context/plans/change/approved artifacts use 30 days and role outputs
14 days. Actual retention remains bounded by GitHub repository policy. Sensitive security findings
must not be copied into ordinary downloadable artifacts or step summaries.

## Recovery and idempotence

Restore the most recent usable state from a trusted completed default-branch
run of the daily or weekly workflow. Failed or cancelled runs are eligible only
when their report job uploaded a valid ledger. Pull-request runs and other
branches cannot supply state. An interruption before upload still requires
reconciliation against remote Issues and PRs. State includes completed/pending/failed tasks, retry counts and known
publication identities. Updates are written atomically. When a run was interrupted
after publishing, reconcile existing all-state GitHub issues and PRs before
retrying. A lost local file is not permission to recreate a completed issue or PR.

Issue fingerprints match both open and closed issues; matching closed work should
be reviewed rather than silently refiled. Dedicated repair/feature branch names
and publication metadata provide additional idempotence. A failed evidence replay
or rejected QA pass leaves a task unresolved. Do not manually change a failed
result to passed to unblock publication.

Artifacts expire according to repository retention policy. If no valid state
artifact remains, report that gap and rebuild safe context from GitHub metadata.
Do not claim knowledge of historical coverage, costs or task status that cannot
be recovered. Never blindly apply an artifact from an untrusted fork/run.

## Pause, resume and emergency stop

Set `AI_AUTOMATION_ENABLED=false` to stop scheduled work, and cancel any active
runs in GitHub Actions. Keep `AI_AUTOMATION_DRY_RUN=true` while investigating.
Disabling future schedules does not retroactively undo an already-created issue
or draft PR. Do not delete user work as an emergency-stop implementation.

To resume, fix the cause, restore the last valid state, inspect unfinished tasks,
then dispatch a dry-run before reenabling the desired stage. Keep retry limits
and stage gates in place rather than manually bypassing repository protections.

## Reports and interpretation

Daily reports cover inspected files, actual checks, confirmed/suspected defects,
issues/PRs actually published, unresolved work and private-review counts. Weekly
reports also include at least three scored candidates, one selected bounded task,
acceptance criteria and independent QA. Unknown cost/coverage values remain
unknown. Review actual run success, confirmed/false-positive rates, duplicate
rates, open task age, QA rejection and feature completion over time.

Do not mark a draft PR ready when required checks fail. The automation never
merges; maintainers retain approval over merges and protected changes. Live
activation status must be established from GitHub runs, not inferred from local
unit tests or a workflow file's presence.
