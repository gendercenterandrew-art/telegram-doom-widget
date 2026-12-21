# 🔥 Hell Maze — Doom-like shooter as a Telegram HTML widget

A retro raycasting shooter that runs **inside a Telegram message** as an
HTML widget (Bot API 10.4 `sendWidget`), plus a fuller Mini App version.

> Not DOOM and no DOOM assets/WAD: original code, procedural walls and
> demon sprites drawn on canvas. Inspired by 90s raycasters.

## Widget version — `widget.html`

- One self-contained HTML document: **9,927 bytes raw, 4,060 bytes after
  zlib level 9** (limits: 32,768 / 4,096).
- QuickJS sandbox, no network, canvas 2D, `requestAnimationFrame`.
- Raycasting engine, 16×16 maze, 4 wall types with brick shading,
  demon sprites with health bars, weapon + muzzle flash, minimap,
  health/ammo/waves/score, touch buttons (hold to move, tap 🔫 to fire),
  haptics via `TelegramWidget` when available.
- Production: widgets work only in the **private chat with the bot**
  and cannot be forwarded; rollout is gradual, so `sendWidget` may
  still be refused for some bots/clients — handle the error honestly.

Send it from any bot (Python stdlib example):

```python
import json, urllib.request, pathlib
html = pathlib.Path("widget.html").read_text(encoding="utf-8")
req = urllib.request.Request(
    f"https://api.telegram.org/bot{TOKEN}/sendWidget",
    data=json.dumps({"chat_id": CHAT_ID, "html": html,
                     "caption": "🔥 Hell Maze"}).encode(),
    headers={"Content-Type": "application/json"})
print(urllib.request.urlopen(req).read())
```

Check the size limits before sending:

```bash
python3 -c "import zlib,sys; d=open('widget.html','rb').read(); print(len(d), len(zlib.compress(d,9)))"
# 7806 3376  (must be <= 32768 and <= 4096)
```

## Mini App version — `index.html`

Same engine, bigger screen: WASD/arrows + Q/E strafe + Shift run,
space/click to fire, D-pad cross + one fire button + swipe to turn,
WebAudio synthesized shots,
Telegram WebApp fullscreen/expand with plain-browser fallback.

Host `index.html` on any HTTPS static host (GitHub Pages, Netlify,
your server), then in @BotFather:

1. `/newapp` → choose your bot → title, description, photo.
2. Paste the HTTPS URL of `index.html`.
3. Short name, e.g. `hellmaze` → link `t.me/<bot>/hellmaze`.

Or attach it to a menu button / inline `web_app` button in your bot.

## Run locally

