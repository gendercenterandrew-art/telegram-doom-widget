#!/usr/bin/env python3
"""Hell Maze main multiplayer server — pure Python stdlib, no dependencies.

One always-on public server: everyone joins the shared world ("main")
by default, sees each other, chats, shoots, respawns. Private rooms by
code are an option (room=<code>), not the default.

Run:  python3 server.py [--port 8766] [--host 0.0.0.0]
Serves index.html (Mini App), /api/status, /api/join, /api/update,
/api/chat, /api/leave. Clients poll /api/update (~7x/sec); the server is
authoritative for hits, health, score and respawn.
"""
import argparse
import json
import math
import pathlib
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent
MAP = [
    '1111111111111111', '1000000000200001', '1011101110201101', '1000100000000101',
    '1010101111100101', '1010001000000001', '1001101011110101', '1000001000000101',
    '1110101010110101', '1000100000100001', '1000111110101111', '1000000010000001',
    '1011111010111101', '1000000010000101', '1000000000000001', '1111111111111111']
SPAWNS = [(1.5, 1.5), (14.5, 1.5), (1.5, 14.5), (14.5, 14.5),
          (7.5, 7.5), (12.5, 9.5), (3.5, 9.5), (9.5, 3.5)]
TIMEOUT = 12.0          # seconds without update -> player leaves
SHOT_DAMAGE = 34
SHOT_RANGE = 12.0
SHOT_ARC = 0.16         # radians of aim tolerance
STARTED = time.time()


def wall(x, y):
    if x < 0 or y < 0 or x > 15 or y > 15:
        return True
    return MAP[int(y)][int(x)] != '0'


def los(x1, y1, x2, y2):
    d = math.hypot(x2 - x1, y2 - y1)
    n = max(1, int(d * 8))
    for i in range(1, n):
        if wall(x1 + (x2 - x1) * i / n, y1 + (y2 - y1) * i / n):
            return False
    return True


