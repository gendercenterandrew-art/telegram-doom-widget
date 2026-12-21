"""Main-server multiplayer: two clients see/shoot/chat with each other."""
import json
import pathlib
import sys
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import server as srv  # noqa: E402


class WorldTests(unittest.TestCase):
    def test_two_players_main_world_see_and_shoot(self):
        w = srv.World()
        a = w.join('Анна')            # default: main public world
        b = w.join('Борис')
        self.assertEqual(a['room'], 'main')
        st = w.update(a['id'], 'main', a['x'], a['y'], 0)
        names = {p['name'] for p in st['players']}
        self.assertEqual(names, {'Анна', 'Борис'})
        self.assertEqual(st['online'], 2)
        # place Boris right in front of Anna, Anna shoots
        pa = w.rooms['main'][a['id']]
        pb = w.rooms['main'][b['id']]
        pa['x'], pa['y'], pa['a'] = 1.5, 1.5, 0.0
        pb['x'], pb['y'] = 3.5, 1.5
        st = w.update(a['id'], 'main', 1.5, 1.5, 0.0, shoot=True)
        self.assertEqual(st['hit']['name'], 'Борис')
        boris = next(p for p in st['players'] if p['name'] == 'Борис')
        self.assertEqual(boris['hp'], 100 - srv.SHOT_DAMAGE)

    def test_kill_score_respawn_and_chat(self):
        w = srv.World()
        a, b = w.join('A'), w.join('B')
        pa, pb = w.rooms['main'][a['id']], w.rooms['main'][b['id']]
        pa['x'], pa['y'], pa['a'] = 1.5, 1.5, 0.0
        pb['x'], pb['y'], pb['hp'] = 3.5, 1.5, 10
        st = w.update(a['id'], 'main', 1.5, 1.5, 0.0, shoot=True)
        self.assertTrue(st['hit']['kill'])
        self.assertEqual(st['my_score'], 100)
        st = w.say(b['id'], 'main', 'хороший выстрел!')
        self.assertEqual(st['chat'][-1]['text'], 'хороший выстрел!')

    def test_private_room_is_separate_option(self):
        w = srv.World()
        w.join('Main1')
        created = w.create_private(owner='Друг')
        code = created['code']
        p = w.join('Priv', room=created['invite_code'])  # HM-XXXXXX works
        self.assertEqual(p['room'], code)
        st = w.update(p['id'], code, p['x'], p['y'], 0)
        self.assertEqual(st['online'], 1)
        self.assertEqual(w.status()['online'], 2)

    def test_peace_server_no_damage(self):
        w = srv.World()
        a, b = w.join('A', 'peace'), w.join('B', 'peace')
        pa, pb = w.rooms['peace'][a['id']], w.rooms['peace'][b['id']]
        pa['x'], pa['y'], pa['a'] = 1.5, 1.5, 0.0
        pb['x'], pb['y'] = 3.5, 1.5
        st = w.update(a['id'], 'peace', 1.5, 1.5, 0.0, shoot=True)
        self.assertTrue(st['hit']['peaceful'])
        self.assertEqual(st['mode'], 'peace')
        boris = next(p for p in st['players'] if p['name'] == 'B')
        self.assertEqual(boris['hp'], 100)
        st = w.say(b['id'], 'peace', 'всем привет, без стрельбы')
        self.assertEqual(st['chat'][-1]['text'], 'всем привет, без стрельбы')

    def test_private_owner_close_mode_and_unknown_code(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'priv.json')
            w = srv.World(path)
            created = w.create_private(title='Сервер Лоу', owner='Law')
            code, token = created['code'], created['owner_token']
            self.assertEqual(w.join('X', 'HM-ZZZZZZ').get('error'),
                             'unknown_code')
            # registry survives restart
            w2 = srv.World(path)
            self.assertIn(code, w2.private)
            self.assertEqual(w2.join('Гость', code)['room'], code)
            # only owner can change mode / close
            self.assertEqual(w2.set_private_mode(code, 'bad', 'peace')
                             .get('error'), 'not_owner')
            ok = w2.set_private_mode(code, token, 'peace')
            self.assertEqual(ok['server']['mode'], 'peace')
            self.assertTrue(w2.close_private(code, token)['ok'])
            self.assertEqual(w2.join('Гость', code).get('error'),
                             'unknown_code')

    def test_status_lists_three_kinds_of_servers(self):
        w = srv.World()
        w.join('A')
        w.join('B', 'peace')
        w.create_private(owner='Друг')
        st = w.status()
        ids = [x['id'] for x in st['servers']]
        self.assertEqual(ids[:2], ['main', 'peace'])
        self.assertEqual(st['private_count'], 1)
        self.assertIn('voice_chat_url', st)

    def test_no_teleport_through_walls(self):
        w = srv.World()
        a = w.join('Cheater')
        st = w.update(a['id'], 'main', 14.5, 14.5, 0)
        me = next(p for p in st['players'] if p['id'] == a['id'])
        self.assertLess(me['x'], 3)


class HttpTests(unittest.TestCase):
    def test_two_http_clients_and_status(self):
        srv.WORLD = srv.World()  # in-memory, no registry file in tests
        httpd = ThreadingHTTPServer(('127.0.0.1', 0), srv.Handler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            def post(path, body):
                req = urllib.request.Request(
                    f'http://127.0.0.1:{port}{path}',
                    data=json.dumps(body).encode(),
                    headers={'Content-Type': 'application/json'})
                return json.loads(urllib.request.urlopen(req, timeout=5).read())
            a = post('/api/join', {'name': 'HTTP-Анна'})
            b = post('/api/join', {'name': 'HTTP-Борис'})
            st = post('/api/update', {'id': a['id'], 'room': 'main',
                                      'x': a['x'], 'y': a['y'], 'a': 0})
            self.assertGreaterEqual(st['online'], 2)
            status = json.loads(urllib.request.urlopen(
                f'http://127.0.0.1:{port}/api/status', timeout=5).read())
            self.assertIn('online', status)
            page = urllib.request.urlopen(
                f'http://127.0.0.1:{port}/server.html', timeout=5).read()
            self.assertIn('Сервер №2'.encode(), page)
            post('/api/leave', {'id': a['id'], 'room': 'main'})
            post('/api/leave', {'id': b['id'], 'room': 'main'})
            created = post('/api/private/create', {'owner': 'HTTP-Друг'})
            guest = post('/api/join', {'name': 'Гость',
                                       'room': created['invite_code']})
            self.assertEqual(guest['room'], created['code'])
            peace = post('/api/join', {'name': 'Мирный', 'room': 'peace'})
            self.assertEqual(peace['server']['mode'], 'peace')
        finally:
            httpd.shutdown()


if __name__ == '__main__':
    unittest.main()
