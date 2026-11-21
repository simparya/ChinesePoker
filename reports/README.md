# Automation reports

This directory documents report handling; scheduled runs upload generated reports
and resumable state as GitHub Actions artifacts rather than repeatedly committing
reports to the default branch. Reports must include the checked commit and run ID.

A daily report distinguishes tested files, actual commands, confirmed bugs,
suspected findings, deduplication outcomes, issue/PR publication results, failed
or unfinished tasks, retry counts, and cost/usage information when reported by
the provider. A weekly report additionally records at least three scored feature
proposals, the selected task, acceptance criteria, independent QA, and residual
risks. Missing costs, unavailable checks, and unexecuted operations stay unknown.

Do not upload raw security findings, secret material, or unredacted execution
logs into publicly readable artifacts. Public summaries contain only the count
of findings needing private review. Artifact access follows repository visibility;
"artifact" does not mean "private". Store sensitive details only through an
explicitly approved private security channel, outside ordinary report artifacts.

State and reports are not an activation signal. Consult
[operations](../docs/agent-system/operations.md) for staged rollout and recovery,
and [security](../docs/agent-system/security.md) for publication boundaries.
