# QA quality gates

Associate every result with the final commit or the candidate patch digest and base SHA. A correction supersedes the previous candidate's evidence. Use actual run results for approval. Mark required checks that did not execute as unavailable or skipped, and block approval until they run. List genuinely irrelevant checks as not applicable with a reason.

| Gate | Required evidence |
| --- | --- |
| Requirements and scope | Acceptance criteria exercised; reviewed diff matches the authorized scope |
| Independent review | Report from a separate reviewer; confirmed defects resolved and rechecked |
| Functional regression | Focused regression tests plus the full repository suite; tested failure, boundary, and success paths |
| Domain verification | For affected poker behavior, independent expected outcomes for the [relevant invariants](poker-invariants.md) |
| Adversarial verification | Reproducible probes with inputs or seeds, and a review of the corrected diff |
| Build and static checks | Applicable compilation, formatting, and workflow checks; type checks where a supported checker is configured |
| Dependency and security checks | Actual audit outputs or documented unavailable status; new confirmed security findings block approval and route to private review |
| Coverage and performance | For critical changes, compare relevant coverage and performance with their baseline when tools are supported |
| Final approval | Exact reviewed candidate, its deterministic evidence, and the internal decision recorded together |

## Local commands

From the repository root, with Python 3.12, the declared dependencies, and Node.js available, use the following checks where applicable.

```sh
python -m pip install -r requirements.txt -r automation/security-requirements.txt
python -m pytest -q
python -m automation.qa_gate --mode daily
python -m automation.qa_gate --mode weekly
```

For a committed candidate, set `BASE_SHA` to the recorded base commit and
check the complete candidate diff.

```sh
git diff --check "$BASE_SHA" HEAD --
```

For uncommitted changes to tracked files, check both the staged patch and the
unstaged edits.

```sh
git diff --cached --check
git diff --check
```

The daily supplementary gate compiles Python sources and executes the browser tests. PR validation also reports line and branch coverage for the game, agents, automation and public web Python modules. Weekly mode also repeats deterministic domain test selections. Run the full pytest suite alongside either mode. The existing hosted preflight and candidate jobs run the full tests and scanners with the supplementary gate.

Use the repository's [governance workflow and policy](../agent-system/governance.md) for the pinned-workflow, documentation, and change-size checks. Run the [security checks](../agent-system/security-review.md) in a clean environment with the relevant dependency inputs. Record dependency-audit failures caused by unavailable advisory access separately from clean results. Use the existing simulation and evaluation commands in the [repository README](../../README.md) when performance or strategy is affected. Record versions, seed, workload, and compared measurements.

If branch coverage is supported for a changed critical module, compare against the baseline on identical test commands and aim for at least 90% where practical. Explain coverage decreases and gaps. Leave coverage and timing unknown when unmeasured. Confirm state transitions and assertions independently of any percentage.

## Severity and approval

| Severity | Examples | Approval |
| --- | --- | --- |
| P0 critical | Fundamental game failure, confirmed security impact, data corruption or broad outage | Block and route sensitive details privately |
| P1 high | Wrong score or rank, substantial regression or broken functionality | Correct and recheck before approval |
| P2 medium | Reproducible edge-case bug, incomplete validation or material error-handling defect | Correct functional defects and recheck before approval |
| P3 low | Style or documentation issue with no correctness impact | May defer with a reason and a tracking reference |

A confirmed functional defect blocks approval regardless of label. Missing mandatory evidence also blocks approval. When the five-cycle correction limit is reached, report unresolved findings and leave the candidate blocked. A draft PR may be used for human assistance when publication is appropriate and authorized. Retain confirmation of final test execution and independent review before granting internal approval.
