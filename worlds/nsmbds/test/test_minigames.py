"""Minigame logic, pass gates and mode isolation."""

import struct
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from ..client import NSMBDSClient
from ..client.features.minigames import quality, raw_result
from ..data.minigames import (
    MINIGAMES,
    MINIGAME_KEYS,
    MINIGAME_MAGIC,
    MINIGAME_CONTROL_SIZE,
    SAVE_INDEX_TO_GAME,
    MINIGAME_GUIDES,
    locked_message,
    selected_minigames,
)
from ..items import ITEM_TABLE
from ..locations import LOCATION_TABLE
from .bases import NSMBDSTestBase


class TestMinigameCatalog(TestCase):
    def test_unique_catalog_and_native_save_mapping(self):
        from ..rom.minigame_hook import SAVE_ORDER, SCENES

        self.assertEqual(SAVE_ORDER, SAVE_INDEX_TO_GAME)
        self.assertEqual(SCENES, tuple(g.scene_id for g in MINIGAMES))
        self.assertEqual(len(MINIGAMES), 18)
        self.assertEqual(len({g.scene_id for g in MINIGAMES}), 18)
        self.assertEqual(set(SAVE_INDEX_TO_GAME), set(range(18)))
        self.assertEqual(
            {
                category: sum(g.category == category for g in MINIGAMES)
                for category in ("Action", "Puzzle", "Table", "Variety")
            },
            {"Action": 5, "Puzzle": 5, "Table": 3, "Variety": 5},
        )
        self.assertEqual(len({ITEM_TABLE[g.item_name][0] for g in MINIGAMES}), 18)
        self.assertEqual(len(set(LOCATION_TABLE.values())), len(LOCATION_TABLE))

    def test_timed_and_scored_quality(self):
        for i, game in enumerate(MINIGAMES):
            with self.subTest(game=game.name):
                self.assertEqual(raw_result(i, quality(i, 123)), 123)
                self.assertEqual(quality(i, -1), 0)
        self.assertGreater(quality(4, 960), quality(4, 1200))
        self.assertEqual(selected_minigames({}), ())
        with self.assertRaises(ValueError):
            selected_minigames({"minigames": True, "minigame_selection": ["unknown"]})

    def test_every_game_has_help_a_native_menu_position_and_fitting_lock_text(self):
        self.assertEqual(set(MINIGAME_GUIDES), MINIGAME_KEYS)
        for game in MINIGAMES:
            with self.subTest(game=game.name):
                guide = MINIGAME_GUIDES[game.key]
                self.assertTrue(guide.instructions and guide.recognition and guide.tip)
                self.assertIn(game.menu_position, range(1, game.menu_size + 1))
                message = locked_message(game)
                self.assertIn(game.item_name, message.replace("\n", " "))
                self.assertLessEqual(len(message.splitlines()), 6)
                self.assertTrue(all(len(line) <= 28 for line in message.splitlines()))
        self.assertEqual(MINIGAMES[0].menu_hint, "Action / top middle")
        self.assertEqual(MINIGAMES[3].menu_hint, "Variety / bottom middle")

class TestAllMinigames(NSMBDSTestBase):
    options = {"minigames": True}

    def test_all_checks_have_their_own_pass_gate(self):
        locations = [loc for loc in self.multiworld.get_locations(self.player) if loc.name.startswith("Minigame - ")]
        self.assertEqual(len(locations), 54)
        for game in MINIGAMES:
            self.assertFalse(self.can_reach_location(game.location_name("entry")))
        for game in MINIGAMES:
            self.collect(self.get_item_by_name(game.item_name))
            for tier in ("entry", "performance", "collection"):
                self.assertTrue(self.can_reach_location(game.location_name(tier)))
        self.assertEqual(len({loc.parent_region.name for loc in locations}), 18)

    def test_seed_freezes_task_targets(self):
        slot = self.multiworld.worlds[self.player].fill_slot_data()
        self.assertEqual(set(slot["minigame_task_targets"]), MINIGAME_KEYS)
        self.assertNotIn("minigame_targets", slot)


