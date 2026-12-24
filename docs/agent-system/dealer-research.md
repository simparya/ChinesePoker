# Dealer research cycle

Dealer research adds an opt-in use for the existing budget workflow. The numerical agents choose arrangements. Codex engineering roles propose or implement changes to the research code and review those changes in a separate job. The champion is the four-player, full legal-set Monte Carlo policy in [agents/orchestrator.py](../../agents/orchestrator.py). Experimental changes use a dedicated entrypoint and stay outside production imports until a maintainer explicitly reviews a promotion.

## Audit and first objective

The engine uses 104 physical cards, 13 per player and rows of 3, 5 and 5. The dealer competes with three opponents for nine comparisons. A row tie counts for the dealer, and there is no overall tie under this odd-numbered objective. The primary measure is mean comparisons won out of nine. The fraction of games with at least five wins, row-specific wins, lower-tail performance, duplicate-heavy results, population effects, latency and memory are separate measures. The provisional competition configuration is the source of rule settings. [Rules file](../../config/rules.yaml) · [Poker QA invariants](../qa/poker-invariants.md)

The exhaustive searcher generates legal layouts. The optimizer evaluates expected row wins on sampled opponent ranks using empirical cumulative distributions. The tradeoff evaluator optionally constructs a diverse shortlist. The simulator samples physical opponent cards without replacement from the deck remaining after excluding the dealer's cards. The profiler learns from revealed strength summaries. The rule distiller and training code produce lightweight policies that the paired tournament compares with the Monte Carlo incumbent. [Strategy pipeline](../../README.md) · [Existing benchmark experiments](../../evaluation/experiments.py)

The historic optimization pilot saw no same-sample pruning regret on four independent dealer hands. Making a shortlist took about 67–71 ms in the decision measurement, compared with 2.6–3.2 ms for the full method, excluding scenario simulation and shared enumeration. This justifies investigating overhead and downside on more deals. Four hands cannot establish equal playing strength, and the historic timing is machine-specific. [Pilot evidence](../../outputs/results/optimization_summary.csv) · [Milestone limitations](../MILESTONES.md)

The first objective is **measure and reduce shortlist overhead and regret**. It ranks ahead of sample-allocation and opponent-shift diagnostics using the committed scores for impact (35%), evidence (25%), feasibility (15%), reliability (15%) and efficiency (10%). Scores prioritize work rather than predict improvements. Record sampled regret separately from realized row outcomes. An inconclusive or negative result keeps the champion. [Research proposal catalog](../../config/dealer_research.json)

## Operating schedule

Both entrypoints use Indianapolis local time, including daylight saving time, and the existing shared concurrency group. The existing weekly window is Sunday at 10 a.m. and the daily window is 8 a.m. GitHub Actions can delay schedules. Sunday planning opens a durable parent record with the selected objective, pinned champion commit, integration branch and ordered deliverables. A daily draft uses the current integration tip after the preceding changes are human-merged. GitHub Issues and pull requests record what already exists. Review and retry blockers stop dependent tasks. Missed tasks can resume when the scheduler, budget and review state allow.

