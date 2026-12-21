#!/usr/bin/env python3
"""One-time setup for doom_Telegram_game: commands, descriptions
RU/EN, avatar (assets/avatar.png, drawn by assets/make_avatar.py).
Needs BOT_TOKEN in .env. Run: python3 setup_bot.py"""
import json
import os
import pathlib
import urllib.request

import bot as game_bot

ROOT = pathlib.Path(__file__).resolve().parent
COMMANDS = {
    "ru": [("start", "🔥 Играть в Hell Maze"),
           ("server", "🌐 Серверы: №1 со всеми, №2 мирный"),
           ("private", "🔐 Свой приватный сервер по коду"),
           ("join", "🔐 Подключиться по коду друга"),
           ("controls", "⚙️ Управление")],
    "en": [("start", "🔥 Play Hell Maze"),
           ("server", "🌐 Servers: #1 everyone, #2 peaceful"),
           ("private", "🔐 Your private server by code"),
           ("join", "🔐 Join with a friend's code"),
           ("controls", "⚙️ Controls")],
}
DESCRIPTION = {
    "ru": "🔥 Hell Maze — ретро-шутер в Telegram. Лабиринт, демоны, "
          "сервер №1 — играть со всеми, №2 — мирный, приватный по коду. "
          "Крест, одна кнопка огня, свайп, клавиатура.",
    "en": "🔥 Hell Maze — a retro shooter inside Telegram. Maze, "
          "demons, one main multiplayer server: play with everyone, "
          "chat and score. Controls: buttons, joystick or swipe.",
}
SHORT = {"ru": "🔥 Ретро-шутер в Telegram + мультиплеерный сервер",
         "en": "🔥 Retro shooter in Telegram + multiplayer server"}


def set_avatar(api):
    path = ROOT / "assets" / "avatar.png"
    if not path.exists():
        print("avatar: assets/avatar.png нет — python3 assets/make_avatar.py")
        return
    boundary = "hellmaze-boundary"
    photo = json.dumps({"type": "static", "photo": "attach://photo"})
    body = (f"--{boundary}\r\nContent-Disposition: form-data; "
            f"name=\"photo\"\r\n\r\n{photo}\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f"name=\"photo\"; filename=\"avatar.png\"\r\n"
            f"Content-Type: image/png\r\n\r\n").encode() \
        + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    try:
        res = api.call_multipart(
            "setMyProfilePhoto", body,
            f"multipart/form-data; boundary={boundary}")
        print("avatar", res.get("ok"), res.get("description", ""))
    except Exception as e:
        print("avatar failed (поставь вручную в BotFather):", e)


def main():
    game_bot.load_env()
    if not os.environ.get("BOT_TOKEN") and \
            not os.environ.get("TELEGRAM_CONNECTOR"):
        raise SystemExit("BOT_TOKEN / TELEGRAM_CONNECTOR не задан в .env")
    api = game_bot.api_from_env()
    me = api.call("getMe").get("result") or {}
    print("bot:", me.get("first_name"), "@" + str(me.get("username")))
    for lang in ("ru", "en"):
        print(lang, "commands", api.call(
            "setMyCommands", language_code=lang,
            commands=[{"command": c, "description": d}
                      for c, d in COMMANDS[lang]]).get("ok"))
        print(lang, "description", api.call(
            "setMyDescription", language_code=lang,
            description=DESCRIPTION[lang]).get("ok"))
        print(lang, "short", api.call(
            "setMyShortDescription", language_code=lang,
            short_description=SHORT[lang]).get("ok"))
    set_avatar(api)


if __name__ == "__main__":
    main()
