"""Run with python -m chinese_poker.run. Uses Python standard library only."""
import argparse
import csv
import json
from pathlib import Path
import random
from .game import DECK, CATEGORIES, random_legal, rank, score_table, valid
from .model import PlacementModel


def write(path, records):
    records = list(records)
    if not records:
        raise ValueError('Refusing empty report')
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(records)


def describe(prefix, hand, rows):
    result = {prefix + 'hand': ' '.join(sorted(hand))}
    for name, row in zip(('back', 'middle', 'front'), rows):
        result[prefix + name] = ' '.join(row)
        result[prefix + name + '_category'] = CATEGORIES[rank(row)[0]]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train', type=int, default=1000)
    parser.add_argument('--matches', type=int, default=200)
    parser.add_argument('--candidates', type=int, default=64)
    parser.add_argument('--seed', type=int, default=20261029)
    parser.add_argument('--output', type=Path, default=Path('.'))
    args = parser.parse_args()
    if min(args.train, args.matches, args.candidates) < 1:
        parser.error('train, matches and candidates must be positive')
    data, artifacts = args.output / 'data', args.output / 'artifacts'
    data.mkdir(parents=True, exist_ok=True)
    artifacts.mkdir(parents=True, exist_ok=True)
    # Seeded simulation RNG for reproducible experiments, not security tokens.
    train_rng = random.Random(args.seed)  # nosec B311
    examples, training, seen = [], [], set()
    for i in range(args.train):
        while True:
            hand = tuple(sorted(train_rng.sample(DECK, 13)))
            if hand not in seen:
                break
        seen.add(hand)
        rows = random_legal(hand, train_rng)
        examples.append((hand, rows))
        training.append({'example_id': i, **describe('', hand, rows)})
    write(data / 'training.csv', training)
    model = PlacementModel().fit(examples)
    payload = {'type': 'categorical_naive_bayes', 'seed': args.seed,
               'classes': dict(model.classes), 'sizes': model.sizes,
               'counts': [[[label, value, count] for (label, value), count in sorted(column.items())]
                          for column in model.counts]}
    (artifacts / 'model.json').write_text(json.dumps(payload, indent=2) + '\n')
    # Seeded simulation RNG for reproducible experiments, not security tokens.
    deal_rng = random.Random(args.seed + 1)  # nosec B311
    # Seeded simulation RNG for reproducible experiments, not security tokens.
    policy_rngs = [random.Random(args.seed + 10 + i) for i in range(4)]  # nosec B311
    # Seeded simulation RNG for reproducible experiments, not security tokens.
    reference_rng = random.Random(args.seed + 4)  # nosec B311
    results, tests = [], []
    for match in range(args.matches):
        while True:
            deck = deal_rng.sample(DECK, 52)
            hands = [tuple(sorted(deck[i:i+13])) for i in range(0, 52, 13)]
            if all(hand not in seen for hand in hands):
                break
        predictions = [model.predict(hand, rng, args.candidates)
                       for hand, rng in zip(hands, policy_rngs)]
        scores = score_table(hands, predictions)
        descriptions = {}
        for i, (hand, prediction) in enumerate(zip(hands, predictions)):
            descriptions.update(describe(f'player_{i}_', hand, prediction))
        for i, (hand, prediction) in enumerate(zip(hands, predictions)):
            reference = random_legal(hand, reference_rng)
            exact = int(prediction == reference)
            agreement = sum(len(set(a) & set(b)) for a, b in zip(prediction, reference)) / 13
            tests.append({'match_id': match, 'player': i, **describe('', hand, reference),
                          **describe('predicted_', hand, prediction),
                          'exact_reference_accuracy': exact, 'card_slot_accuracy': agreement,
                          **scores[i]})
            results.append({'match_id': match, 'player': i, **descriptions, **scores[i],
                            'exact_reference_accuracy': exact, 'card_slot_accuracy': agreement})
    write(data / 'test.csv', tests)
    write(data / 'matchups.csv', results)
    summary = []
    for name in (0, 1, 2, 3, 'all'):
        subset = [r for r in results if name == 'all' or r['player'] == name]
        n = len(subset)
        summary.append({'player': name, 'deals': n,
                        'foul_rate': sum(not r['legal'] for r in subset) / n,
                        **{field: sum(r[source] for r in subset) / n for field, source in
                           [('first_place_rate_including_ties', 'winner'),
                            ('sole_first_place_rate', 'sole_winner'),
                            ('mean_reward_units', 'reward_units'), ('mean_points', 'points'),
                            ('exact_reference_accuracy', 'exact_reference_accuracy'),
                            ('card_slot_accuracy', 'card_slot_accuracy')]}})
    write(data / 'summary.csv', summary)
    write(data / 'worst_matchups.csv', sorted(results, key=lambda r:
          (r['reward_units'], r['points'], r['match_id'], r['player']))[:30])
    groups = {}
    for result in results:
        key = tuple(result[f"player_{result['player']}_{row}_category"]
                    for row in ('back', 'middle', 'front'))
        groups.setdefault(key, []).append(result)
    failures = [{'back_category': key[0], 'middle_category': key[1], 'front_category': key[2],
                 'samples': len(values),
                 'first_place_rate_including_ties': sum(r['winner'] for r in values)/len(values),
                 'mean_points': sum(r['points'] for r in values)/len(values),
                 'mean_reward_units': sum(r['reward_units'] for r in values)/len(values)}
                for key, values in groups.items()]
    write(data / 'failure_groups.csv', sorted(failures, key=lambda r:
          (r['mean_reward_units'], -r['samples'])))
    manifest = vars(args).copy()
    manifest['output'] = str(args.output)
    manifest['scoring_version'] = 'four_player_3_1_minus1_minus3_ties_plus1'
    manifest['legal_predictions'] = sum(t['legal'] for t in tests)
    (artifacts / 'run.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
