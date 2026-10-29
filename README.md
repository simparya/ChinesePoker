# Chinese Poker: symmetric machine learning baseline

Python 3.12+, standard library only. No services, API keys or dependencies required.

```sh
cd /workspace/ChinesePoker
python -m unittest discover -s tests -v
python -m chinese_poker.run --train 1000 --matches 200 --candidates 64 --seed 20261029
```

This regenerates the checked-in CSVs and model. Use `--output /tmp/poker-run`
for experiments without overwriting them. Use the existing isolated checkout; no worktree needed.

## Current competition scoring

Four players receive disjoint 13-card hands from one shuffled 52-card deck.
Back (5) >= middle (5) >= front (3) is mandatory. Standard high-poker ranks and
kickers apply, with ace-low straights. Suits do not break ties. Front recognizes
only high card, pair and trips. Missing kickers are padded with zeros when comparing
front with middle. No royalties, scoop bonuses or special 13-card hands.

Each row ranks all four players: +3, +1, -1, -3 from strongest to weakest.
Following the supplied tie rule, **every tied player gets +1**, even for a tie
at the bottom. Ties consume occupied positions: a two-way first-place tie gives
+1,+1,-1,-3. These row scores need not sum to zero.

The three row scores are summed before ranking final results. Net reward units
are +2,+1,-1,-2: fourth pays first 2 units; third pays second 1 unit.
Final-score ties average the occupied payout slots (a provisional settlement
convention because final payout ties were not specified). This keeps money zero-sum.
Rewards are simulated units; there is no real-money integration.

A foul receives **-6 once as its total deal score**, with zero row scores;
it is excluded from row competition by ranking below all legal hands. Remaining
legal players receive the strongest available positions. A -6 total can outrank
a legal -9: fouls are not automatically disqualified under this interpretation.
Confirm these foul details against the official rules before competition deployment.

## Model and strategy scope

Categorical naive Bayes learns placements from 1,000 randomly sampled legal
arrangements. Features are card rank, suit, same-rank count and same-suit count.
At inference it selects the highest learned likelihood among 64 random legal
candidates. All four bots use the **same trained model and candidate budget**,
with independent random streams. Each sees only its own cards.

This is symmetric evaluation, not reward-trained self-play. Training remains the
requested initial baseline without expert strategy. No claim is made that it optimizes
final payout. The scorer and exports now support later reward-based improvements.
Legality is enforced before action selection, so fouls are prevented rather than
learned through penalties. Exhausting sampling raises an error rather than submitting
a foul. Random references are not optimal ground truth.

Front trips are not forced: they require middle and back to be at least as strong,
and higher opponent trips can still beat them. Judge this choice by final payout,
not front-row score alone. `failure_groups.csv` groups all three row categories
and sorts them by average final reward; check sample counts before drawing conclusions.

## Outputs

| File | Contents |
| --- | --- |
| `data/training.csv` | Training 13-card hands and legal 5-5-3 labels |
| `data/test.csv` | 800 player-deals: reference/prediction, scores, reward, legality and accuracy |
| `data/matchups.csv` | 800 player-deals with all four players' exact hands and arrangements |
| `data/summary.csv` | Per-seat first-place rates, mean score/reward, foul rate and accuracy |
| `data/worst_matchups.csv` | 30 worst player-deals sorted by final reward, then total score |
| `data/failure_groups.csv` | Combination categories with sample count and final-result metrics |
| `artifacts/model.json` | Learned counts; load via `PlacementModel.load(path)` |
| `artifacts/run.json` | Seed, parameters, scoring version and legal-prediction count |

`first_place_rate_including_ties` counts tied winners; rates can sum above 100%.
`sole_first_place_rate` counts outright wins only. `mean_reward_units` is the
primary final-outcome metric. Scores within a deal are correlated; 800 player-deals
are not 800 independent games. Per-deal results are observations, not estimated
win probabilities for repeated plays of that hand.

Exact reference accuracy means all three rows match the random legal label.
Card-slot accuracy is the fraction of 13 cards assigned to the same row as that
label. Neither measures optimal-play accuracy. No exact training hand appears in
the test set. Use new held-out seeds when tuning future policies.

Tests cover categories, kickers, front restrictions, legality, scoring, tie cases,
foul penalties, conservation of payout units and model inference. The old pairwise
`score` helper remains for compatibility but is not used by the competition runner.

## Browser playtesting with friends

```sh
python -m chinese_poker.web --host 0.0.0.0 --port 8000
```

The website now opens a dedicated **you vs. trained bot** test. Each receives 13
cards; the other 26 cards are unused. Arrange your cards and compare. Each row
scores +1 for a win, 0 for a tie, -1 for a loss; the highest total wins. This
head-to-head test has no monetary payout and does not alter four-player training
or competition evaluation.

After revealing the bot, change your arrangement and compare again against its
fixed combination. This is an intentional diagnostic tool, not blind competitive
play. Download each comparison JSON before changing it if you want to retain it.
See [playtesting instructions](docs/PLAYTESTING.md). The model is not retrained by
browser play, and the site is not deployed by a GitHub push.
