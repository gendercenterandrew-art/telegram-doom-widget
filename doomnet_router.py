#!/usr/bin/env python3
"""WebSocket room router for REAL networked Doom (Chocolate Doom WASM).

Protocol (cloudflare/doom-wasm net_websockets.c): every binary WS message
is [to:uint32 LE][from:uint32 LE][payload]. The host engine has uid 1,
clients get random uids. Router forwards [from][payload] to the session
whose uid == to, inside one room. Rooms: public (auto host/client,
rotates when full/started) and private by code DN-XXXXXX. Max 4 players
(engine limit). Pure stdlib; no packet inspection beyond the 8-byte header.
"""
import base64
import hashlib
import secrets
import struct
import threading
import time

MAX_PLAYERS = 4
CLAIM_TTL = 180.0          # seconds to connect WS after claiming a slot
CODE_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'
WS_GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'


class Room:
    def __init__(self, code, players=2, mode='coop', public=False):
        self.code = code
        self.players = max(2, min(MAX_PLAYERS, int(players or 2)))
        self.mode = 'deathmatch' if mode == 'deathmatch' else 'coop'
        self.public = public
        self.claims = {}       # token -> {'role', 'at', 'connected'}
        self.sessions = {}     # uid -> conn (has .send_binary(bytes))
        self.started = False
        self.created = time.time()
        self.messages = 0

    def alive_claims(self, now):
        return {t: c for t, c in self.claims.items()
                if c['connected'] or now - c['at'] < CLAIM_TTL}

    def info(self):
        now = time.time()
        claims = self.alive_claims(now)
        return {'code': self.code, 'players': self.players,
                'mode': self.mode, 'public': self.public,
                'joined': len(claims), 'started': self.started,
                'online': len(self.sessions),
                'uids': sorted(self.sessions), 'messages': self.messages}


class DoomNet:
    def __init__(self):
        self.lock = threading.Lock()
        self.rooms = {}
        self.public_seq = 0

    # -- lobby API ------------------------------------------------------
    def _claim(self, room, role):
        token = secrets.token_urlsafe(12)
        room.claims[token] = {'role': role, 'at': time.time(),
                              'connected': False}
        out = room.info()
        out.update({'role': role, 'token': token})
        return out

    def create_private(self, players=2, mode='coop'):
        with self.lock:
            for _ in range(50):
                code = 'DN-' + ''.join(
                    secrets.choice(CODE_ALPHABET) for _ in range(6))
                if code not in self.rooms:
                    break
            room = Room(code, players, mode)
            self.rooms[code] = room
            return self._claim(room, 'host')

    def join_public(self, players=2, mode='coop'):
        """First arrival hosts the public room; next ones join as clients.
        Full/started public room rotates to a fresh one."""
        with self.lock:
            now = time.time()
            for room in list(self.rooms.values()):
                if not room.public:
                    continue
                claims = room.alive_claims(now)
                if not claims:
                    del self.rooms[room.code]
                    continue
                if room.started or len(claims) >= room.players:
                    continue
                if any(c['role'] == 'host' for c in claims.values()):
                    return self._claim(room, 'client')
            self.public_seq += 1
            code = 'main' if self.public_seq == 1 else f'main-{self.public_seq}'
            while code in self.rooms:
                self.public_seq += 1
                code = f'main-{self.public_seq}'
            room = Room(code, players, mode, public=True)
            self.rooms[code] = room
            return self._claim(room, 'host')

    def join_private(self, code):
        code = str(code or '').strip().upper().replace(' ', '')
        if code and not code.startswith('DN-'):
            code = 'DN-' + code
        with self.lock:
            room = self.rooms.get(code)
            if not room:
                return {'error': 'room_not_found',
                        'hint': 'Комната не найдена. Проверь код или создай свою.'}
            claims = room.alive_claims(time.time())
            if room.started:
                return {'error': 'already_started',
                        'hint': 'Игра уже началась. Создай новую комнату.'}
            if len(claims) >= room.players:
                return {'error': 'room_full',
                        'hint': f'Комната полная ({room.players} игрока).'}
            return self._claim(room, 'client')

    def status(self):
        with self.lock:
            now = time.time()
            rooms = []
            for code, room in list(self.rooms.items()):
                if not room.alive_claims(now) and not room.sessions:
                    del self.rooms[code]
                    continue
                rooms.append(room.info())
            return {'doomnet_rooms': rooms,
                    'doomnet_online': sum(r['online'] for r in rooms)}

    # -- websocket sessions ---------------------------------------------
    def connect(self, code, token, conn):
        """Validate claim; returns Room or None."""
        with self.lock:
            room = self.rooms.get(code)
            if not room or token not in room.claims:
                return None
            room.claims[token]['connected'] = True
            conn.room = room
            conn.token = token
            conn.uid = None
            return room

    def message(self, conn, data):
        """Forward one engine packet inside the room."""
        if len(data) < 8:
            return
        to, frm = struct.unpack('<II', data[:8])
        room = conn.room
        with self.lock:
            room.messages += 1
            if conn.uid is None:
                conn.uid = frm
                room.sessions[frm] = conn
                if frm == 1:
                    room.started = room.started  # host engine is up
            target = room.sessions.get(to)
            if to == 0 and frm == 1:
                return  # host hello, nothing to forward
            if target is not None and target is not conn:
                target.send_binary(data[4:])
            # game launch packet etc. all flow through the same path;
            # mark started once a client talks to host after host hello
            if frm != 1 and to == 1 and len(room.sessions) >= 2:
                room.started = True

    def disconnect(self, conn):
        room = getattr(conn, 'room', None)
        if room is None:
            return
        with self.lock:
            if conn.uid is not None and room.sessions.get(conn.uid) is conn:
                del room.sessions[conn.uid]
            room.claims.pop(getattr(conn, 'token', ''), None)
            # host gone -> room is dead, free the code for a fresh game
            if conn.uid == 1:
                self.rooms.pop(room.code, None)
                for other in list(room.sessions.values()):
                    try:
                        other.close()
                    except Exception:
                        pass
                room.sessions.clear()


