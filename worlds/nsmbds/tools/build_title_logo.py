"""Render the small Archipelago footer directly from a Mario TrueType font.

Run from Core: python -m worlds.nsmbds.tools.build_title_logo
Pillow is only needed when rebuilding this asset, never while patching a ROM.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..rom.title_logo import FOOTER_HEIGHT, FOOTER_WIDTH, LOGO_PALETTE


DEFAULT_FONT = Path(__file__).with_name("fonts") / "New Super Mario Font U.ttf"
OUTLINE_WIDTH = 2


def render_footer(font_path: Path, text: str = "ARCHIPELAGO", font_size: int = 16) -> Image.Image:
    """Rasterize actual font glyphs at DS resolution without stretching them."""
    font = ImageFont.truetype(str(font_path), font_size)
    left, top, right, bottom = font.getbbox(text, stroke_width=OUTLINE_WIDTH)
    width, height = right - left, bottom - top
    if width > FOOTER_WIDTH or height > FOOTER_HEIGHT:
        raise ValueError(f"Text occupies {width}x{height}; the footer allows {FOOTER_WIDTH}x{FOOTER_HEIGHT}.")
    image = Image.new("RGBA", (FOOTER_WIDTH, FOOTER_HEIGHT))
    position = ((FOOTER_WIDTH - width) // 2 - left, (FOOTER_HEIGHT - height) // 2 - top)
    ImageDraw.Draw(image).text(position, text, font=font, fill=(255, 255, 255, 255),
                               stroke_width=OUTLINE_WIDTH, stroke_fill=(0, 0, 0, 255))
    return image


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, default=DEFAULT_FONT)
    parser.add_argument("--text", default="ARCHIPELAGO")
    parser.add_argument("--font-size", type=int, default=16)
    args = parser.parse_args()
    name = "archipelago_footer"
    source = render_footer(args.font, args.text, args.font_size)
    colors = [tuple(((value >> shift) & 31) * 255 // 31 for shift in (0, 5, 10)) for value in LOGO_PALETTE]
    source_pixels = source.get_flattened_data() if hasattr(source, "get_flattened_data") else source.getdata()
    pixels = bytes(
        0 if alpha < 128 else min(range(1, 16), key=lambda i: sum((value - colors[i][channel]) ** 2 for channel, value in enumerate((r, g, b))))
        for r, g, b, alpha in source_pixels
    )
    destination = Path(__file__).resolve().parents[1] / "rom" / "assets"
    destination.mkdir(exist_ok=True)
    (destination / f"{name}.bin").write_bytes(pixels)
    preview = Image.new("RGBA", source.size)
    preview.putdata([(*colors[index], 255) if index else (0, 0, 0, 0) for index in pixels])
    preview.save(destination / f"{name}.png")
    print(f"Rendered {args.text!r} with {args.font.name} at {args.font_size}px into {destination}")


if __name__ == "__main__":
    main()
