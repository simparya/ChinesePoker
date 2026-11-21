# Budget-mode maintenance and feature development

The scheduled daily and weekly entry points now call `ai-budget.yml`. The
original ten-role `ai-engineering.yml` remains available as an advanced reusable
workflow, but neither scheduled entry point calls it. Budget mode combines
analysis responsibilities into one paid task, retains independent coding/QA
processes, and uses deterministic publishing and reporting.

## Actual execution and API calls

| Situation | OpenAI calls |
| --- | ---: |
| Daily tests/scanners pass, daily feature mode off (default) | 0 |
| Daily feature mode enabled with a healthy baseline and three-call budget | At most 3 |
| Missing key, automation disabled, or master call limit 0 | 0 |
| Manual run without the paid-AI checkbox | 0 |
| Scanner unavailable or security findings need private review | 0 |
| Unchanged already-attempted test failure within 7 days | 0 |
| New actionable daily test failure, default daily limit | At most 1 triage call |
| Weekly features stage, healthy baseline, default weekly limit | 1 planning call, plus implementation and independent QA only for an eligible task; at most 3 |
| Weekly feature task already attempted in the same Indianapolis calendar week | 0 |

The daily checks run real pytest tests and the trusted pip-audit/Bandit preflight
without an OpenAI credential. Collection errors, zero-test runs, tool outages
and timeouts are blockers, rather than paid speculative debugging tasks.
Private security findings are not sent to paid public-issue triage. The report
records scanner status/counts for private human review.

A failure fingerprint combines failed test IDs with tracked Python/configuration
source content, so unrelated documentation commits do not trigger another paid
investigation. Changed source or expiration of the seven-day cooldown allows a
new attempt. Cache entries are reserved and uploaded **before** invoking Codex,
including for calls that fail because of quota or timeouts. Trusted reservation
artifacts can restore state after cancellation before the final report.

Weekly planning runs at most once per Indianapolis ISO calendar week. A manual
`force_ai` retry bypasses cached attempts only after explicit `allow_paid_ai`
consent; it never overrides a disabled global switch, missing key, zero budget,
unhealthy baseline, private security blocker, or protected operations.

The first call uses one read-only bug-triage or feature-research task. It may
propose a small repair or three scored features. A second call implements only
the selected task; a third, separate call reviews it. Full deterministic QA,
exact-patch checks, dedicated publishing jobs and human-controlled merging are
retained. No additional AI coordinator, issue manager, or reporting call is made.
Failed required analysis prevents subsequent coding calls. Existing unresolved
tasks are not blindly retried without fresh evidence in budget mode.

## Settings

Set these under GitHub **Settings → Secrets and variables → Actions → Variables**.
Existing repository values are preserved; merging this code changes no settings.

| Variable | Default | Meaning |
| --- | --- | --- |
| `AI_AUTOMATION_ENABLED` | `false` | Enables scheduled checks and permits eligible AI. Disabled manual runs perform checks only. |
| `AI_AUTOMATION_DRY_RUN` | `true` | Prevents GitHub writes; eligible AI still costs API credits. |
| `AI_AUTOMATION_STAGE` | `readonly` | `issues`, `repairs`, and `features` progressively permit publication/implementation. Weekly feature AI requires `features`. |
| `AI_MAX_AGENT_CALLS` | `3` | Master per-run ceiling. `0` guarantees no AI calls; `1` or `2` permits analysis only. Values above 3 do not add calls in budget mode. |
| `AI_DAILY_FEATURES` | `false` | Opt in to small daily features; see [daily feature setup](daily-features.md). Skips redundant weekly paid feature runs. |
| `AI_DAILY_MAX_AGENT_CALLS` | `1` | Daily ceiling, further bounded by the master ceiling. Set 0 for daily checks with no AI. Set 3 to permit eligible daily repairs with independent QA. |
| `AI_WEEKLY_MAX_AGENT_CALLS` | `3` | Weekly ceiling, further bounded by the master ceiling. Set 0 to disable paid weekly research. |
| `AI_AGENT_TIMEOUT_MINUTES` | `5` | Per-call time limit, 1–15 minutes. |
| `AI_TRIAGE_MODEL` | unset | Optional lower-priced, Codex-compatible model available to your API project. |
| `AI_CODING_MODEL` | unset | Optional implementation model. |
| `AI_REVIEW_MODEL` | unset | Optional QA model. |
| `AI_AUTOMATION_MODEL` | unset | Fallback model for unset per-role models; otherwise the official Action default. |

The master and mode limits are combined using the smallest value. A limit of 2
never buys implementation without independent QA: it runs at most the single
analysis call. Keep `OPENAI_API_KEY` only as an Actions secret. Do not use an
expensive model for every role unless you deliberately select it.

For **daily monitoring with no OpenAI calls and weekly feature development**:
set enabled `true`, master limit `3`, daily limit `0`, weekly limit `3`, and
stage `features`. Keep dry run `true` until you review the generated plans. Set
it to `false` only to permit validated Issues and draft PRs. Security review and
passing tests remain prerequisites; a feature is not forced through to meet a
quota.

To pause all AI while retaining daily checks, keep enabled `true` and set the
master limit to `0`. To stop schedules entirely, set enabled `false`.

## Manual runs

Use **Actions → Daily AI maintenance / Weekly AI development → Run workflow**.
The new `allow_paid_ai` checkbox defaults to false. Leave it unchecked for
checks/reporting with no OpenAI requests. A paid manual run requires this
checkbox **and** enabled automation, a nonzero budget, a key and eligibility.
Paid jobs refuse execution on GitHub run attempts greater than one. Start a new
manual run rather than using **Re-run jobs**. The separate `force_ai` checkbox
explicitly permits retrying cached work; it is
not a way to bypass safety or spending controls.

## Prompt and reporting costs

Model prompts use valid bounded JSON summaries: up to 10,000 context characters,
limited open Issue/PR titles/labels, short commit information, failing-test IDs
and scanner counts. Full Issue bodies, nested repository/actor metadata and
repeated closed Issues are not pasted into every model call. Oversized task
specifications are read on demand instead of being repeated inline. The original
context remains available to deterministic deduplication/publishing.

Reports are generated without AI and include the skip reason, effective call
ceiling and deterministic test/scanner results. Actual provider token/dollar
usage is unavailable from this Action integration and remains unknown. Three
calls do not guarantee one-third the cost: models, output size and tool-driven
file reads also matter. No exact dollar cap is claimed. Provider-side budget
controls may be alerts rather than enforcement; verify the controls you use.
GitHub Actions minutes can be billable separately, especially for private repos.

## Verification scope

Offline tests cover clean-run zero calls, small/zero master and mode limits,
manual opt-in, scanner blockers, failure/cancelled-run caching, weekly quotas,
valid compact prompts, the three-call workflow topology, credential isolation and
real local pytest preflight. No paid API call was made to test these changes.
Hosted calls and actual savings must be measured after the reviewed branch is
merged and explicitly enabled; do not assume a particular dollar saving.

Review snapshot validation: **152 tests passed** (including **109 automation tests**)
on the exact budget-mode Git snapshot. Workflow YAML and job dependencies also
validated. The snapshot excludes earlier uncommitted poker-model work.
