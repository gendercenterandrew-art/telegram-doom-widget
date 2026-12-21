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

    def test_js_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        for name in ("widget.html", "index.html"):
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
