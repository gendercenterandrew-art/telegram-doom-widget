import pathlib
import struct
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from doomnet_router import DoomNet, ws_accept_key, ws_encode  # noqa: E402


class FakeConn:
    def __init__(self):
        self.sent = []
        self.closed = False
        self.room = None
        self.token = ''
        self.uid = None

    def send_binary(self, payload):
        self.sent.append(payload)

    def close(self):
        self.closed = True


def pkt(to, frm, payload=b'x'):
    return struct.pack('<II', to, frm) + payload


class DoomNetTest(unittest.TestCase):
    def test_public_host_then_client_then_rotate(self):
        net = DoomNet()
        host = net.join_public(players=2)
        self.assertEqual(host['role'], 'host')
        client = net.join_public(players=2)
        self.assertEqual(client['role'], 'client')
        self.assertEqual(client['code'], host['code'])
        third = net.join_public(players=2)   # full -> new public room
        self.assertEqual(third['role'], 'host')
        self.assertNotEqual(third['code'], host['code'])

    def test_private_code_join_and_full(self):
        net = DoomNet()
        host = net.create_private(players=2, mode='deathmatch')
        self.assertTrue(host['code'].startswith('DN-'))
        self.assertEqual(host['mode'], 'deathmatch')
        client = net.join_private(host['code'][3:].lower())
        self.assertEqual(client['role'], 'client')
        self.assertEqual(net.join_private(host['code'])['error'], 'room_full')
        self.assertEqual(net.join_private('DN-ZZZZZZ')['error'],
                         'room_not_found')

    def test_players_clamped_to_engine_limit(self):
        net = DoomNet()
        self.assertEqual(net.create_private(players=10)['players'], 4)
        self.assertEqual(net.create_private(players=1)['players'], 2)

    def test_packet_forwarding_and_host_disconnect(self):
        net = DoomNet()
        host = net.create_private(players=2)
        client = net.join_private(host['code'])
        hc, cc = FakeConn(), FakeConn()
        self.assertIsNotNone(net.connect(host['code'], host['token'], hc))
        self.assertIsNotNone(net.connect(host['code'], client['token'], cc))
        self.assertIsNone(net.connect(host['code'], 'bad-token', FakeConn()))
        net.message(hc, pkt(0, 1, b''))          # host hello
        net.message(cc, pkt(1, 4242, b'join'))   # client -> host
        self.assertEqual(hc.sent, [struct.pack('<I', 4242) + b'join'])
        net.message(hc, pkt(4242, 1, b'launch'))  # host -> client
        self.assertEqual(cc.sent, [struct.pack('<I', 1) + b'launch'])
        net.message(cc, pkt(9999, 4242, b'lost'))  # unknown uid dropped
        self.assertEqual(len(cc.sent), 1)
        net.disconnect(hc)                        # host gone -> room dead
        self.assertTrue(cc.closed)
        self.assertEqual(net.join_private(host['code'])['error'],
                         'room_not_found')

    def test_ws_framing(self):
        self.assertEqual(
            ws_accept_key('dGhlIHNhbXBsZSBub25jZQ=='),
            's3pPLMBiTxaQ9kYGzzhZRbK+xOo=')
        self.assertEqual(ws_encode(b'hi'), b'\x82\x02hi')
        self.assertEqual(ws_encode(b'x' * 200)[:4],
                         b'\x82\x7e\x00\xc8')


if __name__ == '__main__':
    unittest.main()