```bash
python3 -m http.server 8000
# open http://127.0.0.1:8000/index.html  (Mini App version)
# widget.html also opens in a browser for a quick look
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Checks widget size limits, self-containment (no network calls),
canvas/game loop presence, and JS syntax when Node is available.

## License

MIT — see [LICENSE](LICENSE).

## 🌐 Servers — `server.py`

Three kinds of servers in one always-on process:

1. **🌐 Сервер №1 — Играть со всеми** (`main`): public combat world,
   no code. See each other, chat, shoot (server authoritative for
   hits/health/score), die and respawn.
2. **🕊 Сервер №2 — мирный** (`peace`): lobby/social world, walk and
   chat, **no damage at all** — shooting is disabled server-side.
3. **🔐 Private servers**: an owner creates one (in the bot or in
   game), gets an invite code `HM-XXXXXX`, shares it; friends join
   by sending the code to the bot, `/join HM-XXXXXX`, in game
   (⚙️ Меню), or via deep link `?start=priv_XXXXXX` /
   `?startapp=priv_XXXXXX`. The registry persists in
   `private_servers.json`, so the server survives restarts until the
   owner closes it (owner can also switch combat ⇄ peace).

🎙 **Voice chat**: set `VOICE_CHAT_URL` to your Telegram group /
conference link — bot and game show a voice-chat button. Honest
limit: Bot API cannot join voice chats or mute participants; each
person controls their mic and per-person mute in Telegram itself.
In game there is per-player chat mute (local), mute-all, and a
🎧 listen-only mode (chat read-only).

🏠 **Your own bot + server in one launch** — see
[SELF_HOST.md](SELF_HOST.md): `python3 start.py`, Docker Compose,
or systemd units in `deploy/`. A friend starts it once and it stays
up; friends open the friend's bot and enter the private code.

```bash
python3 server.py --port 8766
# game:        http://127.0.0.1:8766/index.html
# server info: http://127.0.0.1:8766/server.html  (online, map, how to join)
# status API:  GET /api/status  (online, rooms, uptime — for publishing)
```

Pure Python stdlib, no dependencies; clients poll `/api/update`.
Always-on deployment: `deploy/hellmaze.service` (systemd,
`Restart=always`) — copy the repo to `/opt/telegram-doom`, create the
`hellmaze` user, `systemctl enable --now hellmaze`. For a public
Telegram Mini App put it behind HTTPS (domain + reverse proxy) and
register that URL in @BotFather `/newapp`. The HTML widget has no
network access, so multiplayer lives in the Mini App version.

## ⚙️ Control options

Minimal interface: D-pad cross (like keyboard arrows), one big fire
button, swipe on screen to turn, tap to fire, full keyboard
(WASD/arrows, Q/E strafe, Shift run, space fire). Everything else —
autofire, sensitivity, left-handed layout, server join — hides behind
one ⚙️ menu button. Settings are saved (`localStorage`).

## 🤖 Game bot — `doom_Telegram_game` (`bot.py`)

The bot is named **doom_Telegram_game**; a Telegram username must end
in `bot`, so use **`doom_telegram_game_bot`** (fallback:
`doomtelegramgame_bot`).

Create it in @BotFather (2 minutes, token never goes into chat):

1. `/newbot` → name: `doom_Telegram_game` →
   username: `doom_telegram_game_bot`
2. Copy `.env.example` to `.env`, paste the token as `BOT_TOKEN`.
3. `python3 assets/make_avatar.py` (avatar drawn in code, no AI art),
   then `python3 setup_bot.py` — sets commands, RU/EN descriptions
   and the avatar.
4. `python3 server.py --port 8766` (main multiplayer server) and
   `python3 bot.py`.

`/start` shows a big **🔥 Играть** button plus **🌐 Главный сервер**
(live online/uptime from `server.py` `/api/status`), controls help
and about. With `GAME_URL` set to a public HTTPS URL of `index.html`
the button opens the Mini App (multiplayer); without it the bot
sends the in-message HTML widget and, if Telegram has not enabled
widgets for the bot yet, explains honestly what to configure.
For the Mini App also register the URL in @BotFather `/newapp`
(short name e.g. `hellmaze` → `t.me/doom_telegram_game_bot/hellmaze`).

## Настоящий DOOM (не Hell Maze)

Кнопка «Настоящий DOOM» открывает **doom.html**: настоящий движок Doom,
скомпилированный в WebAssembly, с полноценным геймплеем (уровни, оружие,
монстры, аптечки-сердечки, броня, ключи, боссы, звук, сохранения в браузере).

Сравнение вариантов с GitHub:

| Вариант | Что это | Итог |
|---|---|---|
| **doomgeneric** (ozkl) | Открытый движок Doom (GPL), Makefile.emscripten | ✅ выбран: собрался у нас, SDL2, звук, клавиатура/мышь/геймпад |
| chocolate-doom / cloudflare doom-wasm | Chocolate Doom WASM + WebSockets мультиплеер | мультиплеер возможен, но сборка тяжелее; следующий шаг |
| Dwasm (PrBoom+/PrBoomX) | Продвинутый порт, widescreen, >35 FPS | хорош, но крупнее и сложнее встраивать |
| js-dos | DOS-эмулятор в браузере | тяжелее, лицензия DOS-версии сложнее |
| doom.wasm (single module) | Минимальный порт | меньше функций |

Данные игры: **Freedoom** Phase 1 (свободный IWAD, лицензия BSD,
`doom/FREEDOOM-COPYING.txt`). Ассеты id Software не используются и не
пиратируются. Свой легальный WAD можно подложить при сборке
(`scripts/build_doom.sh`, файл `doom1.wad`).

Сборка: `sh scripts/build_doom.sh` (Emscripten + Freedoom + doomgeneric).
Бинарники `doom/*.wasm|data|js` в git не попадают (snapshot-push текстовый),
на сервере они лежат рядом и отдаются `server.py`.

Честно про мультиплеер: doomgeneric сетевой игры не имеет, поэтому
настоящий Doom сейчас одиночный, а мультиплеер — Hell Maze (серверы №1/№2/
приватные). Сетевой настоящий Doom — этап на chocolate-doom + WebSockets.
