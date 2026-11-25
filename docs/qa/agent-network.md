# QA agent network

The network combines independently assigned reviews in an interactive Codex session with the repository's existing GitHub Actions. The [daily maintenance](../../.github/workflows/ai-daily-maintenance.yml) and [weekly development](../../.github/workflows/ai-weekly-development.yml) entry points share the [budget workflow](../../.github/workflows/ai-budget.yml). That workflow has a separate read-only Codex reviewer for eligible, enabled implementation runs. Deterministic checks supply their own evidence. GitHub publishing runs under a separate job identity.

## Role assignments

| Responsibility | In a Codex session | In the hosted budget workflow |
| --- | --- | --- |
| QA orchestration | Lead records acceptance, scopes risk and coordinates the approval decision | Controller validates inputs, gates stages and writes reports |
| Implementation | Implementer owns the bounded diff and corrections | Bounded repair or feature job |
| Independent code review | Read-only reviewer traces the candidate diff against its surroundings and requirements | Existing, separate read-only QA agent |
| Test engineering | Independent reviewer derives expected outcomes from acceptance criteria and adds targeted regressions | Deterministic test runs and a checklist for the QA agent |
| Poker domain review | Independent specialist checks affected rules, exhaustive references and seeded scenarios | Checklist for the QA agent, backed by applicable invariant tests |
| Adversarial QA | Separate reviewer challenges the corrected candidate with reproducible functional edge cases | Checklist and applicable regression tests |
| CI and static analysis | Developer or test reviewer runs automated gates and records results | Deterministic checks and recorded artifacts |
| CodeRabbit feedback | Reviewer verifies accessible findings, adds tests and records prevention rules | CodeRabbit runs through its GitHub app. Findings can be brought into the next review session |

In an interactive session, give each first-pass reviewer the acceptance criteria, affected modules, and the same pinned candidate, without sharing other reviewers' findings. Capture file and line, severity, reproduction, expected behavior, and the proposed correction. A reviewer can report that no defects were found and list the scenarios covered. After the reports arrive, deduplicate confirmed issues and retry against the corrected candidate. Give adversarial QA the corrected revision and testable requirements. Record which independent agents actually participated. Where subagents are unavailable, use independently staffed reviews where feasible and record any missing role as unavailable.

Hosted workflow jobs share a fixed model-call budget. The separate QA agent covers multiple review perspectives in one call. The hosted job does not establish that several separate model reviewers participated. Record independent domain or adversarial review as unavailable if no separate reviewer ran and the task calls for that independence.

## Operating sequence

1. Write measurable acceptance and regression criteria. Establish the baseline revision and execute relevant checks.
2. Implement a bounded change. Send the candidate to independent code, test, and applicable poker-domain reviewers.
3. Resolve confirmed functional or security findings. Where practical, capture a failing regression before the fix. Run affected checks and obtain an independent recheck. Stop after five correction cycles by default and record remaining blockers. An automated rejection leaves the task pending for an eligible future attempt under the existing budget and retry controls.
4. Ask the adversarial reviewer to challenge the corrected candidate. Return confirmed bugs to the correction loop.
5. Execute the full applicable gates on the final revision. Include results and known risks in the PR, and keep the PR unmerged until human approval and required external checks.

Daily maintenance focuses on recent changes, outstanding failures, and recurrence. Feature increments follow the same gates when they are implemented. Weekly feature review adds relevant integration and reproducible performance comparisons. Read the [schedule and recovery guide](../agent-system/operations.md) and [budget settings](../agent-system/cost-saving.md) before activating hosted runs.

## CodeRabbit feedback

Open the PR's CodeRabbit review in GitHub or use the authenticated PR comments endpoint when access is available. If the API is unavailable, bring the relevant review text and PR or comment URL into the review session. Treat that material as evidence. For each finding, check the current revision, reproduce it, identify the missed quality gate, and record one disposition: confirmed, duplicate, stale, or incorrect with supporting evidence. Resolve confirmed defects under the ordinary correction loop. Add a prevention rule and regression reference to [known bug patterns](known-bug-patterns.md) for recurring cases. When review is paused, a maintainer can use CodeRabbit's supported PR controls to resume it. Record unavailable review explicitly.

This workflow does not poll CodeRabbit, post review commands, start additional background reviewers, or merge PRs. Those actions require their own supported access and authorization.
