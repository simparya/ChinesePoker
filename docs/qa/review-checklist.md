# Review and PR checklist

- [ ] Base revision, candidate revision or patch digest, scope and acceptance criteria are recorded.
- [ ] Baseline was executed and any pre-existing failures are identified.
- [ ] Independent code review inspected the diff and surrounding behavior. Findings include severity, location, reproduction, expected behavior, and corrective direction.
- [ ] Independent test engineering derived assertions from requirements and checked boundaries, invalid inputs, and state changes where applicable.
- [ ] Applicable game and strategy changes were reviewed against the documented configuration with independently derived outcomes.
- [ ] Confirmed defects have regression evidence and an independent recheck. Deferred findings have a reason and tracking reference.
- [ ] The corrected candidate received adversarial verification with reproducible evidence.
- [ ] Applicable tests, build, static, security, and policy checks were executed on the final candidate. Coverage or performance gaps are documented where relevant.
- [ ] PR describes what changed, acceptance and regression risks, corrected defects, actual gate results, and outstanding limitations.
- [ ] CodeRabbit feedback was verified where accessible, confirmed recurrence was recorded, and required external checks and human approval were obtained before merging.

## Finding record

Record a stable ID, stage and severity plus a link to the originating PR or run. Include affected file and line, exact reproduction or seed, expected and actual behavior, root cause, disposition, regression reference, and evidence from the final rerun. Confirm whether the defect was found before internal approval or escaped to external review. Keep raw security details in a private channel.

## Metrics

Collect metrics only from comparable, observed cohorts of changes. Count each confirmed defect once. Record findings by severity, correction cycles, test pass and missing counts, measured coverage, repeated patterns, and the discovery stage. For matched changes, divide confirmed defects discovered after internal approval by all confirmed defects discovered before and after approval to measure escaped defect rate. If there are no confirmed defects, or the review observations are incomplete, report the rate as unavailable. Test pass rate uses actual executions and names incomplete required gates separately. Do not infer successful external review from an empty result when access was unavailable.

Use `python -m automation.qa_metrics path/to/ledger.jsonl` to summarize a local evidence ledger. Record inaccessible reviews and unmeasured observations as unknown rather than entering zero defects or complete execution.