# -- minimal RFC6455 server framing (binary, ping/pong, close) ----------
def ws_accept_key(key):
    digest = hashlib.sha1((key + WS_GUID).encode()).digest()
    return base64.b64encode(digest).decode()


def ws_encode(payload, opcode=2):
    head = bytearray([0x80 | opcode])
    n = len(payload)
    if n < 126:
        head.append(n)
    elif n < 65536:
        head.append(126)
        head += struct.pack('>H', n)
    else:
        head.append(127)
        head += struct.pack('>Q', n)
    return bytes(head) + payload


class WSConn:
    """One websocket over a buffered socket file (rfile) + raw socket."""

    def __init__(self, sock, rfile):
        self.sock = sock
        self.rfile = rfile
        self.send_lock = threading.Lock()
        self.room = None
        self.token = ''
        self.uid = None
        self.closed = False

    def send_binary(self, payload):
        with self.send_lock:
            if self.closed:
                return
            try:
                self.sock.sendall(ws_encode(payload, 2))
            except OSError:
                self.closed = True

    def close(self):
        self.closed = True
        try:
            self.sock.shutdown(2)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass

    def _read_exact(self, n):
        data = b''
        while len(data) < n:
            chunk = self.rfile.read(n - len(data))
            if not chunk:
                raise ConnectionError('eof')
            data += chunk
        return data

    def run(self, net):
        frag = b''
        try:
            while not self.closed:
                b0, b1 = self._read_exact(2)
                fin, opcode = b0 & 0x80, b0 & 0x0F
                masked, n = b1 & 0x80, b1 & 0x7F
                if n == 126:
                    n = struct.unpack('>H', self._read_exact(2))[0]
                elif n == 127:
                    n = struct.unpack('>Q', self._read_exact(8))[0]
                if n > 1_000_000:
                    break
                mask = self._read_exact(4) if masked else b''
                payload = self._read_exact(n) if n else b''
                if masked:
                    payload = bytes(c ^ mask[i % 4]
                                    for i, c in enumerate(payload))
                if opcode == 8:            # close
                    break
                if opcode == 9:            # ping -> pong
                    with self.send_lock:
                        self.sock.sendall(ws_encode(payload, 10))
                    continue
                if opcode in (1, 2):
                    frag = payload
                elif opcode == 0:
                    frag += payload
                else:
                    continue
                if fin:
                    net.message(self, frag)
                    frag = b''
        except (ConnectionError, OSError):
            pass
        finally:
            net.disconnect(self)
            self.close()