class TestMinigameSelection(NSMBDSTestBase):
    options = {"minigames": True, "minigame_selection": {"wanted", "memory_match"}, "minigame_checks": {"entry", "collection"}}

    def test_subset_has_exact_items_and_locations(self):
        self.assertEqual(
            sum(loc.name.startswith("Minigame - ") for loc in self.multiworld.get_locations(self.player)), 4
        )
        passes = [item.name for item in self.multiworld.get_items() if item.name.endswith(" Minigame Pass")]
        self.assertCountEqual(passes, [MINIGAMES[i].item_name for i in (1, 2)])


class TestMinigameClient(IsolatedAsyncioTestCase):
    def fixture(self):
        client = NSMBDSClient()
        client._awaiting_item_history = False
        token = bytes(range(16))
        data = {"minigames": True, "minigame_seed": token.hex(), "minigame_protocol_version": 2}
        ctx = SimpleNamespace(
            slot_data=data,
            slot=1,
            team=0,
            bizhawk_ctx=object(),
            items_received=[],
            server=SimpleNamespace(socket=SimpleNamespace(open=True, closed=False)),
            send_msgs=AsyncMock(),
        )
        block = bytearray(MINIGAME_CONTROL_SIZE)
        block[:4] = MINIGAME_MAGIC
        struct.pack_into("<II", block, 4, 2, (1 << 18) - 1)
        block[112:128] = token
        return client, ctx, block

    async def poll(self, client, ctx, block, mode=1, connected=True):
        with (
            patch("worlds._bizhawk.read", AsyncMock(return_value=[struct.pack("<I", mode), bytes(block)])),
            patch("worlds._bizhawk.guarded_write", AsyncMock(return_value=True)) as writer,
        ):
            active = await client._poll_minigames(ctx, server_connected=connected)
        return active, writer

    async def test_old_rom_protocol_never_writes_or_sends_checks(self):
        client, ctx, block = self.fixture()
        struct.pack_into("<I", block, 4, 1)
        active, writer = await self.poll(client, ctx, block)
        self.assertTrue(active)
        self.assertIn("ROM/seed mismatch", client.minigame_status)
        writer.assert_not_awaited()
        ctx.send_msgs.assert_not_awaited()

    async def test_minigame_mode_skips_all_story_actions(self):
        client, ctx, block = self.fixture()
        client._sync_emulator_feed = AsyncMock()
        client._poll_minigames = AsyncMock(return_value=True)
        for name in ("_sync_death_counter", "_read_level_data", "_apply_pending_items", "_handle_death_link"):
            setattr(client, name, AsyncMock())
        await client._run_game_watcher(ctx)
        for name in ("_sync_death_counter", "_read_level_data", "_apply_pending_items", "_handle_death_link"):
            getattr(client, name).assert_not_awaited()

    async def test_mode_transition_clears_death_baselines(self):
        client, ctx, block = self.fixture()
        client._last_lives, client._last_timer = 5, 123
        await self.poll(client, ctx, block)
        self.assertIsNone(client._last_lives)
        client._last_lives = 4
        await self.poll(client, ctx, block, mode=0)
        self.assertIsNone(client._last_lives)

    async def test_death_snapshot_rejects_mode_change_after_initial_poll(self):
        client = NSMBDSClient()
        snapshot = [
            bytes([5]),
            bytes(4),
            bytes(1),
            bytes(1),
            bytes(1),
            bytes(1),
            bytes(1),
            bytes(4),
            bytes(1),
            bytes(1),
            struct.pack("<I", 1),
        ]
        with patch("worlds._bizhawk.read", AsyncMock(return_value=snapshot)):
            self.assertIsNone(await client._read_lives_and_timer(SimpleNamespace(bizhawk_ctx=object())))
        self.assertIn((0x85990, [0, 0, 0, 0], "Main RAM"), client._game_data_guards())
