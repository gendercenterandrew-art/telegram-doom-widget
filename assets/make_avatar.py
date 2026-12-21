#!/usr/bin/env python3
"""Programmatic avatar for doom_Telegram_game — drawn in code, no AI
imagery: dark maze corridor in perspective, glowing demon eyes,
clean typography. Needs Pillow. Run: python3 assets/make_avatar.py"""
import pathlib

from PIL import Image, ImageDraw, ImageFont

HERE = pathlib.Path(__file__).resolve().parent
BG = (16, 10, 12)
WALL = (92, 32, 36)
WALL_DARK = (52, 18, 22)
FLOOR = (30, 20, 18)
RED = (220, 48, 38)
ORANGE = (245, 130, 32)
CREAM = (247, 240, 224)


def font(size):
    for n in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"):
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    return ImageFont.load_default()


def avatar():
    S = 512
    img = Image.new("RGB", (S, S), BG)
    d = ImageDraw.Draw(img)
    cx, cy = S // 2, 215
    # corridor: nested wall frames shrinking to a vanishing point
    for i in range(6, 0, -1):
        w, h = 78 * i, 58 * i
        shade = tuple(min(255, c + (6 - i) * 10) for c in WALL_DARK)
        d.rectangle([cx - w, cy - h, cx + w, cy + h],
                    outline=shade, width=10)
    d.polygon([(0, S), (cx - 78, cy + 58), (cx + 78, cy + 58), (S, S)],
              fill=FLOOR)
    d.polygon([(0, 0), (cx - 78, cy - 58), (cx + 78, cy - 58), (S, 0)],
              fill=(24, 14, 16))
    # demon eyes in the dark at the end of the corridor
    for ex in (cx - 34, cx + 34):
        d.ellipse([ex - 15, cy - 12, ex + 15, cy + 12], fill=ORANGE)
        d.ellipse([ex - 6, cy - 6, ex + 6, cy + 6], fill=RED)
    # horns silhouette above the eyes
    d.polygon([(cx - 62, cy - 34), (cx - 88, cy - 78), (cx - 34, cy - 52)],
              fill=WALL)
    d.polygon([(cx + 62, cy - 34), (cx + 88, cy - 78), (cx + 34, cy - 52)],
              fill=WALL)
    # red frame + typography
    d.rectangle([14, 14, S - 14, S - 14], outline=RED, width=6)
    d.text((cx, 428), "HELL MAZE", font=font(54), fill=CREAM, anchor="mm")
    d.text((cx, 472), "doom_Telegram_game", font=font(25), fill=ORANGE,
           anchor="mm")
    img.save(HERE / "avatar.png")
    print("assets/avatar.png", img.size)


if __name__ == "__main__":
    avatar()
