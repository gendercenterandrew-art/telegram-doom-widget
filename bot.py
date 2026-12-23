#!/usr/bin/env python3
"""doom_Telegram_game — настоящий DOOM (doomgeneric+Freedoom) основной
кнопкой, Hell Maze — отдельная подписанная мини-игра. Pure stdlib.

/start -> big Играть button (Mini App web_app when GAME_URL is https,
otherwise the in-message HTML widget via sendWidget with honest
fallback), main-server status, controls help.

Env (.env next to this file, see .env.example):
  BOT_TOKEN   from @BotFather (never commit it), or
  TELEGRAM_CONNECTOR  Muse connector id (token in secure store,
                      requests carry a raw hsurr: surrogate)
  GAME_URL    public HTTPS URL of index.html (Mini App), optional
  SERVER_URL  base URL of server.py for status, default http://127.0.0.1:8766
  VOICE_CHAT_URL  Telegram group/conference link for voice chat, optional
Run: python3 bot.py     Setup once: python3 setup_bot.py
"""
import http.client
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
BOT_NAME = "doom_Telegram_game"
USERNAME_CANDIDATES = ("doom_telegram_game_bot", "doomtelegramgame_bot")

WELCOME = (
    "🔥 <b>DOOM</b> — настоящий движок Doom в Telegram\n\n"
    "▶ <b>Настоящий DOOM</b> — doomgeneric (открытый код id Software) "
    "+ Freedoom: настоящие уровни, оружие, монстры, ключи и боссы.\n\n"
    "Отдельно: <b>Hell Maze</b> — наша мультиплеерная мини-игра "
    "(не Doom): сервер №1 со всеми, №2 мирный, приватный по коду.\n\n"
    "Жми «Настоящий DOOM» 👇"
)
CONTROLS = (
    "⚙️ <b>Управление DOOM</b>\n\n"
    "• 📱 Джойстик слева — движение, свайп по экрану — взгляд, "
    "большая кнопка ОГОНЬ справа; всё одновременно\n"
    "• 🚪 Действие — двери, 🏃 — бег, цифры — оружие\n"
    "• ⌨️ Стрелки/WASD — движение, Ctrl — огонь, пробел — действие, "
    "Shift — бег, 1–7 — оружие, Tab — карта, Esc — меню"
)
ABOUT = (
    "ℹ️ <b>Настоящий DOOM</b>: движок doomgeneric (открытый код "
    "id Software, GPL) в WebAssembly + Freedoom — свободный WAD (BSD), "
    "коммерческие ассеты id не используются.\n"
    "<b>Hell Maze</b> — отдельная наша мультиплеерная мини-игра, не Doom.\n"
    "Открытый код: github.com/gendercenterandrew-art/telegram-doom-widget"
)


def load_env(path=None):
    path = pathlib.Path(path or ROOT / ".env")
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise RuntimeError("redirect refused on authenticated request")


class Api:
    """Token mode (self-host) or Muse connector mode: token lives in
    the secure store, each request carries a fresh hsurr: surrogate in
    the /bot{} path segment. Surrogate must stay raw, never URL-quoted,
    or the swap breaks and Telegram returns 404."""

    def __init__(self, token="", connector=""):
        self.token = token
        self.connector = connector.strip()
        self._entry_fn = None
        if not self.token and not self.connector:
            raise ValueError("BOT_TOKEN empty and no connector set")

    def url(self, method):
        if not self.connector:
            return f"https://api.telegram.org/bot{self.token}/{method}"
        if self._entry_fn is None:
            bin_dir = os.environ.get(
                "DYNAMIC_CREDENTIALS_BIN",
                "/opt/muse/skills/custom-connector-setup/bin")
            if bin_dir not in sys.path:
                sys.path.insert(0, bin_dir)
            from dynamic_credentials import dynamic_credential_entry
            self._entry_fn = dynamic_credential_entry
        entry = self._entry_fn(self.connector)
        if entry.get("placement") != {"url_path_segment": "/bot{}"}:
            raise RuntimeError(
                f"unexpected credential placement: {entry.get('placement')!r}")
        return f"https://api.telegram.org/bot{entry['surrogate']}/{method}"

    def _open(self, req):
        opener = urllib.request.build_opener(_NoRedirect())
        try:
            with opener.open(req, timeout=35) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read() or b'{"ok":false}')
        except (urllib.error.URLError, http.client.HTTPException,
                OSError, ValueError) as e:
            # RemoteDisconnected & friends are not URLError: uncaught
            # they would kill polling instead of triggering its retry.
            return {"ok": False, "description": f"network error: {e}"}

    def call(self, method, **params):
        req = urllib.request.Request(
            self.url(method),
            data=json.dumps(params).encode(),
            headers={"Content-Type": "application/json"})
        return self._open(req)

    def call_multipart(self, method, body, content_type):
        req = urllib.request.Request(
            self.url(method), data=body,
            headers={"Content-Type": content_type})
        return self._open(req)


