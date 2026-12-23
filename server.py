#!/usr/bin/env python3
"""Hell Maze multiplayer servers — pure Python stdlib, no dependencies.

Three kinds of servers in one process:
  1. "main"  — 🌐 Играть со всеми: public combat world, always on.
  2. "peace" — 🕊 Сервер №2: peaceful lobby, chat/walk, no damage.
  3. Private servers created by an owner: share the invite code,
     friends join with it. Registry persists to a JSON file, so a
     private server survives restarts until the owner closes it.

Run:  python3 server.py [--port 8766] [--host 0.0.0.0]
Serves index.html (Mini App), /api/status, /api/join, /api/update,
/api/chat, /api/leave. Clients poll /api/update (~7x/sec); the server is
authoritative for hits, health, score and respawn.
"""
import argparse
import hashlib
import json
import os
import math
import pathlib
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from doomnet_router import DoomNet, WSConn, ws_accept_key

DOOMNET = DoomNet()   # real Chocolate Doom netplay rooms (WS router)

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
PUBLIC_SERVERS = {
    'main': {'title': '🌐 Сервер №1 — Играть со всеми', 'mode': 'combat'},
    'peace': {'title': '🕊 Сервер №2 — мирный (общение)', 'mode': 'peace'},
}
CODE_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'  # no 0/O/1/I/L
MAX_PRIVATE = 200


