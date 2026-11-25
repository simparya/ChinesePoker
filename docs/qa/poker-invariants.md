# Poker invariants for review

The primary inputs are the repository's [rules](../../rules.md), [rule configuration](../../config/rules.yaml), and executable behavior. The deployed rule file on the referenced main baseline has provisional settings. Five of a kind is forbidden under those defaults and ranks above straight flush under the explicit `highest` configuration. Always verify the selected configuration and stored model metadata before changing a ranking expectation.

| Area | Invariants to check |
| --- | --- |
| Physical cards | IDs 0–103 form two complete decks with two copies per face. A physical ID may appear at most once across all hands in a deal. Copy A and Copy B remain distinct physical cards under both duplicate-face conventions. |
| Layouts | Use exactly the original 13 cards. Front, Middle and Back take 3, 5 and 5 cards. Enforce `back ≥ middle ≥ front` or strict ordering according to the rule flag. Invalid or fouled layouts are rejected before scoring. |
| Ranking | The front supports high card, pair, and trips. Mid/back support the configured five-card categories. A wheel is ace-low. Kicker comparison uses zero padding across row sizes, and equal rank plus kickers remain tied across suits and deck copies. |
| Optional rules | Verify both five-of-a-kind conventions and both same-face conventions. A same-face ban is scoped to each row. Equal-row legality controls layout validation, while dealer tie advantage controls scoring. |
| Four-player scoring | The two-deck research path evaluates one dealer against three opponents for nine row comparisons. Each tie is a dealer win. Total wins must agree with the row totals and comparison matrix. |
| Public head-to-head scoring | `public_web` deals 26 distinct physical cards and scores three comparisons with the same dealer tie rule. Validation requests expose the player's available information and do not reveal the dealer. |
| Strategy | Assert that every selected layout is legal, and exclude known physical IDs from sampled opponents. Pass only observable information to policy decisions. Use deterministic seeds where evaluation expects reproducibility. |
| Search | A 13-card deal admits `C(13, 3) × C(10, 5) = 72,072` row partitions before filtering. For tractable cases, compare optimized decisions with independently derived or exhaustive outcomes on the same scenarios. |
| Experimental results | Record seeds, parameters, rule flags and sampled units. Do not use hidden evaluation hands as policy inputs. A score ratio is separate from a probability of winning. |

Existing checks include [two-deck engine tests](../../tests/test_two_deck_engine.py), [optimization tests](../../tests/test_optimization_system.py), [public interface tests](../../tests/test_public_web.py) and [layout feedback tests](../../tests/test_layout_feedback.py). The separate legacy `chinese_poker/` package uses its own single-deck and scoring conventions. Use that behavior only for the legacy interface and explicitly matching compatibility tests.
