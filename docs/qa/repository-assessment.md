# QA assessment and rollout

Baseline revision `9a6c13b` passed 331 pytest cases on Python 3.12, including the public HTTP flow with localhost excluded from the outbound proxy.

- The Python engine in `game/` owns physical cards, arrangement legality, ranks and scoring. `agents/` contains strategy search and evaluation. `training/` and `evaluation/` own reproducible experiments and learned strategy artifacts. `public_web/` exposes play and practice in Flask and JavaScript, while `app.py` serves the Streamlit research interface. `chinese_poker/` contains legacy models and HTTP flows.
- `config/rules.yaml`, `rules.md` and the engine specify the two-deck conventions. The inspected baseline config sets five of a kind to forbidden, and also supports a strongest-category setting. Domain tests exercise both. See [poker invariants](poker-invariants.md).
- The baseline already has Python and JavaScript tests, read-only PR governance, budgeted daily and weekly workflows, separate QA and GitHub write jobs, and exact-patch digest binding. It lacks a versioned QA protocol, branch coverage reporting, and explicit browser/runtime and scanner evidence in the candidate approval gate.
- No `AGENTS.md`, checked-in CodeRabbit configuration, or coverage configuration was present at the baseline. Past fixes visible in Git include read-only output handling, repeated-prompt spending controls, arrangement state, and Markdown block parsing. GitHub denied the PR review endpoint in this environment. The [feedback procedure](agent-network.md#coderabbit-feedback) supports supplying review excerpts and links for a verified follow-up.

## Acceptance and risks

The same deterministic checks must run in both scheduled modes and reject failed or unavailable required tools. The candidate gate must bind a new result to its patch digest and reject approval without independent review. PR validation must report named browser cases and branch coverage. Review instructions must distinguish actual independent participants from deterministic checks and keep the existing model-call budget.

The main risks are skipping browser tests when Node is absent, treating a blocked advisory scan as a clean scan, and confusing an earlier successful patch with a corrected candidate. Gate timeouts are bounded. The approval controller relies on the workflow's existing job isolation and artifact boundaries. Keep execution on non-publishing runners. Treat candidate tests and review outputs as untrusted when interpreting results.

## Metrics ledger

Store one human-verified JSON Lines record per task in the team's durable QA evidence location. Update the record when external review confirms a defect. Retain the base and final commit or digest and the supporting test/review links alongside it. Include each confirmed defect once per task. Do not record speculation, secrets or raw untrusted logs.

```json
{"task":"example-pr","correction_cycles":1,"external_review_complete":false,"test_outcomes":["passed","unavailable"],"regression_coverage_percent":null,"confirmed_defects":[{"id":"example-1","phase":"before_approval","source":"internal","severity":"P2","recurring":false}]}
```

Run `python -m automation.qa_metrics path/to/ledger.jsonl`. The summary includes pre-approval and escaped defects, post-approval CodeRabbit findings, severity, recurrence, correction cycles, executed test pass rate, and reported coverage. The pass-rate denominator excludes unavailable and skipped runs, which are counted separately. Rates with no observations are unknown. Set `external_review_complete` only after verifying all applicable external reviews. Incomplete reviews leave the escaped defect rate unknown. The ledger is manual because CodeRabbit findings and their dispositions require human verification. Keep automated gate evidence in the existing workflow reports and artifacts.

## Activation

Use the repository's existing [rollout settings](../agent-system/setup.md) and [call budgets](../agent-system/cost-saving.md). The workflow changes run on merge under existing triggers. Paid hosted reviews depend on the existing explicit configuration. In current-conversation work, use [the agent network protocol](agent-network.md) with real independent subagents. For weekly work that changes performance, retain reproducible before-and-after workloads and seed data.