def normalize_code(code):
    code = str(code or '').strip().upper().replace(' ', '')
    if code.startswith('HM-'):
        code = code[3:]
    return code[:16]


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

    def __init__(self, registry_path=None):
        self.lock = threading.Lock()
        self.rooms = {}   # room -> {player_id: player dict}
        self.chat = {}    # room -> [{name, text, t}]
        self.events = {}  # room -> [{text, t}]
        self.private = {}  # code -> {title, owner, mode, token_hash, created}
        self.registry_path = registry_path
        self._load_registry()

    # --- private server registry (persisted, owner-managed) ---
    def _load_registry(self):
        if not self.registry_path:
            return
        try:
            data = json.loads(pathlib.Path(self.registry_path)
                              .read_text(encoding='utf-8'))
            if isinstance(data, dict):
                self.private = {normalize_code(k): v for k, v in data.items()
                                if isinstance(v, dict)}
        except Exception:
            self.private = {}

    def _save_registry(self):
        if not self.registry_path:
            return
        path = pathlib.Path(self.registry_path)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.private, ensure_ascii=False),
                       encoding='utf-8')
        tmp.replace(path)
        try:
            path.chmod(0o600)
        except OSError:
            pass

    def server_info(self, room):
        """Public info about a server id ('main', 'peace', or a code)."""
        if room in PUBLIC_SERVERS:
            return {'id': room, **PUBLIC_SERVERS[room], 'private': False}
        info = self.private.get(room)
        if info:
            return {'id': room, 'title': info.get('title') or '🔐 Приватный сервер',
                    'mode': info.get('mode', 'combat'),
                    'owner': info.get('owner', ''), 'private': True,
                    'code': room}
        return None

    def create_private(self, title='', owner='', mode='combat'):
        mode = 'peace' if mode == 'peace' else 'combat'
        title = str(title or '').strip()[:48]
        owner = str(owner or '').strip()[:32]
        with self.lock:
            if len(self.private) >= MAX_PRIVATE:
                return {'error': 'too_many_private_servers'}
            for _ in range(50):
                code = ''.join(secrets.choice(CODE_ALPHABET)
                               for _ in range(6))
                if code not in self.private and code.lower() not in PUBLIC_SERVERS:
                    break
            token = secrets.token_hex(12)
            self.private[code] = {
                'title': title or f"🔐 Сервер {owner or 'друга'}",
                'owner': owner, 'mode': mode,
                'token_hash': hashlib.sha256(token.encode()).hexdigest(),
                'created': int(time.time())}
            self._save_registry()
            self._event(code, 'Приватный сервер создан владельцем')
            return {'code': code, 'invite_code': f'HM-{code}',
                    'owner_token': token,
                    'server': self.server_info(code)}

    def _owner_ok(self, code, token):
        info = self.private.get(code)
        return bool(info and token and secrets.compare_digest(
            info.get('token_hash', ''),
            hashlib.sha256(str(token).encode()).hexdigest()))

    def close_private(self, code, token):
        code = normalize_code(code)
        with self.lock:
            if not self._owner_ok(code, token):
                return {'error': 'not_owner'}
            del self.private[code]
            self.rooms.pop(code, None)
            self.chat.pop(code, None)
            self.events.pop(code, None)
            self._save_registry()
            return {'ok': True, 'closed': code}

    def set_private_mode(self, code, token, mode):
        code = normalize_code(code)
        with self.lock:
            if not self._owner_ok(code, token):
                return {'error': 'not_owner'}
            self.private[code]['mode'] = 'peace' if mode == 'peace' else 'combat'
            self._save_registry()
            self._event(code, 'Владелец сменил режим сервера')
            return {'ok': True, 'server': self.server_info(code)}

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
        room = str(room or 'main').strip()
        room = room if room in PUBLIC_SERVERS else normalize_code(room)
        with self.lock:
            info = self.server_info(room)
            if not info:
                return {'error': 'unknown_code',
                        'hint': 'Такого приватного сервера нет. Проверь код '
                                'или создай свой.'}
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
                    'server': info, 'state': self._state(room, pid)}

    def _state(self, room, me=None):
        now = time.time()
        players = [{'id': p['id'], 'name': p['name'],
                    'x': round(p['x'], 3), 'y': round(p['y'], 3),
                    'a': round(p['a'], 3), 'hp': p['hp'],
                    'score': p['score'], 'dead': now < p['dead_until']}
                   for p in self._room(room).values()]
        info = self.server_info(room) or {}
        return {'room': room, 'server': info,
                'mode': info.get('mode', 'combat'),
                'online': len(players), 'players': players,
                'chat': self.chat.get(room, [])[-30:],
                'events': [e['text'] for e in self.events.get(room, [])[-8:]],
                'me': me}

    def update(self, pid, room, x, y, a, shoot=False):
        room = str(room or 'main').strip()
        room = room if room in PUBLIC_SERVERS else normalize_code(room)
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
            mode = (self.server_info(room) or {}).get('mode', 'combat')
            if shoot and mode == 'peace':
                hit = {'peaceful': True}  # 🕊 server №2: no damage at all
            elif shoot and now >= me['dead_until']:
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
        room = str(room or 'main').strip()
        room = room if room in PUBLIC_SERVERS else normalize_code(room)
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
        room = str(room or 'main').strip()
        room = room if room in PUBLIC_SERVERS else normalize_code(room)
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
            servers = []
            for sid in ('main', 'peace'):
                servers.append({**self.server_info(sid),
                                'online': rooms.get(sid, 0),
                                'players': players.get(sid, [])})
            for code in sorted(self.private):
                servers.append({**self.server_info(code),
                                'online': rooms.get(code, 0),
                                'players': players.get(code, [])})
            return {'server': 'Hell Maze servers',
                    'online': sum(rooms.values()),
                    'rooms': rooms, 'players': players,
                    'servers': servers,
                    'private_count': len(self.private),
                    'voice_chat_url': os.environ.get('VOICE_CHAT_URL', ''),
                    'map': 'Hell Maze 16x16',
                    'uptime_sec': int(now - STARTED),
                    'join': '🌐 Играть со всеми — сервер №1 без кода. '
                            '🕊 Сервер №2 — мирный, без стрельбы. '
                            '🔐 Приватный — по коду приглашения друга.'}


