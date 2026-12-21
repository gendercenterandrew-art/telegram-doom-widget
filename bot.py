#!/usr/bin/env python3
"""doom_Telegram_game — Telegram bot for Hell Maze. Pure stdlib.

/start -> big Играть button (Mini App web_app when GAME_URL is https,
otherwise the in-message HTML widget via sendWidget with honest
fallback), main-server status, controls help.

Env (.env next to this file, see .env.example):
  BOT_TOKEN   from @BotFather (never commit it)
  GAME_URL    public HTTPS URL of index.html (Mini App), optional
  SERVER_URL  base URL of server.py for status, default http://127.0.0.1:8766
Run: python3 bot.py     Setup once: python3 setup_bot.py
"""
import json
import os
import pathlib
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
BOT_NAME = "doom_Telegram_game"
USERNAME_CANDIDATES = ("doom_telegram_game_bot", "doomtelegramgame_bot")

WELCOME = (
    "🔥 <b>doom_Telegram_game</b> — Hell Maze\n\n"
    "Ретро-шутер в духе 90-х прямо в Telegram: лабиринт, демоны, "
    "оружие, миникарта. На главном сервере играешь вместе с другими "
    "игроками — видите друг друга, чат, счёт.\n\n"
    "Жми «Играть» 👇"
)
CONTROLS = (
    "⚙️ <b>Управление</b> (меняется в игре, сохраняется)\n\n"
    "• Кнопки / джойстик / свайп-поворот\n"
    "• Автогонь, чувствительность, раскладка для левши\n"
    "• На компьютере: WASD + стрелки + мышь, клик/пробел — огонь"
)
ABOUT = (
    "ℹ️ <b>Hell Maze</b> — собственный ретро-шутер, не DOOM и без "
    "ассетов DOOM: всё рисуется кодом. Открытый код: "
    "github.com/gendercenterandrew-art/telegram-doom-widget"
)


def load_env(path=None):
    path = pathlib.Path(path or ROOT / ".env")
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


class Api:
    def __init__(self, token):
        self.token = token

    def call(self, method, **params):
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{self.token}/{method}",
            data=json.dumps(params).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=35) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read() or b'{"ok":false}')


def start_keyboard(game_url=""):
    play = ({"text": "🔥 Играть", "web_app": {"url": game_url}}
            if game_url.startswith("https://")
            else {"text": "🔥 Играть", "callback_data": "play"})
    return {"inline_keyboard": [
        [play],
        [{"text": "🌐 Главный сервер", "callback_data": "server"},
         {"text": "⚙️ Управление", "callback_data": "controls"}],
        [{"text": "ℹ️ Об игре", "callback_data": "about"}],
    ]}


def fetch_status(server_url, opener=urllib.request.urlopen):
    with opener(server_url.rstrip("/") + "/api/status", timeout=5) as r:
        return json.loads(r.read())


def status_text(server_url, fetch=fetch_status):
    try:
        s = fetch(server_url)
    except Exception:
        return ("🌐 <b>Главный сервер</b>\n\nСервер сейчас недоступен. "
                "Попробуй чуть позже или играй в одиночную версию "
                "кнопкой «Играть».")
    up = int(s.get("uptime_sec", 0))
    rooms = s.get("rooms") or {}
    lines = ["🌐 <b>Главный сервер Hell Maze</b> — работает всегда", "",
             f"👥 Онлайн: <b>{s.get('online', 0)}</b>",
             f"🗺 Карта: {s.get('map', 'Hell Maze')}",
             f"⏱ Аптайм: {up // 3600} ч {(up % 3600) // 60} мин"]
    if rooms:
        lines.append("Комнаты: " + ", ".join(
            f"{r} — {n}" for r, n in sorted(rooms.items())))
    lines += ["", "Заход без кода: «Играть» → «🌐 Играть со всеми»."]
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


def handle_update(update, api, game_url="", server_url="http://127.0.0.1:8766"):
    msg = update.get("message") or {}
    cb = update.get("callback_query") or {}
    if cb:
        chat_id = cb["message"]["chat"]["id"]
        api.call("answerCallbackQuery", callback_query_id=cb["id"])
        data = cb.get("data", "")
        if data == "play":
            return send_widget(api, chat_id)
        text = {"server": status_text(server_url), "controls": CONTROLS,
                "about": ABOUT}.get(data, WELCOME)
        return api.call("sendMessage", chat_id=chat_id, text=text,
                        parse_mode="HTML",
                        reply_markup=start_keyboard(game_url))
    text = (msg.get("text") or "").strip()
    chat_id = (msg.get("chat") or {}).get("id")
    if chat_id is None or msg.get("chat", {}).get("type") != "private":
        return None
    if text.startswith(("/start", "/play", "/menu")):
        return api.call("sendMessage", chat_id=chat_id, text=WELCOME,
                        parse_mode="HTML",
                        reply_markup=start_keyboard(game_url))
    if text.startswith("/server"):
        return api.call("sendMessage", chat_id=chat_id,
                        text=status_text(server_url), parse_mode="HTML",
                        reply_markup=start_keyboard(game_url))
    if text.startswith("/controls"):
        return api.call("sendMessage", chat_id=chat_id, text=CONTROLS,
                        parse_mode="HTML")
    return api.call("sendMessage", chat_id=chat_id,
                    text="Жми /start — там кнопка «Играть» 🔥")


def main():
    load_env()
    token = os.environ.get("BOT_TOKEN", "")
    if not token:
        raise SystemExit("BOT_TOKEN не задан: скопируй .env.example в "
                         ".env и впиши токен из @BotFather")
    api = Api(token)
    game_url = os.environ.get("GAME_URL", "")
    server_url = os.environ.get("SERVER_URL", "http://127.0.0.1:8766")
    me = api.call("getMe")
    print("bot:", (me.get("result") or {}).get("username"), flush=True)
    offset = 0
    while True:
        try:
            res = api.call("getUpdates", offset=offset, timeout=30)
        except Exception as e:  # network hiccup: keep polling
            print("poll error:", e, flush=True)
            continue
        for upd in res.get("result", []):
            offset = upd["update_id"] + 1
            try:
                handle_update(upd, api, game_url, server_url)
            except Exception as e:
                print("update error:", e, flush=True)


if __name__ == "__main__":
    main()
