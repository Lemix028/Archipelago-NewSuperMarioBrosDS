"""Replace the small A2DE title-menu copyright graphic with Archipelago.

The large New Super Mario Bros. logo and all title animations stay original.
"""

from __future__ import annotations

import importlib.resources
import struct

from ..data.patch_protocol import PATCH_MARKER_ROM_OFFSET
from .palette import _lz10_compress, _lz10_decompress


TITLE_LOGO_FILE_ID = 2085
FOOTER_WIDTH = 128
FOOTER_HEIGHT = 16
# Palette bank zero of d_2d_UI_O_menu_title_logo_o_u_ncl.bin. Index zero
# remains transparent; the native UI selects the appropriate OBJ bank.
LOGO_PALETTE = (
    0x7E43, 0x0000, 0x1084, 0x20C6, 0x2D29, 0x318C, 0x48E7, 0x3DF0,
    0x4A52, 0x652C, 0x5AB6, 0x6717, 0x6B39, 0x6F7B, 0x77BD, 0x7FFF,
)

# x, y, width, height, byte offset, in the original 4bpp NCGR data.
# Overlay 9 uses 1D OBJ mapping with a 128-byte character-name stride.
TITLE_FOOTER = tuple((x, 0, 32, 16, 0x2B80 + x * 8) for x in range(0, 160, 32))


def read_sprite(tiles: bytes | bytearray, width: int, height: int, layout: tuple) -> bytearray:
    """Decode the existing sprite pieces into a linear palette-index canvas."""
    pixels = bytearray(width * height)
    for left, top, piece_width, piece_height, start in layout:
        for y in range(piece_height):
            for x in range(piece_width):
                offset = start + ((y // 8) * (piece_width // 8) + x // 8) * 32 + (y % 8) * 4 + x % 8 // 2
                pixels[(top + y) * width + left + x] = (tiles[offset] >> (4 * (x & 1))) & 15
    return pixels


def _write_sprite(tiles: bytearray, pixels: bytes | bytearray, width: int, layout: tuple) -> None:
    for left, top, piece_width, piece_height, start in layout:
        for y in range(piece_height):
            for x in range(0, piece_width, 2):
                offset = start + ((y // 8) * (piece_width // 8) + x // 8) * 32 + (y % 8) * 4 + x % 8 // 2
                source = (top + y) * width + left + x
                tiles[offset] = pixels[source] | (pixels[source + 1] << 4)


def _replace_footer(tiles: bytes, footer: bytes) -> bytes:
    output = bytearray(tiles)
    canvas = bytearray(160 * 16)
    # Original visible bounds are x=29..146, centered at x=88 in the
    # 160-pixel OBJ canvas. Retain that screen center (x=128).
    left = (160 - FOOTER_WIDTH) // 2 + 8
    for y in range(FOOTER_HEIGHT):
        start = y * 160 + left
        canvas[start:start + FOOTER_WIDTH] = footer[y * FOOTER_WIDTH:(y + 1) * FOOTER_WIDTH]
    _write_sprite(output, canvas, 160, TITLE_FOOTER)
    return bytes(output)


def patch_title_logo(rom: bytes) -> bytes:
    """Change only the ©2006 Nintendo footer; retain the native Mario logo."""
    footer = importlib.resources.files(__package__).joinpath("assets/archipelago_footer.bin").read_bytes()
    if len(footer) != FOOTER_WIDTH * FOOTER_HEIGHT or any(index > 15 for index in footer):
        raise ValueError("The Archipelago title footer has invalid 4bpp pixels.")
    fat_offset, fat_size = struct.unpack_from("<II", rom, 0x48)
    if fat_size % 8 or fat_size // 8 <= TITLE_LOGO_FILE_ID or fat_offset + fat_size > len(rom):
        raise ValueError("The title-logo NitroFS allocation table is invalid.")
    ranges = [struct.unpack_from("<II", rom, fat_offset + index * 8) for index in range(fat_size // 8)]
    if any(not 0 <= start <= end <= len(rom) for start, end in ranges):
        raise ValueError("A title-logo NitroFS allocation is outside the ROM.")
    output = bytearray(rom)
    start, end = ranges[TITLE_LOGO_FILE_ID]
    tiles = _lz10_decompress(rom[start:end])
    if len(tiles) != 0x5A00:
        raise ValueError(f"Unexpected title-logo tile size for NitroFS file {TITLE_LOGO_FILE_ID}.")
    payload = _lz10_compress(_replace_footer(tiles, footer))
    # Reuse the allocation if possible, otherwise append before the marker.
    target = start if len(payload) <= end - start else (max(end for _, end in ranges) + 0x1FF) & ~0x1FF
    new_end = target + len(payload)
    if new_end > min(len(output), PATCH_MARKER_ROM_OFFSET):
        raise ValueError("The Archipelago title footer overlaps the reserved ROM tail.")
    output[target:new_end] = payload
    struct.pack_into("<II", output, fat_offset + TITLE_LOGO_FILE_ID * 8, target, new_end)
    return bytes(output)