def api_from_env():
    return Api(os.environ.get("BOT_TOKEN", ""),
               os.environ.get("TELEGRAM_CONNECTOR", ""))


def room_url(game_url, room="", owner_token=""):
    if not game_url.startswith("https://"):
        return ""
    sep = "&" if "?" in game_url else "?"
    url = game_url + sep + "room=" + room if room else game_url
    if owner_token:
        url += "&owner=" + owner_token
    return url


def doom_url(game_url):
    """Real DOOM page under GAME_URL (launcher root or gateway /doom/)."""
    if not game_url.startswith("https://"):
        return ""
    base = game_url.split("?")[0].rstrip("/")
    if base.endswith("doom.html"):
        return base
    if base.endswith("index.html"):
        base = base[: -len("index.html")].rstrip("/")
    return base + "/doom.html"


def play_button(game_url="", label="▶ Настоящий DOOM", room="",
                owner_token=""):
    # room="" is the main action: the REAL Doom engine, never Hell Maze.
    url = room_url(game_url, room, owner_token) if room else doom_url(game_url)
    return ({"text": label, "web_app": {"url": url}}
            if url else {"text": label, "callback_data": "play"})


def voice_button(voice_url=""):
    return ({"text": "🎙 Голосовой чат сервера", "url": voice_url}
            if voice_url.startswith("https://t.me/") else None)


def sibling_url(game_url, path):
    """Gateway sibling page (../duo/) derived from GAME_URL .../doom/."""
    if not game_url.startswith("https://"):
        return ""
    base = game_url.split("?")[0].rstrip("/")
    if base.endswith("/doom"):
        base = base[: -len("/doom")]
    return base + path


def page_button(game_url, label, path):
    url = sibling_url(game_url, path)
    return ({"text": label, "web_app": {"url": url}}
            if url else {"text": label, "callback_data": "play"})


def start_keyboard(game_url="", voice_url=""):
    return {"inline_keyboard": [
        [play_button(game_url, "▶ Настоящий DOOM")],
        [page_button(game_url, "🧪 DOOM онлайн вдвоём (тест)", "/doom/doomnet.html"),
         page_button(game_url, "🔥💧 Огонь и вода вдвоём", "/duo/")],
        [play_button(game_url, "🌐 Hell Maze: со всеми (мини-игра)", "main")],
        [play_button(game_url, "🕊 Hell Maze №2 — мирный", "peace"),
         {"text": "🔐 Приватный Hell Maze", "callback_data": "private"}],
        [{"text": "🌐 Серверы Hell Maze", "callback_data": "server"},
         {"text": "⚙️ Управление", "callback_data": "controls"}],
        *([[voice_button(voice_url)]] if voice_button(voice_url) else []),
        [{"text": "ℹ️ Об игре", "callback_data": "about"}],
    ]}


PRIVATE_TEXT = (
    "🔐 <b>Приватный сервер</b>\n\n"
    "Создай свой сервер — получишь код приглашения. Друзья вводят код "
    "здесь или в игре и попадают только к тебе. Сервер живёт, пока ты "
    "его не закроешь, и переживает перезапуск.\n\n"
    "Есть код друга? Отправь его сообщением, например <code>HM-ABC123</code>, "
    "или команда <code>/join HM-ABC123</code>."
)


def private_keyboard(game_url=""):
    return {"inline_keyboard": [
        [{"text": "➕ Создать свой сервер", "callback_data": "private_create"}],
        [{"text": "🕊 Создать мирный сервер", "callback_data": "private_create_peace"}],
        [{"text": "🏠 Меню", "callback_data": "menu"}],
    ]}


def create_private(server_url, owner, mode="combat", opener=urllib.request.urlopen):
    req = urllib.request.Request(
        server_url.rstrip("/") + "/api/private/create",
        data=json.dumps({"owner": owner, "mode": mode}).encode(),
        headers={"Content-Type": "application/json"})
    with opener(req, timeout=5) as r:
        return json.loads(r.read())


