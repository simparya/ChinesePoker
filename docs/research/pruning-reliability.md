# Shortlist challenger handoff

The [experimental dealer](../../agents/research_candidate.py) starts with the
96-candidate diversity shortlist. It scores the full legal set once on the same
hypothetical scenarios when the shortlist leaders are within one sampled row
win. The referee compares this entry point with the champion's full legal-set
search using the same scenario budget, dealer hands and realized opponents.

The fallback can miss a stronger layout when the shortlist has a clear leader.
It can also spend extra time rechecking a tie between equally good layouts.
A gain on hypothetical tables can lose rows against realized opponents.
Wednesday's development run rechecked 16 of 18 deals and recovered two sampled
omissions. Thursday's 24-deal configured-rule run averaged −0.069 realized
rows versus the unguarded shortlist, with a descriptive 95% interval from
−0.171 to +0.032. Both runs used development seed 9182. They answer different
comparison questions, and some deals are shared.

## Freeze the experiment before scoring

From a clean committed referee checkout on Linux or macOS, obtain the full
champion and challenger SHAs. Choose an independent seed privately and set
`CHAMPION_SHA`, `CHALLENGER_SHA`, and `RESEARCH_WEEK` (ISO year and week)
in the local shell. Write the seed as a decimal integer in a private file and
set `HELDOUT_SEED_FILE` to that file's path. Keep both files in private,
durable review storage and use a fresh output path. Register the candidate
before generating or scoring any held-out tables.

```sh
python -m evaluation.research_registration --champion "$CHAMPION_SHA" --challenger "$CHALLENGER_SHA" --research-week "$RESEARCH_WEEK" --seed-file "$HELDOUT_SEED_FILE" --deals 40 --budget 16 --output registration.json
```

The registration records the referee commit and dependency versions, the
champion's archived rules, and the referee's opponent populations and mixture.
The command checks the revisions and archives without executing policy code or
generating tables. The seed stays out of the registration command's arguments.
The command rejects built-in development seeds and publishes the completed JSON
with owner-only permissions on POSIX. Use a destination that supports hard
links and directory synchronization. The command syncs the record and its
parent directory before reporting success. On macOS it requires
`F_FULLFSYNC` support on both. Linux uses `fsync`.

If acknowledgment is interrupted before scoring, retry the same command with
the original inputs and destination. It verifies an exact match against any
existing private record and preserves the original. A different, incomplete,
or unsafe destination requires manual recovery. A match verifies the contents.
Keep independent evidence of when the original registration was recorded.
If the registration is missing after scoring, use a trusted pre-scoring copy.
Creating a new record afterward cannot establish preregistration.

The example registers 40 independent deals and 16 shared scenarios per decision.
The defaults require a mean gain of 0.10 row wins per deal, a positive 95%
paired lower bound, and zero illegal layouts. Each population's lower bound
must be at least −0.25 rows, and the lower-tail score must match or exceed the
champion's. Challenger p95 latency must fit both 1.25 times the champion's and
an absolute two seconds. Review these thresholds with the evaluator before
using the final seed. Run `python -m evaluation.research_registration --help`
to see the available overrides.

## Run and review the registered design

Use the same referee revision and dependency environment. Give the benchmark
the private registration file and a fresh output path.

```sh
python -m evaluation.research --registration registration.json --output final-report.json
```

The benchmark reads the frozen design from that record and checks the
revisions, champion rules, opponent design, and dependency environment before
generating deals. If the record includes a scenario manifest, the benchmark
also checks it before scoring. The seed stays out of process arguments.
Before generating deals, the registered command also checks that the report
directory supports hard links and synchronization. It holds an exclusive lock
for the report name through publication. A competing registered run stops
before scoring and can choose another output. The private lock file uses the
report basename inside a `.dealer-report-locks` directory alongside the
report. The process releases its lock when it exits. Preserve the lock file
while any process could still be using that path.

The command syncs a private run marker at
`~/.chinesepoker-dealer-runs/` before generating deals. The marker is keyed
by the frozen seed and records the research week and intended report path.
It remains after success or interruption. In the same evaluator account,
restoring the registration to a different path or changing its week still
uses the same marker. Keep this directory private and durable, and preserve
it when moving evaluation to a new account or host. Reconcile any missing
state before running a restored registration.

If the completed report was linked but its durability could not be confirmed,
keep the original report at its existing path. Verify its registered settings
and sync it in place with:

```sh
python -m evaluation.research --registration registration.json --output final-report.json --recover-report
```

Recovery uses the existing file and generates no new deals. A successful
recovery checks the required metrics and applicable version 2 checksums, the registered
design matches, and file and directory sync completed. Use independent review
to establish provenance. If the report is missing, incomplete, or mismatched,
preserve the run marker and consult the evaluator's durable copies. Reconcile
the interrupted run with independent review. When review confirms that the
process stopped before generating any held-out tables, archive the marker and
the evidence before retrying. Otherwise, record the sample as used and retain
the champion until a separately registered evaluation.

Submit the report and registration to the [advisory promotion gate](../agent-system/dealer-research.md#advisory-promotion)
with independent QA evidence. Inconclusive or negative results retain the
champion. Treat the reported confidence interval as one comparison across
deals. An individual row or opponent matchup is part of a deal.
