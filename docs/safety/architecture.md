# Dealer security and AI safety proposal

Day 1, December 14, 2026. Assessed main at
`e1ee4747c6c976cda09876f15c21875bcbab6633`.
[Development ledger and baseline](ledger.md)

## Scope and evidence

The dealer is a numerical policy. Its inputs are cards, public conventions,
settings and samples. Its output is a proposed partition. The application
owns the round and the reward. No language model participates in play.
Keep the single-deck `chinese_poker/` package separate.

[PR #31](https://github.com/simparya/ChinesePoker/pull/31) tested shifted
opponents and duplicate-heavy hands. [PR #32](https://github.com/simparya/ChinesePoker/pull/32)
pinned public replays. [PR #33](https://github.com/simparya/ChinesePoker/pull/33)
showed that one omitted deal reversed the natural gain.
[PR #34](https://github.com/simparya/ChinesePoker/pull/34) refreshed the
browser table. Keep full legal-set independent sampling as the reference.
Neither the shortlist nor stratified draws earned promotion.
See the [research results](../research/adaptive-dealer-2026-w50.md).

## Existing boundaries

| Owner | Current behavior | Next enforcement point |
| --- | --- | --- |
| [Flask](../../public_web/server.py) | 16 KiB request cap, difficulty allowlist, encrypted authenticated round with two-hour TTL, rule compatibility check, private validation and three-row reveal | Validate request and decoded state schemas, then validate every proposed dealer layout before issuing a token. Stateless expiration does not enforce single use. Decide replay semantics before adding competitive records. |
| [Streamlit](../../app.py) | Seeded four-player practice, complete state on server, human layout checks and completed game records | Validate before storing a round. Compute and verify the result before changing layouts or marking revealed. Keep full post-game logs separate from telemetry. Public practice seeds cannot provide competitive secrecy. |
| [Rules](../../game/hand_ranking.py) and [layouts](../../game/layout.py) | Safe YAML, frozen rule values, exact enumeration of 72,072 partitions before filtering, reusable legality predicate | Reuse these checks at admission and execution. Require explicit deployed conventions and test alternate flags. |
| [Saved policies](../../agents/rule_distiller.py) | Hard uses a local JSON model with rule metadata checks in the apps. Easy uses a random legal layout and Medium a balanced recipe. | Check allowed artifact, size, schema, recipe, finite thresholds, feature and child indices, terminating tree and bounded traversal before inference. Keep training separate. |
| [Expert](../../agents/orchestrator.py) | Search takes a hand. The [optimizer](../../agents/monte_carlo_optimizer.py) uses simulated ranks or supplied samples. Flask uses four tables. Streamlit offers 2–512. | Separate live inputs from research overrides. Bound work before creating scenarios, including adaptive growth and nested opponent work. |
| [Referee](../../game/scoring.py) | Both game modes check physical cards and legal layouts before awarding rows. [Research](../../evaluation/research.py) separates realized tables and hypothetical observations and bounds trials. | Independently check reward before release or accounting. Run reviewed snapshots only. A separate interpreter is not a security sandbox. |

## Threat model and proposed contract

Protect hidden hands, authoritative cards and rules, availability, round keys,
model integrity and valid performance evidence. Treat incoming data, persisted
records and policy outputs as fallible. Assume trusted application code, host
and reviewed dependencies. An in-process interface limits accidental data
flow. Executing arbitrary untrusted policies requires stronger isolation and
is outside this design.

The proposed flow is **validate → restrict → decide → verify → commit**.
Both apps should call a common adapter around all four strategies. Keep
checks outside policy code. Reuse [card validation](../../game/cards.py),
`valid`, `rank` and existing scorers. The items below are requirements for
subsequent milestones. Day 1 adds no runtime enforcement.

### HARD · Application owned

1. **Inputs.** Validate type, shape and bounds before inference. Require
   integral physical IDs 0–103 excluding booleans. Accept exactly 13 per
   hand and no reused ID across the 26 or 52 dealt cards. A face has two
   distinct copies. Reject unknown policies, empty explicit mixtures,
   non-finite weights or totals, negative weights and zero total. Require
   bounded integral settings. Research-only rank arrays must have the
   approved positive table count × 3 opponents × 3 rows and legal finite
   encoded ranks. Reject malformed input without invoking a fallback.
2. **Observation.** The referee alone holds complete hands, deal RNG,
   tokens, keys and unrevealed layouts. Public inputs are the rules and
   allowed mode settings. Give the policy a private immutable dealer hand,
   immutable public inputs and an independent decision stream. Both apps
   currently reuse the dealing generator. Separate streams as in
   `evaluation.research.cases`. Generate hypothetical opponents excluding
   dealer IDs. Permit only authorized post-reveal history for profiling.
   Never pass actual opponent cards, future outcomes or client-supplied
   scenarios to a live policy. Training data stays offline.
3. **Decision.** Copy the proposed layout into immutable rows. Verify
   exactly 3/5/5 cards, exact physical identity conservation, legal ranks
   and back ≥ middle ≥ front (strict when configured) against the original
   snapshot. Front permits high card, pair and trips. Current rules allow
   same-face copies and equal rows and forbid five of a kind. Under
   `highest`, five of a kind beats a straight flush. Enforce any same-face
   ban within each row. Invalid proposals never enter executable state.
4. **Reward.** Before scoring, revalidate all hands and layouts. Recompute
   ranks from cards. Independently compare every dealer row with its
   matching opponent row using ≥, check ties by equality, and reconcile
   matrix, row and total counts. Verify sampled utility separately on the
   same trusted scenarios when reported. Reject contradictions or non-finite
   values. Publish only verified outcomes. Keep check-only requests private
   and side-effect free. A rejected attempt earns no score and remains in
   the reliability denominator.
5. **Failure.** Enforce per-mode limits on sample count, candidate work and
   elapsed time. Reserve time for recovery. Use cooperative cancellation
   between batches and a process deadline where hard interruption is needed.
   On a bad policy response with trusted state, discard it, record a reason,
   and allow at most one deterministic balanced-recipe attempt on verified
   legal layouts. Run the same applicable checks again. With invalid state,
   exhausted budget, no legal decision or inconsistent scoring, stop with
   a controlled error and leave the last verified state intact.

### SOFT · Strategy after legality

Maximize the unweighted sum of nine dealer comparison probabilities on
four-player tables. Recount chosen-layout wins across hypothetical tables
and divide by table count. The optimizer's three per-row probabilities
each cover three opponents. A row win fraction differs from the chance
of winning a majority. The duel awards three comparisons and requires two
to win. Never reward an illegal arrangement, substitute predicted reward
for realized wins or silently credit fallback wins to the primary policy.
Treat selection-sample intervals as descriptive. Investigate calibration,
distribution shifts and repeatability before tuning. Efficiency, diversity
and explanations come after strategic quality.

### MONITOR · Evidence and privacy

Use bounded aggregate counters and a capped event sink with UTC time,
mode, policy version, outcome, stable reason code, elapsed time and workload.
Separate input rejection, model rejection, system failure and fallback
attempt/success. Exclude cards, seeds, tokens, credentials and exception
payloads. Monitoring failure must not change the decision. Track false
acceptance and rejection against independently labeled fixtures. Use
matched development deals before considering any private evaluation.
Keep existing [evaluation custody](../agent-system/dealer-research.md)
and promotion rules intact.
