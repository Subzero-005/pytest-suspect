"""Render docs/demo.gif from a real run on a sample project.

Usage: python scripts/make_demo_gif.py   (needs Pillow: pip install pillow)

The output is genuine: the script runs ``pytest --suspect`` on
tests/fixtures/projects/wrong_operator and animates the captured text.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "tests" / "fixtures" / "projects" / "wrong_operator"
OUT = ROOT / "docs" / "demo.gif"
COMMAND = "pytest --suspect -q"
WIDTH_CHARS, FONT_SIZE, PAD = 92, 15, 16
BG, FG = (24, 26, 33), (220, 223, 228)
COLORS = {
    "red": (240, 98, 98),
    "green": (120, 210, 120),
    "yellow": (230, 200, 90),
    "cyan": (110, 190, 230),
    "dim": (130, 136, 148),
}
FONTS = [
    "/System/Library/Fonts/Menlo.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "C:/Windows/Fonts/consola.ttf",
]


def capture() -> list[str]:
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "shop"
        shutil.copytree(PROJECT, target)
        done = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                *COMMAND.split()[1:],
                "-p",
                "no:cacheprovider",
                "--suspect-no-cache",
                "--no-header",
                "--tb=no",
            ],
            cwd=target,
            capture_output=True,
            text=True,
            check=False,
        )
    lines = [line for line in done.stdout.splitlines() if not line.startswith("FAILED")]
    return [line[:WIDTH_CHARS] for line in lines if line.strip() or True]


def color_for(line: str) -> tuple[int, int, int]:
    if "likely bug locations" in line:
        return COLORS["yellow"]
    if line.startswith("1 "):
        return COLORS["red"]
    if line.startswith("Confidence"):
        return COLORS["green"]
    if "failed" in line and "passed" in line:
        return COLORS["red"]
    if line.startswith(("#", "Based on")):
        return COLORS["dim"]
    return FG


def main() -> int:
    font_path = next((f for f in FONTS if Path(f).exists()), None)
    font = ImageFont.truetype(font_path, FONT_SIZE) if font_path else ImageFont.load_default()
    char_w = font.getbbox("M")[2]
    line_h = FONT_SIZE + 6
    output = capture()
    rows = len(output) + 2
    size = (PAD * 2 + char_w * WIDTH_CHARS, PAD * 2 + line_h * rows)

    def frame(typed: str, shown: int) -> Image.Image:
        image = Image.new("RGB", size, BG)
        draw = ImageDraw.Draw(image)
        draw.text((PAD, PAD), "$ ", font=font, fill=COLORS["green"])
        draw.text((PAD + char_w * 2, PAD), typed, font=font, fill=FG)
        for i, line in enumerate(output[:shown]):
            draw.text((PAD, PAD + line_h * (i + 1)), line, font=font, fill=color_for(line))
        return image

    frames, durations = [frame("", 0)], [600]
    for n in range(1, len(COMMAND) + 1):
        frames.append(frame(COMMAND[:n], 0))
        durations.append(70)
    durations[-1] = 500
    for shown in range(1, len(output) + 1):
        frames.append(frame(COMMAND, shown))
        durations.append(260 if "likely bug" in output[shown - 1] or shown > 4 else 120)
    durations[-1] = 5000
    OUT.parent.mkdir(exist_ok=True)
    frames[0].save(
        OUT, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True
    )
    print(f"wrote {OUT} ({len(frames)} frames, {sum(durations) / 1000:.1f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
