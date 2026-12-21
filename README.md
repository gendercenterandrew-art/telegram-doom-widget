# 🔥 Hell Maze — Doom-like shooter as a Telegram HTML widget

A retro raycasting shooter that runs **inside a Telegram message** as an
HTML widget (Bot API 10.4 `sendWidget`), plus a fuller Mini App version.

> Not DOOM and no DOOM assets/WAD: original code, procedural walls and
> demon sprites drawn on canvas. Inspired by 90s raycasters.

## Widget version — `widget.html`

- One self-contained HTML document: **7,806 bytes raw, 3,376 bytes after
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

Same engine, bigger screen: WASD/arrows, mouse drag to turn, click or
space to fire, touch buttons + swipe, WebAudio synthesized shots,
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