def server_keyboard(game_url=""):
    """Own screen: refresh status or jump straight into the game."""
    return {"inline_keyboard": [
        [play_button(game_url, "▶ Настоящий DOOM")],
        [play_button(game_url, "🌐 Hell Maze: со всеми (мини-игра)", "main")],
        [play_button(game_url, "🕊 Hell Maze №2 — мирный", "peace"),
         {"text": "🔐 Приватный Hell Maze", "callback_data": "private"}],
        [{"text": "🔄 Обновить статус", "callback_data": "server"},
         {"text": "🏠 Меню", "callback_data": "menu"}],
    ]}


def controls_keyboard(game_url=""):
    return {"inline_keyboard": [
        [play_button(game_url)],
        [{"text": "🌐 Главный сервер", "callback_data": "server"},
         {"text": "🏠 Меню", "callback_data": "menu"}],
    ]}


def back_keyboard(game_url=""):
    return {"inline_keyboard": [
        [play_button(game_url)],
        [{"text": "🏠 Меню", "callback_data": "menu"}],
    ]}


def fetch_status(server_url, opener=urllib.request.urlopen):
    with opener(server_url.rstrip("/") + "/api/status", timeout=5) as r:
        return json.loads(r.read())


def status_text(server_url, fetch=fetch_status):
    try:
        s = fetch(server_url)
    except Exception:
        return ("🌐 <b>Серверы Hell Maze</b>\n\nСервер сейчас недоступен. "
                "Попробуй чуть позже или играй в одиночную версию "
                "кнопкой «Настоящий DOOM».")
    up = int(s.get("uptime_sec", 0))
    rooms = s.get("rooms") or {}
    import html as _h
    lines = ["🌐 <b>Серверы Hell Maze</b> — работают всегда", "",
             f"👥 Онлайн всего: <b>{s.get('online', 0)}</b>",
             f"🗺 Карта: {s.get('map', 'Hell Maze')}",
             f"⏱ Аптайм: {up // 3600} ч {(up % 3600) // 60} мин", ""]
    for srv in s.get("servers") or []:
        lines.append(f"{_h.escape(str(srv.get('title', srv.get('id'))))} — "
                     f"онлайн {srv.get('online', 0)}")
    if not s.get("servers") and rooms:
        lines.append("Комнаты: " + ", ".join(
            f"{r} — {n}" for r, n in sorted(rooms.items())))
    players = s.get("players") or {}
    names = [n for room in sorted(players) for n in players[room]]
    if names:
        import html as _html
        lines.append("🎮 Сейчас играют: " + ", ".join(
            _html.escape(str(n)) for n in names[:20]))
    lines += ["", "№1 и №2 — без кода. 🔐 Приватный — по коду друга."]
    return "\n".join(lines)


def send_widget(api, chat_id):
    html = (ROOT / "widget.html").read_text(encoding="utf-8")
    res = api.call("sendWidget", chat_id=chat_id, html=html,
                   caption="🔥 Hell Maze")
    if not res.get("ok"):
        api.call("sendMessage", chat_id=chat_id, parse_mode="HTML",
                 text="Виджеты Telegram пока не включил для этого бота, "
                      "а публичный адрес игры ещё не настроен. "
                      "Администратору: задай GAME_URL (HTTPS) в .env — "
                      "и кнопка «Играть» откроет Mini App с "
                      "мультиплеером.")
    return res


