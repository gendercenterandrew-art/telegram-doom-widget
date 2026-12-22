import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import bot as game_bot


class FakeApi:
    def __init__(self, widget_ok=True):
        self.calls = []
        self.widget_ok = widget_ok

    def call(self, method, **params):
        self.calls.append((method, params))
        if method == "sendWidget":
            return {"ok": self.widget_ok}
        return {"ok": True}


def msg(text, chat_type="private"):
    return {"update_id": 1, "message": {
        "text": text, "chat": {"id": 42, "type": chat_type}}}


def cb(data):
    return {"update_id": 2, "callback_query": {
        "id": "x", "data": data,
        "message": {"chat": {"id": 42, "type": "private"}}}}


class BotTest(unittest.TestCase):
    def test_name_and_usernames_end_with_bot(self):
        self.assertEqual(game_bot.BOT_NAME, "doom_Telegram_game")
        for u in game_bot.USERNAME_CANDIDATES:
            self.assertTrue(u.endswith("bot"))

    def test_start_has_play_button_widget_mode(self):
        api = FakeApi()
        game_bot.handle_update(msg("/start"), api)
        method, p = api.calls[-1]
        self.assertEqual(method, "sendMessage")
        play = p["reply_markup"]["inline_keyboard"][0][0]
        self.assertIn("DOOM", play["text"])
        self.assertEqual(play["callback_data"], "play")

    def test_start_play_button_mini_app_when_https(self):
        kb = game_bot.start_keyboard("https://example.com/doom/")
        play = kb["inline_keyboard"][0][0]
        # main button = REAL Doom engine page, never Hell Maze
        self.assertEqual(play["web_app"]["url"],
                         "https://example.com/doom/doom.html")
        self.assertNotIn("room=", play["web_app"]["url"])

    def test_play_sends_widget_and_fallback(self):
        api = FakeApi(widget_ok=True)
        game_bot.handle_update(cb("play"), api)
        self.assertIn("sendWidget", [m for m, _ in api.calls])
        api = FakeApi(widget_ok=False)
        game_bot.handle_update(cb("play"), api)
        texts = [p.get("text", "") for m, p in api.calls
                 if m == "sendMessage"]
        self.assertTrue(any("GAME_URL" in t for t in texts))

    def test_server_status_online_and_offline(self):
        ok = game_bot.status_text("http://x", fetch=lambda u: {
            "online": 3, "map": "Hell Maze 16x16", "uptime_sec": 3661,
            "rooms": {"main": 3}})
        self.assertIn("Онлайн всего: <b>3</b>", ok)
        self.assertIn("1 ч 1 мин", ok)

        def boom(u):
            raise OSError("down")
        self.assertIn("недоступен", game_bot.status_text("http://x", boom))

    def test_each_button_opens_its_own_screen(self):
        screens = {}
        for data in ("server", "controls", "menu"):
            api = FakeApi()
            game_bot.handle_update(cb(data), api,
                                   game_url="https://example.com/")
            method, p = api.calls[-1]
            self.assertEqual(method, "sendMessage")
            screens[data] = (p["text"], p["reply_markup"])
        self.assertIn("Серверы Hell Maze", screens["server"][0])
        self.assertIn("Управление", screens["controls"][0])
        self.assertIn("Настоящий DOOM", screens["menu"][0])
        self.assertNotEqual(screens["server"][1], screens["controls"][1])
        self.assertNotEqual(screens["server"][1], screens["menu"][1])
        server_btns = [b["text"] for row in
                       screens["server"][1]["inline_keyboard"] for b in row]
        self.assertTrue(any("Обновить" in t for t in server_btns))
        play = screens["menu"][1]["inline_keyboard"][0][0]
        self.assertEqual(play["web_app"]["url"], "https://example.com/doom.html")

    def test_callback_edits_message_in_place(self):
        api = FakeApi()
        upd = cb("controls")
        upd["callback_query"]["message"]["message_id"] = 7
        game_bot.handle_update(upd, api)
        method, p = api.calls[-1]
        self.assertEqual(method, "editMessageText")
        self.assertEqual(p["message_id"], 7)

    def test_start_has_main_peace_private_and_voice(self):
        kb = game_bot.start_keyboard("https://example.com/",
                                     "https://t.me/hellmaze_voice")
        btns = [b for row in kb["inline_keyboard"] for b in row]
        texts = [b["text"] for b in btns]
        self.assertTrue(any("Hell Maze: со всеми" in t for t in texts))
        self.assertTrue(any("Hell Maze №2" in t for t in texts))
        self.assertTrue(any("Приватный" in t for t in texts))
        voice = next(b for b in btns if "Голосовой" in b["text"])
        self.assertEqual(voice["url"], "https://t.me/hellmaze_voice")
        play = btns[0]
        self.assertIn("Настоящий DOOM", play["text"])
        self.assertTrue(play["web_app"]["url"].endswith("/doom.html"))
        hell = next(b for b in btns if "Hell Maze: со всеми" in b["text"])
        self.assertIn("room=main", hell["web_app"]["url"])
        peace = next(b for b in btns if "Hell Maze №2" in b["text"])
        self.assertIn("room=peace", peace["web_app"]["url"])

    def test_join_by_friend_code_and_deep_link(self):
        for text in ("/join HM-ABC123", "HM-ABC123", "/start priv_ABC123"):
            api = FakeApi()
            game_bot.handle_update(msg(text), api,
                                   game_url="https://example.com/")
            method, p = api.calls[-1]
            btn = p["reply_markup"]["inline_keyboard"][0][0]
            self.assertIn("room=ABC123", btn["web_app"]["url"], text)

    def test_private_create_callback_shows_code(self):
        import unittest.mock as mock
        api = FakeApi()
        upd = cb("private_create")
        upd["callback_query"]["from"] = {"first_name": "Law"}
        with mock.patch.object(game_bot, "create_private", return_value={
                "code": "ABC123", "invite_code": "HM-ABC123",
                "owner_token": "tok123"}):
            game_bot.handle_update(upd, api,
                                   game_url="https://example.com/")
        method, p = api.calls[-1]
        self.assertIn("HM-ABC123", p["text"])
        btn = p["reply_markup"]["inline_keyboard"][0][0]
        self.assertIn("room=ABC123", btn["web_app"]["url"])
        self.assertIn("owner=tok123", btn["web_app"]["url"])

    def test_group_chats_ignored(self):
        api = FakeApi()
        self.assertIsNone(game_bot.handle_update(
            msg("/start", "group"), api))
        self.assertEqual(api.calls, [])


if __name__ == "__main__":
    unittest.main()
