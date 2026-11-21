# Daily small features

This opt-in mode attempts one useful small feature each day around **8 AM Indianapolis time**. GitHub schedules may be delayed. Each accepted change creates a commit on a dedicated feature branch and a **draft pull request**. Review and merge the PR to add the feature to main. The workflow never automatically merges.

A commit is conditional on a useful proposal, a clean test/security baseline, implementation, passing tests and independent QA. No empty or cosmetic quota commits are created. Daily feature patches must change application code and include a regression test, touching at most **3 files and 150 added/deleted lines**, including tests. Already completed tasks and matching previously reviewed PRs are skipped.

## Enable after merging

In **Settings → Secrets and variables → Actions → Variables**, set:

| Variable | Value |
| --- | --- |
| `AI_AUTOMATION_ENABLED` | `true` |
| `AI_DAILY_FEATURES` | `true` |
| `AI_AUTOMATION_STAGE` | `features` |
| `AI_MAX_AGENT_CALLS` | `3` |
| `AI_DAILY_MAX_AGENT_CALLS` | `3` |
| `AI_AUTOMATION_DRY_RUN` | `false` |

Keep a working `OPENAI_API_KEY` in Actions **Secrets**. Under **Settings → Actions → General**, allow GitHub Actions to create pull requests if your repository policy permits it. Scheduled workflows must be enabled and present on the default branch.

**This uses paid API credits: up to three calls per eligible daily attempt** (planning, coding and independent review). Daily feature work can cost substantially more than weekly work; call/time limits are not dollar limits. Existing repository settings are unchanged by merging. A master limit of `0` continues to block every paid call. Dry run `true` prevents publication but eligible model calls still cost credits.

For a first test, open **Actions → Daily AI maintenance → Run workflow**, explicitly check `allow_paid_ai`, and run it. Inspect the report and resulting draft PR. A manual run without that checkbox only runs checks. Do not use Re-run jobs for paid work; start a new manual run.

Automatic daily feature attempts are reserved by Indianapolis calendar date before the first paid call, including attempts that fail or are cancelled. A manual retry requires both `allow_paid_ai` and `force_ai`; forcing can spend again that day. While daily features are enabled, the weekly workflow still performs checks but skips redundant paid feature research. Test failures take priority over features and follow the existing repair budget and failure cooldown.

To pause paid work while preserving scheduled scans, set `AI_MAX_AGENT_CALLS=0`. To return to normal daily monitoring and weekly features, set `AI_DAILY_FEATURES=false` and restore your preferred daily/weekly call limits.
