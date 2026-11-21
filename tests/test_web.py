import json
from pathlib import Path
import random
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from chinese_poker.game import random_legal
from chinese_poker.model import PlacementModel
from chinese_poker.web import PAGE, Rooms, make_server

MODEL = Path(__file__).resolve().parent.parent / 'artifacts/model.json'


class RoomTests(unittest.TestCase):
    def test_two_friends_hidden_cards_and_complete_deal(self):
        rooms = Rooms(PlacementModel.load(MODEL))
        first = rooms.create(2)
        second = rooms.join(first['room'])
        with self.assertRaises(ValueError):
            rooms.join(first['room'])
        with self.assertRaises(ValueError):
            rooms.state(first['room'], 'wrong-token')
        one = rooms.state(first['room'], first['token'])
        two = rooms.state(second['room'], second['token'])
        self.assertFalse(set(one['hand']) & set(two['hand']))
        self.assertNotIn('arrangements', one)
        self.assertNotIn('scores', one)
        with self.assertRaises(ValueError):
            rooms.submit(first['room'], first['token'], [[], [], []])
        rows = list(map(list, random_legal(one['hand'], random.Random(5))))
        state = rooms.submit(first['room'], first['token'], rows)
        self.assertFalse(state['ready'])
        self.assertNotIn('arrangements', state)
        with self.assertRaises(ValueError):
            rooms.submit(first['room'], first['token'], rows)
        other = list(map(list, random_legal(two['hand'], random.Random(6))))
        state = rooms.submit(second['room'], second['token'], other)
        self.assertTrue(state['ready'])
        self.assertEqual(len(state['arrangements']), 4)
        self.assertAlmostEqual(sum(s['reward_units'] for s in state['scores']), 0, places=12)
        self.assertTrue(all(s['legal'] for s in state['scores']))

    def test_duel_repeated_combinations_keep_bot_fixed(self):
        model = PlacementModel.load(MODEL)
        with patch.object(model, 'predict', wraps=model.predict) as predict:
            rooms = Rooms(model)
            credentials = rooms.create(1, 'duel')
            self.assertEqual(predict.call_count, 1)
            room_id, token = credentials['room'], credentials['token']
            before = rooms.state(room_id, token)
            self.assertEqual(len(before['submitted']), 2)
            self.assertNotIn('arrangements', before)
            rng = random.Random(19)
            rows = list(map(list, random_legal(before['hand'], rng)))
            first = rooms.submit(room_id, token, rows)
            self.assertEqual(len(first['scores']), 2)
            self.assertEqual(first['own_arrangement'], rows)
            self.assertEqual(sum(r['points'] for r in first['scores']), 0)
            self.assertEqual(len({c for a in first['arrangements'] for row in a for c in row}), 26)
            bot = first['arrangements'][1]
            other = list(map(list, random_legal(before['hand'], rng)))
            second = rooms.submit(room_id, token, other)
            self.assertEqual(second['arrangements'][1], bot)
            self.assertEqual(second['own_arrangement'], other)
            self.assertEqual(predict.call_count, 1)
            from chinese_poker.game import rank
            expected = sum((rank(a) > rank(b)) - (rank(a) < rank(b))
                           for a, b in zip(other, bot))
            self.assertEqual(second['scores'][0]['points'], expected)
            with self.assertRaises(ValueError):
                rooms.submit(room_id, token, [[], [], []])
            self.assertEqual(rooms.state(room_id, token)['own_arrangement'], other)
            with self.assertRaises(ValueError):
                rooms.create(2, 'duel')

    def test_frontend_is_safe_for_legacy_codepages(self):
        source = PAGE.read_bytes()
        # ASCII-safe suit paths and JS escapes survive Windows legacy encodings.
        self.assertTrue(source.isascii())
        self.assertEqual(source.decode('utf-8'), source.decode('cp1252'))
        self.assertIn(b'function suitShape', source)

    def test_http_flow(self):
        server = make_server(port=0, model_path=MODEL)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        def post(path, data, origin=None):
            headers = {'Content-Type': 'application/json'}
            if origin:
                headers['Origin'] = origin
            request = Request(base + path, json.dumps(data).encode(), headers)
            with urlopen(request, timeout=10) as response:
                return json.load(response)
        try:
            with patch.object(Path, 'read_text', autospec=True, return_value='Chinese Poker Playtest') as read_page:
                with urlopen(base, timeout=10) as response:
                    self.assertIn(b'Chinese Poker Playtest', response.read())
                    self.assertIn('charset=utf-8', response.headers['Content-Type'])
                read_page.assert_called_once_with(PAGE, encoding='utf-8')
            credentials = post('/api/create', {'humans': 1})
            state = post('/api/state', credentials)
            rows = list(map(list, random_legal(state['hand'], random.Random(7))))
            result = post('/api/submit', {**credentials, 'rows': rows})
            self.assertTrue(result['ready'])
            with self.assertRaises(HTTPError) as error:
                post('/api/create', {'humans': 1}, 'https://another-site.example')
            self.assertEqual(error.exception.code, 403)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
