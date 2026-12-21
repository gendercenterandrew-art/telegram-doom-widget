#!/usr/bin/env python3
"""One-command self-host: game server + your own Telegram bot.

    cp .env.example .env   # BOT_TOKEN from @BotFather, GAME_URL=https://…
    python3 start.py

Starts server.py (№1 combat, №2 peace, private servers by code) and
bot.py together, restarts whichever dies. Your friends open YOUR bot,
enter your private-server code, and play on your server — it stays up
as long as this process (or the Docker/systemd unit) runs.
"""
import os
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent


def load_env():
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def spawn(name, argv):
    print(f"[start] {name}: {' '.join(argv)}", flush=True)
    return subprocess.Popen(argv, cwd=ROOT)


def main():
    load_env()
    port = os.environ.get("PORT", "8766")
    procs = {
        "server": spawn("server", [sys.executable, "server.py",
                                   "--host", "0.0.0.0", "--port", port]),
    }
    if os.environ.get("BOT_TOKEN") or os.environ.get("TELEGRAM_CONNECTOR"):
        procs["bot"] = spawn("bot", [sys.executable, "bot.py"])
    else:
        print("[start] BOT_TOKEN not set — server only. Create a bot in "
              "@BotFather and put its token in .env to run your own bot.",
              flush=True)
    print(f"[start] game: http://127.0.0.1:{port}/  "
          f"status: http://127.0.0.1:{port}/api/status", flush=True)
    try:
        while True:
            time.sleep(2)
            for name, proc in list(procs.items()):
                if proc.poll() is not None:
                    print(f"[start] {name} exited ({proc.returncode}), "
                          "restarting in 3s", flush=True)
                    time.sleep(3)
                    argv = ([sys.executable, "server.py", "--host",
                             "0.0.0.0", "--port", port] if name == "server"
                            else [sys.executable, "bot.py"])
                    procs[name] = spawn(name, argv)
    except KeyboardInterrupt:
        for proc in procs.values():
            proc.terminate()


if __name__ == "__main__":
    main()