def handle_update(update, api, game_url="", server_url="http://127.0.0.1:8766", voice_url=""):
    msg = update.get("message") or {}
    cb = update.get("callback_query") or {}
    if cb:
        chat_id = cb["message"]["chat"]["id"]
        message_id = cb["message"].get("message_id")
        api.call("answerCallbackQuery", callback_query_id=cb["id"])
        data = cb.get("data", "")
        if data == "play":
            return send_widget(api, chat_id)
        if data in ("private_create", "private_create_peace"):
            mode = "peace" if data.endswith("_peace") else "combat"
            owner = ((cb.get("from") or {}).get("first_name")
                     or (cb.get("from") or {}).get("username") or "Игрок")
            try:
                created = create_private(server_url, owner, mode)
            except Exception:
                created = {}
            if not created.get("code"):
                text = "🔐 Не удалось создать сервер. Попробуй чуть позже."
                kb = private_keyboard(game_url)
            else:
                code = created["invite_code"]
                kind = "🕊 мирный" if mode == "peace" else "🔥 боевой"
                text = (f"🔐 <b>Твой приватный сервер готов</b> ({kind})\n\n"
                        f"Код приглашения: <code>{code}</code>\n\n"
                        "Поделись кодом с друзьями: они отправят его этому "
                        "боту или введут в игре (⚙️ Меню → Приватный сервер). "
                        "Ты владелец: в игре за кнопкой ⚙️ Меню можно "
                        "закрыть сервер или сменить режим.")
                kb = {"inline_keyboard": [
                    [play_button(game_url, "🔐 Играть на своём сервере",
                                 created["code"], created["owner_token"])],
                    [{"text": "🏠 Меню", "callback_data": "menu"}]]}
            if message_id:
                res = api.call("editMessageText", chat_id=chat_id,
                               message_id=message_id, text=text,
                               parse_mode="HTML", reply_markup=kb)
                if res.get("ok"):
                    return res
            return api.call("sendMessage", chat_id=chat_id, text=text,
                            parse_mode="HTML", reply_markup=kb)
        screens = {
            "server": (status_text(server_url), server_keyboard(game_url)),
            "private": (PRIVATE_TEXT, private_keyboard(game_url)),
            "controls": (CONTROLS, controls_keyboard(game_url)),
            "about": (ABOUT, back_keyboard(game_url)),
            "menu": (WELCOME, start_keyboard(game_url, voice_url)),
        }
        text, keyboard = screens.get(data, screens["menu"])
        # Edit the same message so each button visibly opens its own
        # screen instead of re-sending the main menu.
        if message_id:
            res = api.call("editMessageText", chat_id=chat_id,
                           message_id=message_id, text=text,
                           parse_mode="HTML", reply_markup=keyboard)
            if res.get("ok"):
                return res
        return api.call("sendMessage", chat_id=chat_id, text=text,
                        parse_mode="HTML", reply_markup=keyboard)
    text = (msg.get("text") or "").strip()
    chat_id = (msg.get("chat") or {}).get("id")
    if chat_id is None or msg.get("chat", {}).get("type") != "private":
        return None
    code = ""
    if text.startswith("/join"):
        code = text[5:].strip()
    elif text.startswith("/start priv_"):
        code = text[len("/start priv_"):].strip()
    elif text.upper().startswith("HM-") and len(text) <= 20:
        code = text.strip()
    if code:
        clean = code.upper().replace("HM-", "")
        kb = {"inline_keyboard": [
            [play_button(game_url, "🔐 Подключиться к серверу друга", clean)],
            [{"text": "🏠 Меню", "callback_data": "menu"}]]}
        return api.call(
            "sendMessage", chat_id=chat_id, parse_mode="HTML",
            text=(f"🔐 Приватный сервер друга, код <code>HM-{clean}</code>.\n"
                  "Жми кнопку — попадёшь прямо к друзьям."),
            reply_markup=kb)
    if text.startswith(("/start", "/play", "/menu")):
        return api.call("sendMessage", chat_id=chat_id, text=WELCOME,
                        parse_mode="HTML",
                        reply_markup=start_keyboard(game_url, voice_url))
    if text.startswith("/private"):
        return api.call("sendMessage", chat_id=chat_id, text=PRIVATE_TEXT,
                        parse_mode="HTML",
                        reply_markup=private_keyboard(game_url))
    if text.startswith("/server"):
        return api.call("sendMessage", chat_id=chat_id,
                        text=status_text(server_url), parse_mode="HTML",
                        reply_markup=server_keyboard(game_url))
    if text.startswith("/controls"):
        return api.call("sendMessage", chat_id=chat_id, text=CONTROLS,
                        parse_mode="HTML",
                        reply_markup=controls_keyboard(game_url))
    return api.call("sendMessage", chat_id=chat_id,
                    text="Жми /start — там кнопка «Настоящий DOOM» 🔥")


def main():
    load_env()
    if not os.environ.get("BOT_TOKEN") and \
            not os.environ.get("TELEGRAM_CONNECTOR"):
        raise SystemExit("BOT_TOKEN не задан: скопируй .env.example в "
                         ".env и впиши токен из @BotFather "
                         "(или задай TELEGRAM_CONNECTOR)")
    api = api_from_env()
    game_url = os.environ.get("GAME_URL", "")
    server_url = os.environ.get("SERVER_URL", "http://127.0.0.1:8766")
    voice_url = os.environ.get("VOICE_CHAT_URL", "")
    me = api.call("getMe")
    print("bot:", (me.get("result") or {}).get("username"), flush=True)
    offset = 0
    while True:
        try:
            res = api.call("getUpdates", offset=offset, timeout=30)
        except Exception as e:  # network hiccup: keep polling
            print("poll error:", e, flush=True)
            time.sleep(5)
            continue
        if not res.get("ok"):
            print("poll not ok:", res.get("description"), flush=True)
            time.sleep(5)
            continue
        for upd in res.get("result", []):
            offset = upd["update_id"] + 1
            try:
                handle_update(upd, api, game_url, server_url, voice_url)
            except Exception as e:
                print("update error:", e, flush=True)


if __name__ == "__main__":
    main()