WORLD = World(os.environ.get(
    'PRIVATE_SERVERS_FILE', str(ROOT / 'private_servers.json')))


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
        path = self.path.split('?')[0]
        static = {
            '/': ('index.html', 'text/html; charset=utf-8'),
            '/index.html': ('index.html', 'text/html; charset=utf-8'),
            '/hellmaze.html': ('hellmaze.html', 'text/html; charset=utf-8'),
            '/doom.html': ('doom.html', 'text/html; charset=utf-8'),
            '/server.html': ('server.html', 'text/html; charset=utf-8'),
            '/doom/doomgeneric.js': ('doom/doomgeneric.js',
                                     'text/javascript'),
            '/doom/doomgeneric.wasm': ('doom/doomgeneric.wasm',
                                       'application/wasm'),
            '/doom/doomgeneric.data': ('doom/doomgeneric.data',
                                       'application/octet-stream'),
            '/doomnet.html': ('doomnet.html', 'text/html; charset=utf-8'),
            '/doomnet/websockets-doom.js': ('doomnet/websockets-doom.js',
                                            'text/javascript'),
            '/doomnet/websockets-doom.wasm': ('doomnet/websockets-doom.wasm',
                                              'application/wasm'),
            '/doomnet/doom1.wad': ('doomnet/doom1.wad',
                                   'application/octet-stream'),
            '/doomnet/doom2.wad': ('doomnet/doom2.wad',
                                   'application/octet-stream'),
            '/doomnet/default.cfg': ('doomnet/default.cfg', 'text/plain'),
        }
        if path in static:
            name, ctype = static[path]
            f = ROOT / name
            if f.exists():
                self._send(200, f.read_bytes(), ctype)
            else:
                self._send(404, {'error': 'not_built',
                                 'hint': 'scripts/build_doom.sh'})
        elif path == '/api/status':
            out = WORLD.status()
            out.update(DOOMNET.status())
            self._send(200, out)
        elif path == '/api/doomnet/status':
            self._send(200, DOOMNET.status())
        elif path == '/api/doomnet/ws':
            self._doomnet_ws()
        else:
            self._send(404, {'error': 'not_found'})

    def _doomnet_ws(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        code = (q.get('room') or [''])[0]
        token = (q.get('token') or [''])[0]
        key = self.headers.get('Sec-WebSocket-Key') or ''
        if self.headers.get('Upgrade', '').lower() != 'websocket' or not key:
            return self._send(400, {'error': 'expected_websocket'})
        conn = WSConn(self.connection, self.rfile)
        if DOOMNET.connect(code, token, conn) is None:
            return self._send(404, {'error': 'room_or_token_invalid'})
        self.send_response(101)
        self.send_header('Upgrade', 'websocket')
        self.send_header('Connection', 'Upgrade')
        self.send_header('Sec-WebSocket-Accept', ws_accept_key(key))
        self.end_headers()
        self.close_connection = True
        conn.run(DOOMNET)   # blocks this handler thread for the session

    def do_POST(self):
        try:
            length = min(int(self.headers.get('Content-Length') or 0), 8192)
            body = json.loads(self.rfile.read(length) or b'{}')
        except Exception:
            return self._send(400, {'error': 'bad_json'})
        try:
            if self.path == '/api/join':
                out = WORLD.join(body.get('name'), body.get('room') or 'main')
            elif self.path == '/api/private/create':
                out = WORLD.create_private(body.get('title'),
                                           body.get('owner'),
                                           body.get('mode') or 'combat')
            elif self.path == '/api/private/close':
                out = WORLD.close_private(body.get('code'),
                                          body.get('owner_token'))
            elif self.path == '/api/private/mode':
                out = WORLD.set_private_mode(body.get('code'),
                                             body.get('owner_token'),
                                             body.get('mode'))
            elif self.path == '/api/update':
                out = WORLD.update(body.get('id'), body.get('room'),
                                   body.get('x', 1.5), body.get('y', 1.5),
                                   body.get('a', 0), bool(body.get('shoot')))
            elif self.path == '/api/chat':
                out = WORLD.say(body.get('id'), body.get('room'),
                                body.get('text'))
            elif self.path == '/api/leave':
                out = WORLD.leave(body.get('id'), body.get('room'))
            elif self.path == '/api/doomnet/public':
                out = DOOMNET.join_public(body.get('players'),
                                          body.get('mode'))
            elif self.path == '/api/doomnet/create':
                out = DOOMNET.create_private(body.get('players'),
                                             body.get('mode'))
            elif self.path == '/api/doomnet/join':
                out = DOOMNET.join_private(body.get('code'))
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
    print(f"Hell Maze servers on http://{args.host}:{args.port} "
          f"(№1 main combat, №2 peace, private by code)", flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
