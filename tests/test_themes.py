"""Check text and button contrast against all shared palettes."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def luminance(color):
    def linear(channel):
        value = channel / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = map(linear, bytes.fromhex(color))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(a, b):
    low, high = sorted((luminance(a), luminance(b)))
    return (high + 0.05) / (low + 0.05)


def test_palette_contrast():
    css = (ROOT / "setup/theme.css").read_text()
    script = (ROOT / "setup/theme.js").read_text()
    themes = re.findall(r"'([a-z]+)'", script.split("const themes = [")[1].split("]")[0])
    assert len(set(themes)) == 12
    for theme in themes:
        block = css.split(f'[data-theme="{theme}"] {{', 1)[1].split("}", 1)[0]
        colors = dict(re.findall(r"--([a-z0-9-]+):\s*#([0-9a-f]{6});", block))
        for text in ("text", "muted", "faint", "accent"):
            for bg in ("bg", "surface", "surface2"):
                assert contrast(colors[text], colors[bg]) >= 4.5, (theme, text, bg)
        for fill in ("fill", "accent-hover"):
            assert contrast("ffffff", colors[fill]) >= 4.5, (theme, fill)
