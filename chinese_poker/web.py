"""Private browser playtesting: python -m chinese_poker.web --host 0.0.0.0."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import random
import secrets
import threading
import time
from .game import DECK, CATEGORIES, rank, score, valid, score_table
from .model import PlacementModel

PAGE = Path(__file__).with_name('web.html')


class Rooms:
    """In-memory, locked single-deal rooms. Seat tokens protect hidden cards."""
    def __init__(self, model):
        self.model = model
        self.rooms = {}
        self.lock = threading.RLock()

    def create(self, humans, mode="table"):
        if mode not in ("table", "duel") or (mode == "duel" and humans != 1):
            raise ValueError("Duel requires one human")
        if type(humans) is not int or not 1 <= humans <= 4:
            raise ValueError('Choose 1–4 human seats')
        with self.lock:
            now = time.monotonic()
            self.rooms = {k: v for k, v in self.rooms.items() if now - v['created'] < 7200}
            if len(self.rooms) >= 100:
                raise ValueError('Room limit reached; retry later')
            room_id = secrets.token_hex(6)
            deck = random.SystemRandom().sample(DECK, 52)
            hands = [deck[i:i+13] for i in range(0, 26 if mode == "duel" else 52, 13)]
            arrangements = [None] * humans + [
                # Bot policy sampling only; dealing and seat tokens use cryptographic randomness.
                self.model.predict(h, random.Random(secrets.randbits(128)), 64)  # nosec B311
                for h in hands[humans:]]
            self.rooms[room_id] = {'created': now, 'mode': mode, 'humans': humans, 'hands': hands,
                                   'arrangements': arrangements, 'tokens': []}
            return self.join(room_id)

    def join(self, room_id):
        with self.lock:
            room = self.rooms.get(room_id)
            if not room or time.monotonic() - room['created'] >= 7200:
                raise ValueError('Room missing or expired')
            if len(room['tokens']) >= room['humans']:
                raise ValueError('All human seats are taken')
            token = secrets.token_urlsafe(32)
            room['tokens'].append(token)
            return {'room': room_id, 'token': token, 'seat': len(room['tokens']) - 1}

    def authenticated(self, room_id, token):
        room = self.rooms.get(room_id)
        if not room or time.monotonic() - room['created'] >= 7200 or token not in room['tokens']:
            raise ValueError('Invalid or expired room credentials')
        return room, room['tokens'].index(token)

    def state(self, room_id, token):
        with self.lock:
            room, seat = self.authenticated(room_id, token)
            ready = all(a is not None for a in room['arrangements'])
            result = {'room': room_id, 'seat': seat, 'hand': room['hands'][seat],
                      'humans': room['humans'], 'joined': len(room['tokens']),
                      'mode': room['mode'], 'own_arrangement': room['arrangements'][seat],
                      'policy': 'Saved naive Bayes model; 64 legal candidates',
                      'submitted': [a is not None for a in room['arrangements']], 'ready': ready}
            if ready:
                result['arrangements'] = room['arrangements']
                if room['mode'] == 'duel':
                    points, outcomes = score(room['hands'][0], room['arrangements'][0],
                                             room['hands'][1], room['arrangements'][1])
                    result['scores'] = [
                        {'legal': True, 'points': points * sign,
                         **{name + '_score': outcomes[j] * sign
                            for j, name in enumerate(('back', 'middle', 'front'))}}
                        for sign in (1, -1)]
                    result['categories'] = [[CATEGORIES[rank(row)[0]] for row in rows]
                                            for rows in room['arrangements']]
                    result['winner'] = 'You' if points > 0 else 'Trained bot' if points < 0 else 'Tie'
                    result['scoring'] = 'duel: +1 win, 0 tie, -1 loss per row; no monetary payout'
                else:
                    result['scores'] = score_table(room['hands'], room['arrangements'])
            return result

    def submit(self, room_id, token, rows):
        with self.lock:
            room, seat = self.authenticated(room_id, token)
            if room['arrangements'][seat] is not None and room['mode'] != 'duel':
                raise ValueError('This seat already submitted')
            if not isinstance(rows, list) or not all(isinstance(row, list) and
                    all(isinstance(c, str) for c in row) for row in rows):
                raise ValueError('Expected three lists of cards')
            if not valid(room['hands'][seat], rows):
                raise ValueError('Illegal arrangement: use all cards once in 5–5–3, back ≥ middle ≥ front')
            room['arrangements'][seat] = rows
            return self.state(room_id, token)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass  # Never log seat tokens or submitted hands.

    def reply(self, status, body, kind='application/json'):
        raw = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', kind + '; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == '/':
            self.reply(200, PAGE.read_text(encoding='utf-8'), 'text/html')
        elif self.path == '/health':
            self.reply(200, {'ok': True})
        else:
            self.reply(404, {'error': 'Not found'})

    def do_POST(self):
        # Reject browser requests originating from a different host.
        origin = self.headers.get('Origin')
        if origin and origin not in ('http://' + self.headers.get('Host', ''),
                                     'https://' + self.headers.get('Host', '')):
            self.reply(403, {'error': 'Cross-origin requests are not supported'})
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 4096:
                raise ValueError('Invalid request size')
            data = json.loads(self.rfile.read(length))
            rooms = self.server.rooms
            if self.path == '/api/create':
                result = rooms.create(data.get('humans', 1), data.get('mode', 'table'))
            elif self.path == '/api/join':
                result = rooms.join(data['room'])
            elif self.path == '/api/state':
                result = rooms.state(data['room'], data['token'])
            elif self.path == '/api/submit':
                result = rooms.submit(data['room'], data['token'], data['rows'])
            else:
                self.reply(404, {'error': 'Not found'})
                return
            self.reply(200, result)
        except (ValueError, KeyError, TypeError):
            self.reply(400, {'error': 'Request rejected: room unavailable, seat already submitted, or illegal 5–5–3 arrangement.'})


def make_server(host='127.0.0.1', port=8000, model_path=None):
    model_path = model_path or Path(__file__).resolve().parent.parent / 'artifacts/model.json'
    server = ThreadingHTTPServer((host, port), Handler)
    server.rooms = Rooms(PlacementModel.load(model_path))
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    server = make_server(args.host, args.port)
    print(f'Private playtest server listening on port {server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
