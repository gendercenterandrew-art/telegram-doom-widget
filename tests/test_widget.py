"""Hell Maze widget/Mini App checks: Bot API 10.4 limits, no network."""
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent


class WidgetTests(unittest.TestCase):
    def setUp(self):
        self.raw = (ROOT / "widget.html").read_bytes()
        self.html = self.raw.decode("utf-8")

    def test_size_limits(self):
        self.assertLessEqual(len(self.raw), 32768)
        self.assertLessEqual(len(zlib.compress(self.raw, 9)), 4096)

    def test_self_contained_no_network(self):
        for forbidden in ("fetch(", "XMLHttpRequest", "http://",
                          "https://", "<script src", "<link", "WebSocket"):
            self.assertNotIn(forbidden, self.html)

    def test_game_pieces_present(self):
        for piece in ("<canvas", "requestAnimationFrame", "pointerdown",
                      "HELL MAZE"):
            self.assertIn(piece, self.html)

    def test_minimal_controls_dpad_cross_and_keyboard(self):
        # D-pad cross (up / left-right / down), one fire button, gear menu
        for name in ("widget.html", "hellmaze.html"):
            html = (ROOT / name).read_text(encoding="utf-8")
            keys = re.findall(r"data-k=(\w)", html)
            self.assertEqual(keys, ["u", "l", "r", "d"], name)
            self.assertIn('id=d', html, name)
            self.assertIn('id=gear', html, name)
            self.assertIn('id=menu', html, name)
            self.assertIn("display:none", html.split('id=menu')[1][:80], name)
            # no analog joystick / control-mode selector clutter
            self.assertNotIn("joybase", html, name)
            self.assertNotIn("id=ctl", html, name)
            # keyboard: WASD/arrows, strafe, run, space fire
            self.assertIn("keydown", html, name)
            self.assertIn("keyup", html, name)
        index = (ROOT / "hellmaze.html").read_text(encoding="utf-8")
        for code in ("KeyW", "ArrowUp", "KeyQ", "KeyE", "ShiftLeft", "Space"):
            self.assertIn(code, index)
        self.assertIn("tabindex=0", index)

    def test_js_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        for name in ("widget.html", "hellmaze.html"):
            html = (ROOT / name).read_text(encoding="utf-8")
            scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
            self.assertTrue(scripts, name)
            with tempfile.NamedTemporaryFile(
                    "w", suffix=".js", delete=False) as tmp:
                tmp.write(scripts[-1])
                tmp_path = tmp.name
            proc = subprocess.run([node, "--check", tmp_path],
                                  capture_output=True)
            self.assertEqual(proc.returncode, 0,
                             proc.stderr.decode()[:400])


if __name__ == "__main__":
    unittest.main()


class RealDoomTests(unittest.TestCase):
    def test_doom_page_loads_wasm_engine_and_freedoom(self):
        html = (ROOT / "doom.html").read_text(encoding="utf-8")
        self.assertIn("doom/doomgeneric.js", html)
        self.assertIn("Freedoom", html)
        self.assertIn("id=joy", html)          # mobile joystick
        self.assertIn("safe-area-inset", html)  # HUD below Telegram header
        self.assertIn("100dvh", html)
        self.assertIn("viewport-fit=cover", html)
        self.assertIn("ControlLeft", html)     # fire button
        # orientation: CSS rotation fallback (lock is ignored in WebViews)
        self.assertIn("body.rotated #app", html)
        self.assertIn("toggleRotate", html)
        self.assertNotIn("orientation.lock(", html)
        # mouse + keyboard: pointer lock, click fire, focus kept on canvas
        self.assertIn("requestPointerLock", html)
        self.assertIn("movementX", html)
        self.assertIn("GAMEKEYS", html)
        self.assertIn("e.preventDefault()", html)
        index = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("doom.html", index)      # launcher menu
        self.assertIn("hellmaze.html", index)
