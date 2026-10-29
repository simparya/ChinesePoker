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
        self.assertEqual(sum(s['reward_units'] for s in state['scores']), 0)
        self.assertTrue(all(s['legal'] for s in state['scores']))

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
