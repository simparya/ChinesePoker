import random
import unittest
from chinese_poker.game import DECK, rank, random_legal, score, valid, placement_points, final_rewards, score_table
from chinese_poker.model import PlacementModel


def cards(text):
    return text.split()


class GameTests(unittest.TestCase):
    def test_four_player_scoring(self):
        self.assertEqual(placement_points([4, 3, 2, 1]), [3, 1, -1, -3])
        self.assertEqual(placement_points([4, 4, 2, 1]), [1, 1, -1, -3])
        self.assertEqual(placement_points([4, 3, 2, 2]), [3, 1, 1, 1])
        self.assertEqual(placement_points([4, 4, 4, 4]), [1, 1, 1, 1])
        self.assertEqual(final_rewards([9, 3, -3, -9]), [2, 1, -1, -2])
        self.assertEqual(final_rewards([9, 9, -3, -9]), [1.5, 1.5, -1, -2])
        self.assertEqual(final_rewards([0, 0, 0, 0]), [0, 0, 0, 0])

    def test_table_foul_and_conservation(self):
        rng = random.Random(99)
        deck = rng.sample(DECK, 52)
        hands = [deck[i:i+13] for i in range(0, 52, 13)]
        arrangements = [random_legal(h, rng) for h in hands]
        table = score_table(hands, arrangements)
        self.assertAlmostEqual(sum(p['reward_units'] for p in table), 0)
        for p in table:
            self.assertEqual(p['points'], sum(p[r + '_score'] for r in ('back', 'middle', 'front')))
        arrangements[0] = ([], [], [])
        table = score_table(hands, arrangements)
        self.assertFalse(table[0]['legal'])
        self.assertEqual(table[0]['points'], -6)
        arrangements = [([], [], [])] * 4
        self.assertEqual([p['reward_units'] for p in score_table(hands, arrangements)], [0]*4)

    def test_categories(self):
        examples = ['Ac Kd 9h 6s 3c', 'Ac Ad 9h 6s 3c', 'Ac Ad 9h 9s 3c',
                    'Ac Ad Ah 6s 3c', 'Ac 2d 3h 4s 5c', 'Ac Jc 9c 6c 3c',
                    'Ac Ad Ah 6s 6c', 'Ac Ad Ah As 3c', '9c Tc Jc Qc Kc']
        for category, hand in enumerate(examples):
            self.assertEqual(rank(cards(hand))[0], category)
        self.assertTrue(all(rank(cards(a)) < rank(cards(b)) for a, b in zip(examples, examples[1:])))

    def test_tiebreaks_and_front(self):
        self.assertLess(rank(cards('Ac 2d 3h 4s 5c')), rank(cards('2c 3d 4h 5s 6c')))
        self.assertEqual(rank(cards('Ac Kc Qc'))[0], 0)
        self.assertEqual(rank(cards('Ac Ad Ah'))[0], 3)
        self.assertGreater(rank(cards('Ac Ad Kh Qs Jc')), rank(cards('Ac Ad Kh Qs Tc')))
        self.assertEqual(rank(cards('Ac Kd 9h 6s 3c')), rank(cards('Ad Kh 9s 6c 3d')))

    def test_legality_scoring_and_model(self):
        rng = random.Random(8)
        hand = rng.sample(DECK, 13)
        rows = random_legal(hand, rng)
        self.assertTrue(valid(hand, rows))
        self.assertEqual(score(hand, rows, hand, rows), (0, (0, 0, 0)))
        self.assertEqual(score(hand, ([], [], []), hand, rows)[0], -6)
        self.assertEqual(score(hand, rows, hand, ([], [], []))[0], 6)
        self.assertFalse(valid(hand, (rows[0], rows[0], rows[2])))
        prediction = PlacementModel().fit([(hand, rows)]).predict(hand, rng, 8)
        self.assertTrue(valid(hand, prediction))


if __name__ == '__main__':
    unittest.main()
