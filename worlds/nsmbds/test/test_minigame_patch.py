"""Native Minigame patch validation without a copyrighted ROM fixture."""

import struct
from unittest import TestCase

from ..data.minigames import MINIGAME_CONTROL, seed_fingerprint
from ..rom.minigame_hook import GAMEPLAY_ADDRESS, GAMEPLAY_CODE, MENU_ADDRESS
from ..rom.minigames import patch_minigames


class TestMinigamePatch(TestCase):
    def fixture(self):
        rom = bytearray(0x180000)
        struct.pack_into("<IIII", rom, 0x20, 0x4000, 0x02000000, 0x02000000, 0x1000)
        struct.pack_into("<II", rom, 0x48, 0x400, 16)
        struct.pack_into("<II", rom, 0x50, 0x500, 64)
        configs = ((128, 0x020B8920, 0x4BA60, 0x22A0, 0x10000), (130, 0x021226E0, 0x16F00, 0x1D80, 0x60000))
        for i, (oid, ram, size, bss, start) in enumerate(configs):
            struct.pack_into("<8I", rom, 0x500 + i * 32, oid, ram, size, bss, 0, 0, i, 0)
            struct.pack_into("<II", rom, 0x400 + i * 8, start, start + size)
        for site, word in (
            (0x20B949C, 0xE92D4010),
            (0x20B92CC, 0xE92D4070),
            (0x20B93D8, 0xE92D4010),
            (0x20B914C, 0xE92D4030),
            (0x20BB3F4, 0xE5804000),
        ):
            struct.pack_into("<I", rom, 0x10000 + site - 0x20B8920, word)
        struct.pack_into("<I", rom, 0x60000 + 0x2133C34 - 0x21226E0, 0xFAFBC3EC)
        struct.pack_into("<I", rom, 0x60000 + 0x213403C - 0x21226E0, 0xFAFB910A)
        struct.pack_into("<I", rom, 0x60000 + 0x21333E0 - 0x21226E0, 0xE92D40F0)
        return bytes(rom), {
            "seed_name": "Minigame-patch-test",
            "player": 2,
            "options": {"minigames": True, "minigame_protocol_version": 2},
        }

    def test_bss_addresses_preserved_and_seed_control_written(self):
        rom, config = self.fixture()
        patched = patch_minigames(rom, config)
        off = 0x4000 + MINIGAME_CONTROL
        self.assertEqual(patched[off : off + 4], b"APMG")
        self.assertEqual(patched[off + 112 : off + 128], seed_fingerprint(config["seed_name"], 2))
        for i, address in enumerate((GAMEPLAY_ADDRESS, MENU_ADDRESS)):
            ram, size, bss = struct.unpack_from("<III", patched, 0x504 + i * 32)
            self.assertEqual(bss, 0)
            start, end = struct.unpack_from("<II", patched, 0x400 + i * 8)
            self.assertEqual(end - start, size)
            self.assertEqual(
                patched[start + address - ram : start + address - ram + 4],
                GAMEPLAY_CODE[:4] if i == 0 else bytes.fromhex("ff5f2de9"),
            )
        self.assertEqual(rom[0x10000:0x10004], patched[0x10000:0x10004])

    def test_disabled_option_changes_no_bytes(self):
        rom, config = self.fixture()
        config["options"]["minigames"] = False
        self.assertIs(patch_minigames(rom, config), rom)

    def test_no_passes_unlocks_selected_games_at_boot(self):
        rom, config = self.fixture()
        config["options"].update(minigame_protocol_version=2, minigame_selection=["wanted"])
        locked = patch_minigames(rom, config)
        config["options"]["minigame_passes"] = False
        unlocked = patch_minigames(rom, config)
        control = 0x4000 + MINIGAME_CONTROL
        self.assertEqual(struct.unpack_from("<III", locked, control + 4), (2, 2, 0))
        self.assertEqual(struct.unpack_from("<III", unlocked, control + 4), (2, 2, 2))
        self.assertNotEqual(locked[control + 112 : control + 128], unlocked[control + 112 : control + 128])

    def test_task_protocol_extends_control_and_installs_retry_hook(self):
        rom, config = self.fixture()
        config["options"]["minigame_checks"] = ["entry", "performance", "collection"]
        patched = patch_minigames(rom, config)
        control = 0x4000 + MINIGAME_CONTROL
        self.assertEqual(struct.unpack_from("<I", patched, control + 4)[0], 2)
        self.assertEqual(patched[control + 128 : control + 224], bytes(96))
        start = struct.unpack_from("<I", patched, 0x400)[0]
        self.assertEqual(
            patched[start + GAMEPLAY_ADDRESS - 0x020B8920 : start + GAMEPLAY_ADDRESS - 0x020B8920 + len(GAMEPLAY_CODE)],
            GAMEPLAY_CODE,
        )
        site = 0x020B93D8
        branch = struct.unpack_from("<I", patched, start + site - 0x020B8920)[0]
        self.assertEqual(site + 8 + ((branch & 0xFFFFFF) << 2), GAMEPLAY_ADDRESS + 0xC00)
        occupied = bytearray(rom)
        occupied[control + 200] = 1
        with self.assertRaisesRegex(ValueError, "control block overlaps"):
            patch_minigames(bytes(occupied), config)
    def test_patch_rejects_removed_minigame_protocol(self):
        rom, config = self.fixture()
        config["options"]["minigame_protocol_version"] = 1
        with self.assertRaisesRegex(ValueError, "Unsupported Minigame protocol"):
            patch_minigames(rom, config)

    def test_overlapping_control_and_wrong_hook_signature_rejected(self):
        for offset in (
            0x4000 + MINIGAME_CONTROL,
            0x10000 + 0x20B949C - 0x20B8920,
            0x60000 + 0x213403C - 0x21226E0,
            0x60000 + 0x21333E0 - 0x21226E0,
        ):
            rom, config = self.fixture()
            rom = bytearray(rom)
            rom[offset] = 0xFF
            with self.assertRaises(ValueError):
                patch_minigames(bytes(rom), config)
