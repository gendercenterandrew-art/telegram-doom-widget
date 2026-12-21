# Multiplayer Test Report
- Hell Maze main/peace/private servers: automated two-client tests PASS
  (tests/test_server.py: join, see each other, shoot, chat, respawn, peaceful no damage).
- Real DOOM (doomgeneric): single-player only — BLOCKED for netplay in this engine.
  Networked real Doom requires chocolate-doom + WebSockets (next stage).
- Two real Telegram players live test: NOT TESTED in this session
  (needs Law + second account pressing Play simultaneously).