Keep `AI_RESEARCH_MODE=false` until a maintainer verifies the hosted isolation
and recovery prerequisites in [#47](https://github.com/simparya/ChinesePoker/issues/47).
A due dry run takes the same research preflight path. Only the shallow,
pinned default checkout is available during dependency setup and audit.
The runner then fetches the frozen experiment separately. Baseline and tip
execute in separate containers with networking disabled, the prepared
environment mounted read-only and no dependency installs. A changed runtime
requirements file blocks preflight. The baseline supplies the test count.
The tip can veto admission. Both revisions must match the controller's pins.
This boundary covers preflight only. Continue to restrict subsequent jobs
to reviewed code and keep private holdouts off hosted automation.

Draft runs install the pinned development tools and check the frozen code with mypy before reserving calls. Draft QA repeats mypy on the reconstructed patch. If the frozen baseline is incompatible, use a compatible champion in the next plan and leave the current branch unchanged. A ready Saturday evaluation runs the tests and security checks without installing the draft development tools or running mypy.

| Local day | Initial objective | Acceptance evidence |
| --- | --- | --- |
| Sunday | Freeze the champion and plan five increments | Verified plan marker and reference commit |
| Monday | Identify which kinds of deals drive shortlist overhead | Candidate counts, timings and sampled regret by legal layout count and duplicate faces |
| Tuesday | Measure and reduce the remaining directional ranking cost | Same ordered shortlist, including ties at the ranking cutoff |
| Wednesday | Measure how often the fallback pays off | Paired examples of improvement, unnecessary rechecks and any missed omissions |
| Thursday | Check whether downside patterns recur on fresh development seeds | Population and duplicate-group results by seed, including adverse examples |
| Friday | Verify the frozen challenger handoff | Preregistration smoke, pinned evaluation commands and known failure modes |
| Saturday | Run a paired evaluation of the integrated candidate | Exact revision smoke report and an experimental integration draft for independent review |

The coordinator's planning, prioritization and recovery checks are deterministic. The existing coding agent receives one narrow strategic task, and the existing independent reviewer owns algorithm, poker-domain and adversarial checks. The separate local benchmark measures both policies and the promotion reviewer applies a predeclared statistical gate. The scoped publisher records the approved patch and opens a draft. The parent issue keeps the plan across runner terminations. The weekly branch and PR merges are the durable evidence of implementation progress. The parent lists all daily subtasks. Individual child issues open when their tasks become eligible, within the existing issue creation cap. The existing Actions state artifacts cache retries and planning reservations. Retain them across the budget window and inspect the run records if budget history cannot be recovered. These are distinct responsibilities. Hosted research does not launch a separate paid process for each specialist. [Existing QA protocol](../qa/agent-network.md)

The [experimental entry point](../../agents/research_candidate.py) uses the existing shortlist anchors and evaluates diversity distances over three contiguous row vectors. The development timing includes candidate selection and scoring. A human integrates daily work into the weekly branch and reviews any integration PR into `main`. Research history, tests and negative results can land while the incumbent remains active.

Run the [shortlist diagnostic](../../evaluation/research_experiments.py) using a development seed and a new output path.

```sh
python -m evaluation.research_experiments --deals 8 --budget 8 --seed 9182 \
  --output /tmp/shortlist-diagnostic.json
```

For each deal, sampled regret is full minus shortlist expected row wins on the shared hypothetical scenarios. Realized deltas are shortlist minus full against each actual opponent population. The report also tracks partition differences, candidate counts and optimizer timings. The timings exclude shared layout enumeration and scenario generation.

Add `--shortlist-sizes 16 32 64 96` to compare several limits on the same deals.
The sweep evaluates full search once per deal. Read `summary.by_shortlist_size`
for each limit’s mean candidate count, optimizer time, sampled regret and
realized delta by population. The actual candidate count can be below the
requested limit when legal layouts share the same row strengths.

Add `--fallback` to try the guard in the development diagnostic. The
archived experimental entry point uses it by default. When the best two
shortlisted layouts are within one row win across the entire hypothetical
sample, the guard scores the full legal set once on that same sample. It
also rechecks a single shortlisted choice if there are unscored layouts.
A perfect sampled score needs no recheck. The report's candidate count then describes the full set of distinct
layouts scored. The heuristic can miss omissions when the shortlist has a
clear lead. Evaluate the cost and realized scores before considering it for
promotion.

Use `--downside` to compare the fallback and the unguarded shortlist in
one run. Deltas are fallback minus unguarded realized row wins. The report
shows separate results by population, row, and duplicate-face group,
including its worst and best deal-population examples. A duplicate-heavy
hand has at least two extra physical copies of faces. Pooled results average
the populations within each deal before summarizing, and `n` counts deals.
The development intervals are descriptive. Empty groups have no estimate,
and a one-deal group has no interval.

## Benchmark and reporting

From a clean committed referee checkout containing the benchmark, fetch the exact revisions. Use a new output path. A baseline comparison can use the same audited revision for both sides and compare `full` with `pruned`. That comparison changes only the strategy option. For a weekly proposal, use the pinned champion and the merged experimental candidate as distinct revisions.

```sh
python -m evaluation.research \
  --champion "$CHAMPION_SHA" --challenger "$CHALLENGER_SHA" \
  --challenger-method pruned --purpose smoke --deals 3 --budget 4 \
  --seed 82001 --max-seconds 180 --output /tmp/paired-smoke.json
```

The referee records the rules, dependency versions, revisions, population names, timing, memory, seed and manifest digest. Each decision process receives the dealer hand and shared hypothetical ranks. The actual opponent cards and layouts stay with the referee until scoring. Run the benchmark with reviewed policies. The worker subprocess shares the runner’s OS identity. A hostile policy could inspect the runner and compromise held-out secrecy. Use a separate OS sandbox for code outside that trust boundary. The same physical table and opponent layouts score both decisions. Legal layouts and card conservation are mandatory. The confidence interval uses one paired observation per independent deal after averaging that deal's population results. Repeated opponents and row outcomes do not increase the independent sample size.

The static frozen pool contains a reference mix of random, greedy and balanced opponents, a row-focused mix and a Monte Carlo population. The separate adaptation benchmark handles chronological revealed-strength updates. Analyze that experiment by independent sequence when estimating uncertainty. A static matchup cannot establish the value of online adaptation. Keep an evolving development pool for diagnostics. Freeze final opponent pools and seeds before the held-out run, and separate any learner's training data from that final evaluation.

The built-in benchmark defaults to three independent deals and four scenarios per decision, with a 180-second time cap. It enforces maximums of 64 deals, 24 scenarios per decision and 900 seconds. Set `AI_RESEARCH_SMOKE_DEALS`, `AI_RESEARCH_SMOKE_BUDGET` and `AI_RESEARCH_SMOKE_SECONDS` to configure the hosted trial within those bounds. The integration PR records the report design and metrics for durable review. Smoke runs are engineering validation. Measure playing strength with an independently preregistered held-out design and a fresh seed. Commits align exact inputs for reproducibility, but timings and peak memory can vary with the runner.

## Tracking and replay

New paired benchmarks and registrations use version 2. Keep a fresh output
path for each run, including losses and inconclusive results. Preserve the
original file alongside the original registration and QA record in private
storage. Never publish held-out seeds, reports or registration files.

| Field | What to compare |
| --- | --- |
| `experiment_id` | SHA-256 of the design including purpose, revisions, environment, methods, budgets, seed, rules and opponent design. Held-out runs also bind the research week and promotion thresholds. |
| `rules_sha256` | Digest of the effective champion rule settings. Whitespace in YAML has no effect. |
| `manifest_sha256` | Realized tables and hypothetical observations with the scenario design. Matched policy comparisons can share this digest. |
| `report_sha256` | All report fields except this checksum, including timings and results. Expect this to differ across reruns. |

The [identity helpers](../../automation/research_identity.py) use sorted,
compact JSON. Checksums detect accidental edits. They cannot prove authorship
or when the registration was made. Retain independent copies. To verify a
saved smoke file without launching a trial, run the following from the referee
checkout, substituting the report path.

```sh
python -c "import json, sys; from automation.research_identity import verify_artifact; verify_artifact(json.load(open(sys.argv[1])))" /tmp/paired-smoke.json
```

For a smoke replay, check out the exact clean referee revision and match the
reported Python and dependency versions. Use the recorded `command_template`
with a new destination. Compare experiment and scenario IDs, paired means
and per-population results. Timing and memory can vary. The template for
private trials omits the seed and paths. Never replay a consumed holdout.
Register `--max-seconds` up front (default 180, maximum 900). An override
must agree with that value. The CLI requires `--registration` for held-out
scoring. Existing version 1 records retain their original validation rules
and lack the new checksums. Keep their original referee revision for replay
of administrative checks.

## Advisory promotion

The referee scores every registered population on every deal. The overall paired
mean must therefore equal the arithmetic mean of the population means. It must also
equal the challenger’s mean rows won minus the champion’s. Both
policy records must include `mean_rows_won`. Both
report recovery and promotion review allow an absolute difference of at most
1e-12 rows for floating-point rounding. Keep full precision in the report.
Confidence bounds come from the paired observations across deals and are
checked separately. A conflicting mean blocks recovery and human review.
Submitting that completed evaluation to the advisory gate still consumes its
holdout identity.

Before scoring final held-out data, freeze the champion and challenger SHAs, rules, seed, sample size, budget, populations and decision thresholds. Keep the registration in a durable record and keep the final seed unavailable to development. Set an independent minimum of at least 30 deals and consider whether the supported maximum yields adequate precision for the effect of interest. Record one designated final experiment per research week and keep its identities in the durable ledger, including negative or inconclusive results. Design candidate selection, development tuning and repeated comparisons before the final run. More than one formal promotion comparison requires an independently reviewed multiplicity plan.

Use the [pruning challenger handoff](../research/pruning-reliability.md) to
create the registration on the pinned referee before evaluating any held-out
tables. The registration command reads the champion's archived rules and the
referee's environment and opponent design. The independent evaluator supplies
the fresh seed and reviews the thresholds before saving the record privately.

Run the benchmark with `--registration registration.json` to verify and use
the frozen settings before scoring. Independent QA supplies a JSON record with `challenger_sha`, `independent_review`, `checks_passed` and `no_hidden_information`. Preserve supporting review and test records separately. Run:

```sh
python -m automation.research_promotion --report final-report.json \
  --registration registration.json --qa independent-qa.json --state /durable/qa/research-ledger.json
```

Use `--new-state` only to initialize a new authorized ledger. The local ledger requires durable storage and backup independent of a runner or ephemeral artifact. Coordinate one trusted ledger per project. The advisory CLI verifies the registered fields and records against that ledger. It cannot establish registration time or coordinate separate copies. A registered run consumes its holdout identity even if it fails the statistical gate. An eligible result means positive paired evidence, passed review and guardrails, and readiness for human consideration. It does not change Git refs, application settings or the live policy. If a separately approved production promotion regresses, review and revert that promotion commit to restore the previous pinned champion.

## Activation and resource limits

Review the research and governance changes before enabling scheduling. Use the existing rollout and budget settings. A scheduling or dispatch failure, an open daily PR, unavailable provider access or an exhausted budget can leave a day without a commit. Keep required status checks and merge review in repository branch rules. [Setup](setup.md) · [Existing call controls](cost-saving.md) · [Branch governance](governance.md)

1. In **Settings → Secrets and variables → Actions → Variables**, set `AI_RESEARCH_MODE=true`, `AI_AUTOMATION_ENABLED=true` and `AI_AUTOMATION_STAGE=features`. Keep `AI_AUTOMATION_DRY_RUN=true` and the research cost limits at zero during setup. Research defaults to off.
2. Use **Actions → Weekly AI development → Run workflow** and leave the paid-AI checkbox clear. Review the `ai-research-plan` artifact and baseline checks. Verify the champion SHA, task scopes, integration branch and existing issue status before activating publishing.
3. To allow live planning and drafts at the existing scheduled windows, set `AI_AUTOMATION_DRY_RUN=false`. Hosted implementation also needs the existing `OPENAI_API_KEY` secret, at least two allowed calls in both `AI_MAX_AGENT_CALLS` and `AI_DAILY_MAX_AGENT_CALLS`, and positive research limits listed below. An eligible manual run requires the existing explicit paid opt-in. The same opt-in permits live manual plan or integration publication even though those stages use no model call.
4. Verify that the repository allows the workflow's scoped token to create Issues and draft PRs, and can create the dedicated research refs. Retain human merge review on the weekly branch and `main`. Check the first live run's branch, issue, PR and test records. Repository or organization policy may require a human to authorize checks for PRs opened by the workflow token.

| Research variable | Reservation behavior |
| --- | --- |
| `AI_RESEARCH_WEEKLY_CALLS` | Weekly Codex call allowance. A full five-task week would reserve at least ten calls. |
| `AI_RESEARCH_CALL_CENTS` | Positive estimated cents per hosted call, selected according to the configured model and observed usage. |
| `AI_RESEARCH_MAX_DAILY_CENTS` | Daily estimated spend allowance. Must cover two estimated calls for any implementation. |
| `AI_RESEARCH_MAX_WEEKLY_CENTS` | Weekly estimated spend allowance. All planned reservations count, including failures. |

Planning, evaluation and reporting use deterministic Python. An eligible research task reserves two calls for coding and independent review. Positive dollar estimates are required before eligibility, and each variable defaults to zero. The recorded cents are reservation estimates. Actual spend depends on the model, token usage and provider billing, and the current action does not expose a guaranteed dollar cap. Apply provider-side controls before paid activation. GitHub Actions minutes can carry separate charges. Dry run controls publication. To ensure zero paid calls, keep the research limits or the master cap at zero.

If PR publication fails after creating a branch, rerun only the failed publication jobs on the original workflow run to reuse its approved artifact. The publisher checks that the branch contains the exact approved files on the same parent commit. New daily runs pause when they see the unpublished branch. If the artifact has expired or the ref has changed, a maintainer must review and recover the original patch and branch before resuming. Resolve the blocker while keeping the frozen champion and holdout intact. Keep incomplete objectives visible instead of relaunching duplicate Issues or advancing dependent tasks. The current catalog contains three evidence-backed objectives. Planning reports that the backlog is exhausted when they are all consumed. Add proposals grounded in reviewed weekly reports as new evidence accumulates.


## Recover a research reservation

If the report job displays **Ledger recovery required**, pause automation.
Do not rerun paid jobs. Retrieve the original `ai-budget-reservation` from
that workflow run into `.controller/`. Extract the matching `ai-approved`
into a separate `.ai-run/` and any `ai-pr-results` and `ai-issue-results`
into `.publications/`. Work from a fresh private directory using the trusted
controller checkout. Check run IDs, repository, revision and artifact sources.
Preserve originals. Use the same input copies on every recovery attempt.

```sh
python -m automation.research_recovery --reservation .controller/state.json --run-dir .ai-run --results .publications
```

The command writes a local `.ai-run/state.json` from the original reservation.
It makes no model calls and creates no drafts. Compare charges, attempt count,
start time, task ID and published PR numbers with the trusted records before
restoring any state. A definite type error and an unavailable mypy installation
have separate refusal reasons. Keep both `qa-tests.json` and `qa-rejection.json`.
An interrupted check can leave a running attempt. Missing artifacts, older
reservations without an attempt marker, mismatched outcomes and partial
publication require manual reconciliation. Keep automation paused until a
maintainer resolves them using the [operations guide](operations.md).

### Adopt the recovered ledger

The `report-attempt` file in `ai-state` identifies the run and attempt that
published the research ledger. An interrupted rerun leaves an original
first-attempt checkpoint usable. A replacement from a rerun still requires
verification, as does an older archive without this file after a rerun.

A fresh run blocks paid work and checkpoint uploads if the newest trusted
checkpoint is an unreconciled research reservation. For a recoverable download
failure, keep paid work paused and use the following procedure.

1. Confirm this is still the latest reservation and the original receipts
   are available in Actions. Rerun only the original run's `report` job.
   It reconstructs `ai-state` from the same artifacts without model calls.
2. Compare its printed ledger SHA-256 with the verified offline replay above.
   Set the repository variable `AI_RESEARCH_RECOVERY` to
   `<original-run-id>:<offline-ledger-sha256>`. Use the printed canonical
   digest. File formatting can change the raw file hash.
3. Dispatch a fresh dry run without paid consent. Restore checks the run ID
   and digest of the actual downloaded research ledger from a rerun.
   Verify that the restore warning is gone and that the new checkpoint retains
   the reviewed task outcome, charges and publication records. Clear the
   variable after this checkpoint is saved, then resume normal scheduling.

If artifacts are unavailable, the rerun fails, or the digest differs, keep
paid work paused. A local file alone cannot replace an Actions checkpoint.
