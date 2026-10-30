# How our Chinese Poker dealer makes a decision

## The business question

Can a short, understandable arrangement policy retain most of a more expensive
optimizer's score? Our objective is **average dealer row wins out of nine**,
not a promise to win every deal.

## The decision process in plain English

1. **Read the dealer's 13 cards.** Track each physical deck copy separately.
   The decision does not inspect the three opponents' hidden cards.
2. **List possible arrangements and reject fouls.** There are 72,072 front/middle/
   back partitions before legality filtering. Illegal candidates cannot be chosen.
3. **Expert mode asks what tends to beat opponents.** Sample possible opponent
   hands and policies, and compare every legal candidate against the SAME sampled
   tables. Count dealer-favored ties as wins. Select the layout with the highest
   estimated average number of row wins.
4. **The compact mode uses a learned shortcut.** A shallow tree counts visible
   features such as suits, pairs and high cards, then picks a deterministic card-
   allocation recipe. It does not rerun Monte Carlo for every choice. It still
   searches legal layouts to implement the chosen recipe.
5. **Measure on unseen hands.** Freeze the policy, then compare it with the
   optimizer and fixed heuristics on the same held-out tables.

This is a numerical decision procedure, not a conversational model's inner
monologue. The explanation should name the observed cards, the selected recipe,
legality constraints, and measured trade-offs. It should not invent a narrative
about hidden opponent cards or claim certainty.

## A short explanation for the current simple policy

> “I have five or more cards of one suit, so my learned tree selects the balanced
> recipe. I compare legal layouts that share strength across the three rows.
> A stronger front is not automatically better if creating it breaks a useful
> straight or flush. My choice is legal, but its outcome remains uncertain.”

The equivalent short decision table and an actual dealt example are in
[the human playbook](../rules.md). For other hands, the simple policy emphasizes
the middle unless its balanced conditions are met. More complex policies have
different thresholds, so this explanation must not be presented as their exact
logic.

## What the pilot established

Training: **96 dealer hands**. Evaluation: **24 different dealer hands**, tested
across six opponent populations. All policies faced the same tables. Confidence
intervals treat dealer hands as independent clusters, not individual rows.

| Dealer | Mean rows won / 9 | 95% confidence interval |
| --- | ---: | ---: |
| Monte Carlo optimizer | 5.750 | 5.106-6.394 |
| Simple learned rules | 5.618 | 4.941-6.295 |
| Balanced learned rules | 5.618 | 4.941-6.295 |
| Advanced learned rules | 5.563 | 4.860-6.265 |
| Fixed balanced heuristic | 5.625 | 4.952-6.298 |

Simple/full mean-score ratio: **97.7%**. This is **not a 97.7% probability of
winning**. The paired simple-policy gap was **0.132 rows**, 95% CI
**0.015-0.249**. The learned trees did not outperform the fixed balanced heuristic
in this pilot, and increasing tree size did not help.

No illegal layouts were observed in the audited tournament. All candidates are
filtered for legality before selection. The benchmark optimizer was given the generating opponent-policy mixture;
real unknown populations may behave differently. The unknown five-of-a-kind, duplicate-
face and equal-row conventions remain configurable and explicitly recorded.

## What we cannot claim yet

- A guaranteed win against hidden or unseen opponent strategies.
- A validated 60-second human decision time. The playbook's timing is a proposed
  practice protocol, not a measured result.
- That a person following simplified tips exactly reproduces the computer policy.
- That the rules are optimal, ready for competition, or robust to every rule variant.
- That sub-millisecond recipe-selection timings are total decision time: the pilot
  excludes shared legal-layout enumeration from those figures.

The exact exported policies are interpretable computational policies. The manual
playbook is a separate human-oriented approximation. Its safety fallback is legal
under its stated assumptions but performed poorly; it is not evidence of strong
human play.

## Next validation step: establish a real time/performance trade-off

1. Freeze a version of the human guide and the competition rules.
2. Give participants fresh, unseen dealer hands and a 30-, 60- or 90-second limit.
3. Record actual decision time, legal layout, late submissions and fouls. A late
   or invalid decision must remain a failure in the report, not be dropped.
4. Evaluate the submitted layouts against identical independently sampled opponent
   tables and compare them with the frozen optimizer and fixed balanced heuristic.
5. Choose a deadline and acceptable score gap BEFORE inspecting results. Report
   participant-level and hand-level variation; repeated decisions are not independent.

An agreed practical target, such as retaining 95% of optimizer mean score while
finishing within 60 seconds, would be a future acceptance criterion—not a result
we have already achieved.

## Demo commands and evidence

```sh
python -m streamlit run app.py
```

Show one committed round, explain the actual row choices, then use the paired
comparison mode to inspect alternative policies on common scenarios. Keep human
game logs separate from formal tournament evidence.

- [Human playbook](../rules.md)
- [Simple bot conditions and exact recipe](../outputs/rules/simple_rules.md)
- [Measured performance report](../outputs/results/report.md)
- [Source data](../outputs/results/tournament.csv)
- [Safety-fallback diagnostic](../outputs/results/human_fallback.csv)
