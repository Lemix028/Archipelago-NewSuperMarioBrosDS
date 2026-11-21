"""Check title branding without requiring or distributing a retail ROM."""

from __future__ import annotations

import importlib.resources
import struct
import unittest

from ..data.patch_protocol import PATCH_MARKER, PATCH_MARKER_ROM_OFFSET
from ..rom.palette import _lz10_compress, _lz10_decompress
from ..rom.title_logo import patch_title_logo


def _synthetic_rom(*, spare_space: bool = True) -> bytes:
    rom = bytearray(0x20000 if spare_space else 0x15000)
    struct.pack_into("<II", rom, 0x48, 0x100, 2086 * 8)
    for file_id, start, size in ((2085, 0x5000, 0x5A00), (2042, 0xD000, 0x3000)):
        payload = _lz10_compress(bytes([0x22]) * size)
        struct.pack_into("<II", rom, 0x100 + file_id * 8, start, start + len(payload))
        rom[start:start + len(payload)] = payload
    # An unrelated final asset forces appends past this point.
    struct.pack_into("<II", rom, 0x100, 0x14000, 0x15000)
    rom[0x14000:0x15000] = b"U" * 0x1000
    return bytes(rom)


def _tiles(rom: bytes, file_id: int) -> bytes:
    start, end = struct.unpack_from("<II", rom, 0x100 + file_id * 8)
    return _lz10_decompress(rom[start:end])


class TestTitleLogo(unittest.TestCase):
    def test_footer_replaces_only_copyright_tiles_and_preserves_mario_logo(self) -> None:
        original = _synthetic_rom()
        patched = patch_title_logo(original)
        self.assertEqual(len(patched), len(original))
        self.assertEqual(patched[0x14000:0x15000], original[0x14000:0x15000])
        expected = importlib.resources.files("worlds.nsmbds.rom").joinpath("assets/archipelago_footer.bin").read_bytes()
        tiles = _tiles(patched, 2085)
        # Decode the five native footer pieces independently of the encoder.
        for y in range(16):
            for x in range(160):
                piece, local_x = divmod(x, 32)
                offset = 0x2B80 + piece * 0x100
                offset += ((y // 8) * 4 + local_x // 8) * 32 + (y % 8) * 4 + local_x % 8 // 2
                wanted = expected[y * 128 + x - 24] if 24 <= x < 152 else 0
                self.assertEqual((tiles[offset] >> (4 * (x & 1))) & 15, wanted)
        # Every byte outside the old copyright graphic remains original,
        # including Mario Bros., New/Super, TM and the animation's full logo.
        before = _tiles(original, 2085)
        self.assertEqual(tiles[:0x2B80], before[:0x2B80])
        self.assertEqual(tiles[0x3080:], before[0x3080:])
        self.assertEqual(_tiles(patched, 2042), _tiles(original, 2042))
        self.assertEqual(patched[0x100 + 2042 * 8:0x100 + 2043 * 8], original[0x100 + 2042 * 8:0x100 + 2043 * 8])

    def test_allocation_changes_leave_native_marker_intact(self) -> None:
        rom = bytearray(_synthetic_rom())
        rom.extend(bytes(PATCH_MARKER_ROM_OFFSET + len(PATCH_MARKER) - len(rom)))
        rom[PATCH_MARKER_ROM_OFFSET:] = PATCH_MARKER
        patched = patch_title_logo(bytes(rom))
        self.assertEqual(patched[PATCH_MARKER_ROM_OFFSET:], PATCH_MARKER)
        self.assertGreaterEqual(struct.unpack_from("<I", patched, 0x100 + 2085 * 8)[0], 0x15000)

    def test_insufficient_space_is_rejected_without_modifying_input(self) -> None:
        rom = _synthetic_rom(spare_space=False)
        with self.assertRaisesRegex(ValueError, "reserved ROM tail"):
            patch_title_logo(rom)
        self.assertEqual(rom[0x14000:], b"U" * 0x1000)

    def test_unexpected_graphics_size_is_rejected(self) -> None:
        rom = bytearray(_synthetic_rom())
        payload = _lz10_compress(b"wrong asset")
        rom[0x5000:0x5000 + len(payload)] = payload
        struct.pack_into("<II", rom, 0x100 + 2085 * 8, 0x5000, 0x5000 + len(payload))
        with self.assertRaisesRegex(ValueError, "tile size"):
            patch_title_logo(bytes(rom))