class World:
    """All rooms; 'main' is the public always-on world."""

    def __init__(self):
        self.lock = threading.Lock()
        self.rooms = {}   # room -> {player_id: player dict}
        self.chat = {}    # room -> [{name, text, t}]
        self.events = {}  # room -> [{text, t}]

    def _room(self, room):
        return self.rooms.setdefault(room, {})

    def _prune(self, room, now):
        players = self._room(room)
        for pid in [p for p, v in players.items()
                    if now - v['seen'] > TIMEOUT]:
            name = players[pid]['name']
            del players[pid]
            self._event(room, f"{name} вышел")

    def _event(self, room, text):
        ev = self.events.setdefault(room, [])
        ev.append({'text': text, 't': time.time()})
        del ev[:-20]

    def join(self, name, room='main'):
        name = (str(name or 'Игрок').strip()[:24] or 'Игрок')
        room = (str(room or 'main').strip()[:32] or 'main')
        with self.lock:
            now = time.time()
            self._prune(room, now)
            players = self._room(room)
            pid = secrets.token_hex(8)
            sx, sy = SPAWNS[len(players) % len(SPAWNS)]
            players[pid] = {'id': pid, 'name': name, 'x': sx, 'y': sy,
                            'a': 0.4, 'hp': 100, 'score': 0, 'seen': now,
                            'dead_until': 0}
            self._event(room, f"{name} зашёл в игру")
            return {'id': pid, 'room': room, 'x': sx, 'y': sy,
                    'state': self._state(room, pid)}

    def _state(self, room, me=None):
        now = time.time()
        players = [{'id': p['id'], 'name': p['name'],
                    'x': round(p['x'], 3), 'y': round(p['y'], 3),
                    'a': round(p['a'], 3), 'hp': p['hp'],
                    'score': p['score'], 'dead': now < p['dead_until']}
                   for p in self._room(room).values()]
        return {'room': room, 'online': len(players), 'players': players,
                'chat': self.chat.get(room, [])[-30:],
                'events': [e['text'] for e in self.events.get(room, [])[-8:]],
                'me': me}

    def update(self, pid, room, x, y, a, shoot=False):
        room = str(room or 'main')[:32]
        with self.lock:
            now = time.time()
            self._prune(room, now)
            players = self._room(room)
            me = players.get(pid)
            if not me:
                return {'error': 'not_joined'}
            if now >= me['dead_until']:
                # clamp movement: no teleporting through walls
                nx = max(0.3, min(15.7, float(x)))
                ny = max(0.3, min(15.7, float(y)))
                if math.hypot(nx - me['x'], ny - me['y']) <= 1.2 \
                        and not wall(nx, ny):
                    me['x'], me['y'] = nx, ny
                me['a'] = float(a)
            me['seen'] = now
            hit = None
            if shoot and now >= me['dead_until']:
                hit = self._shoot(room, me, now)
            state = self._state(room, pid)
            state['hit'] = hit
            mine = next(p for p in state['players'] if p['id'] == pid)
            state['my_hp'] = mine['hp']
            state['my_score'] = mine['score']
            state['my_dead'] = mine['dead']
            if mine['dead']:
                state['respawn_in'] = round(me['dead_until'] - now, 1)
            return state

    def _shoot(self, room, me, now):
        best, bd = None, SHOT_RANGE
        for p in self._room(room).values():
            if p['id'] == me['id'] or now < p['dead_until']:
                continue
            d = math.hypot(p['x'] - me['x'], p['y'] - me['y'])
            da = math.atan2(p['y'] - me['y'], p['x'] - me['x']) - me['a']
            while da > math.pi:
                da -= 2 * math.pi
            while da < -math.pi:
                da += 2 * math.pi
            if abs(da) < SHOT_ARC and d < bd \
                    and los(me['x'], me['y'], p['x'], p['y']):
                best, bd = p, d
        if not best:
            return None
        best['hp'] -= SHOT_DAMAGE
        if best['hp'] <= 0:
            best['hp'] = 0
            best['dead_until'] = now + 3.0
            me['score'] += 100
            sx, sy = SPAWNS[secrets.randbelow(len(SPAWNS))]
            best['x'], best['y'] = sx, sy
            best['hp'] = 100
            self._event(room, f"{me['name']} ☠ {best['name']}")
            return {'name': best['name'], 'kill': True}
        return {'name': best['name'], 'kill': False}

    def say(self, pid, room, text):
        room = str(room or 'main')[:32]
        text = str(text or '').strip()[:200]
        with self.lock:
            me = self._room(room).get(pid)
            if not me or not text:
                return {'error': 'not_joined'}
            me['seen'] = time.time()
            chat = self.chat.setdefault(room, [])
            chat.append({'name': me['name'], 'text': text,
                         't': time.time()})
            del chat[:-50]
            return self._state(room, pid)

    def leave(self, pid, room):
        room = str(room or 'main')[:32]
        with self.lock:
            p = self._room(room).pop(pid, None)
            if p:
                self._event(room, f"{p['name']} вышел")
            return {'ok': True}

    def status(self):
        with self.lock:
            now = time.time()
            for room in list(self.rooms):
                self._prune(room, now)
            rooms = {r: len(p) for r, p in self.rooms.items() if p}
            players = {r: sorted(v['name'] for v in p.values())
                       for r, p in self.rooms.items() if p}
            return {'server': 'Hell Maze main server', 'online': sum(rooms.values()),
                    'rooms': rooms, 'players': players,
                    'map': 'Hell Maze 16x16',
                    'uptime_sec': int(now - STARTED),
                    'join': 'Open index.html (Mini App) and press '
                            '"🌐 Главный сервер" — no code needed. '
                            'Private room: enter a code instead.'}


WORLD = World()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype='application/json'):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self._send(204, b'')

    def do_GET(self):
        if self.path in ('/', '/index.html'):
            self._send(200, (ROOT / 'index.html').read_bytes(),
                       'text/html; charset=utf-8')
        elif self.path == '/server.html':
            self._send(200, (ROOT / 'server.html').read_bytes(),
                       'text/html; charset=utf-8')
        elif self.path == '/api/status':
            self._send(200, WORLD.status())
        else:
            self._send(404, {'error': 'not_found'})

    def do_POST(self):
        try:
            length = min(int(self.headers.get('Content-Length') or 0), 8192)
            body = json.loads(self.rfile.read(length) or b'{}')
        except Exception:
            return self._send(400, {'error': 'bad_json'})
        try:
            if self.path == '/api/join':
                out = WORLD.join(body.get('name'), body.get('room') or 'main')
            elif self.path == '/api/update':
                out = WORLD.update(body.get('id'), body.get('room'),
                                   body.get('x', 1.5), body.get('y', 1.5),
                                   body.get('a', 0), bool(body.get('shoot')))
            elif self.path == '/api/chat':
                out = WORLD.say(body.get('id'), body.get('room'),
                                body.get('text'))
            elif self.path == '/api/leave':
                out = WORLD.leave(body.get('id'), body.get('room'))
            else:
                return self._send(404, {'error': 'not_found'})
        except Exception as exc:  # never crash the main server on bad input
            return self._send(400, {'error': str(exc)[:120]})
        self._send(200, out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='0.0.0.0')
    ap.add_argument('--port', type=int, default=8766)
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Hell Maze main server on http://{args.host}:{args.port} "
          f"(public world: room 'main')", flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
