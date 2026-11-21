"""Minigame logic, pass replay, medals, recovery and mode isolation."""

import struct
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch

from ..client import NSMBDSClient
from ..client.features.minigames import quality, raw_result
from ..data.minigames import (
    MINIGAMES,
    MINIGAME_KEYS,
    MINIGAME_MAGIC,
    MINIGAME_CONTROL,
    SAVE_INDEX_TO_GAME,
    MINIGAME_GUIDES,
    earned_tiers,
    locked_message,
    selected_minigames,
    targets_for_game,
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

    def test_boundary_medals_and_timed_quality(self):
        for i, game in enumerate(MINIGAMES):
            with self.subTest(game=game.name):
                self.assertEqual(earned_tiers(game, 0), ())
                self.assertEqual(earned_tiers(game, game.thresholds[2]), (0, 1, 2))
                self.assertEqual(earned_tiers(game, game.thresholds[0]), (0,))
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

    def test_seed_targets_validate_units_and_order(self):
        game = MINIGAMES[0]
        self.assertEqual(targets_for_game(game, {}), game.thresholds)
        self.assertEqual(targets_for_game(game, {"minigame_targets": {game.key: [4, 9, 16]}}), (4, 9, 16))
        for values in ([0, 2, 3], [3, 2, 1], [1, 1, 2], [True, 2, 3], [1, 2], [1, 2, 1_000_001]):
            with self.subTest(values=values), self.assertRaises(ValueError):
                targets_for_game(game, {"minigame_targets": {game.key: values}})


class TestAllMinigames(NSMBDSTestBase):
    options = {"minigames": True}

    def test_all_medals_have_their_own_pass_gate(self):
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
        client._persist_minigame_bests = Mock()
        client._awaiting_item_history = False
        token = bytes(range(16))
        data = {"minigames": True, "minigame_seed": token.hex(), "minigame_medal_tiers": 3}
        ctx = SimpleNamespace(
            slot_data=data,
            slot=1,
            team=0,
            bizhawk_ctx=object(),
            items_received=[],
            server=SimpleNamespace(socket=SimpleNamespace(open=True, closed=False)),
            send_msgs=AsyncMock(),
        )
        block = bytearray(128)
        block[:4] = MINIGAME_MAGIC
        struct.pack_into("<II", block, 4, 1, (1 << 18) - 1)
        block[112:128] = token
        return client, ctx, block

    async def poll(self, client, ctx, block, mode=1, connected=True):
        with (
            patch("worlds._bizhawk.read", AsyncMock(return_value=[struct.pack("<I", mode), bytes(block)])),
            patch("worlds._bizhawk.guarded_write", AsyncMock(return_value=True)) as writer,
        ):
            active = await client._poll_minigames(ctx, server_connected=connected)
        return active, writer

    async def test_four_categories_medals_once_and_reconnect(self):
        client, ctx, block = self.fixture()
        ctx.items_received = [SimpleNamespace(item=ITEM_TABLE[game.item_name][0]) for game in MINIGAMES[:4]]
        for i in range(4):
            struct.pack_into("<I", block, 16 + i * 4, MINIGAMES[i].thresholds[2])
        await self.poll(client, ctx, block)
        self.assertEqual(len(client._sent_locations), 12)
        self.assertEqual(client._persist_minigame_bests.call_count, 1)
        await self.poll(client, ctx, block)
        self.assertEqual(ctx.send_msgs.await_count, 1)
        client._sent_locations.clear()  # server's missing set after reconnect
        await self.poll(client, ctx, block)
        self.assertEqual(ctx.send_msgs.await_count, 2)

    async def test_passes_use_full_history_and_are_revoked_after_history_rollback(self):
        client, ctx, block = self.fixture()
        client._items_received_index = 100
        ctx.items_received = [SimpleNamespace(item=ITEM_TABLE[MINIGAMES[0].item_name][0])]
        _, writer = await self.poll(client, ctx, block)
        self.assertEqual(client.minigame_unlocked, 1)
        self.assertEqual(writer.await_args.args[1][0][0], MINIGAME_CONTROL + 12)
        struct.pack_into("<I", block, 12, 1)
        ctx.items_received = []
        _, writer = await self.poll(client, ctx, block)
        self.assertEqual(client.minigame_unlocked, 0)
        self.assertEqual(writer.await_args.args[1][0][1], [0, 0, 0, 0])

    async def test_wrong_seed_and_old_record_never_award_or_write(self):
        client, ctx, block = self.fixture()
        block[112] = 99
        struct.pack_into("<I", block, 16, 9999)
        with self.assertLogs("NSMBDS.Minigames", level="ERROR") as logs:
            _, writer = await self.poll(client, ctx, block)
        self.assertIn("seed mismatch", logs.output[0])
        writer.assert_not_awaited()
        ctx.send_msgs.assert_not_awaited()
        self.assertFalse(any(client.minigame_bests))

    async def test_rewind_restores_best_with_observed_word_guard(self):
        client, ctx, block = self.fixture()
        client.minigame_bests[0] = 30
        client.minigame_bests[4] = 960
        struct.pack_into("<I", block, 16 + 4 * 4, 1200)
        _, writer = await self.poll(client, ctx, block, connected=False)
        self.assertEqual(client.minigame_bests[4], 960)
        self.assertEqual(len(writer.await_args.args[1]), 2)
        self.assertIn(
            (MINIGAME_CONTROL + 16 + 4 * 4, list(struct.pack("<I", 1200)), "Main RAM"), writer.await_args.args[2]
        )
        ctx.send_msgs.assert_not_awaited()

    async def test_journal_failure_retries_before_any_check(self):
        client, ctx, block = self.fixture()
        ctx.items_received = [SimpleNamespace(item=ITEM_TABLE[MINIGAMES[0].item_name][0])]
        struct.pack_into("<I", block, 16, 30)
        client._persist_minigame_bests = Mock(side_effect=[OSError("disk unavailable"), None])
        with self.assertRaises(OSError):
            await self.poll(client, ctx, block)
        ctx.send_msgs.assert_not_awaited()
        await self.poll(client, ctx, block)
        self.assertEqual(client._persist_minigame_bests.call_count, 2)
        self.assertEqual(len(client._sent_locations), 3)

    async def test_all_18_games_have_three_checks_and_their_own_pass(self):
        client, ctx, block = self.fixture()
        for i, game in enumerate(MINIGAMES):
            struct.pack_into("<I", block, 16 + i * 4, game.thresholds[-1])
        await self.poll(client, ctx, block)
        self.assertFalse(client._sent_locations, "Native/cached results cannot bypass missing Passes")
        for i, game in enumerate(MINIGAMES):
            ctx.items_received.append(SimpleNamespace(item=ITEM_TABLE[game.item_name][0]))
            await self.poll(client, ctx, block)
            self.assertEqual(len(client._sent_locations), (i + 1) * 3)
            self.assertTrue(
                all(LOCATION_TABLE[game.location_name(tier)] in client._sent_locations for tier in range(3))
            )

    async def test_reconnect_waits_for_authoritative_pass_history(self):
        client, ctx, block = self.fixture()
        client._awaiting_item_history = True
        ctx.items_received = [SimpleNamespace(item=ITEM_TABLE[game.item_name][0]) for game in MINIGAMES]
        struct.pack_into("<I", block, 12, (1 << 18) - 1)
        struct.pack_into("<I", block, 16, MINIGAMES[0].thresholds[-1])
        await self.poll(client, ctx, block)
        self.assertFalse(client._sent_locations)
        ctx.send_msgs.assert_not_awaited()
        self.assertEqual(client.minigame_status, "Waiting for item history")

    async def test_checks_use_frozen_seed_targets(self):
        client, ctx, block = self.fixture()
        ctx.items_received = [SimpleNamespace(item=ITEM_TABLE[MINIGAMES[0].item_name][0])]
        ctx.slot_data["minigame_targets"] = {game.key: list(game.thresholds) for game in MINIGAMES}
        ctx.slot_data["minigame_targets"]["lakitu_launch"] = [50, 60, 70]
        struct.pack_into("<I", block, 16, 15)
        await self.poll(client, ctx, block)
        self.assertFalse(client._sent_locations)
        struct.pack_into("<I", block, 16, 60)
        await self.poll(client, ctx, block)
        self.assertEqual(client._sent_locations, {LOCATION_TABLE[MINIGAMES[0].location_name(tier)] for tier in (0, 1)})

    async def test_invalid_target_profile_never_writes_or_sends_checks(self):
        client, ctx, block = self.fixture()
        ctx.slot_data["minigame_targets"] = {}
        with self.assertLogs("NSMBDS.Minigames", level="ERROR"):
            _, writer = await self.poll(client, ctx, block)
        writer.assert_not_awaited()
        ctx.send_msgs.assert_not_awaited()
        self.assertEqual(client.minigame_status, "Invalid Minigame seed configuration")

    async def test_reduced_tier_seed_only_submits_its_active_medals(self):
        client, ctx, block = self.fixture()
        ctx.slot_data["minigame_medal_tiers"] = 1
        ctx.items_received = [SimpleNamespace(item=ITEM_TABLE[MINIGAMES[0].item_name][0])]
        struct.pack_into("<I", block, 16, MINIGAMES[0].thresholds[-1])
        await self.poll(client, ctx, block)
        self.assertEqual(client._sent_locations, {LOCATION_TABLE[MINIGAMES[0].location_name(0)]})

    def test_local_journal_is_isolated_by_seed_team_and_slot(self):
        client, ctx, block = self.fixture()
        key = f"arcade_v1_{ctx.slot_data['minigame_seed']}_0_1"
        saved = [15] + [0] * 17
        with patch("Utils.persistent_load", return_value={"nsmbds": {key: saved}}):
            client._configure_minigames(ctx)
            self.assertEqual(client.minigame_bests, saved)
            ctx.slot = 2
            client._configure_minigames(ctx)
            self.assertFalse(any(client.minigame_bests))
            ctx.slot = 1
            ctx.team = 1
            client._configure_minigames(ctx)
            self.assertFalse(any(client.minigame_bests))
            ctx.team = 0
            ctx.slot_data["minigame_seed"] = "ff" * 16
            client._configure_minigames(ctx)
            self.assertFalse(any(client.minigame_bests))

    async def test_failed_unlock_write_remains_locked_in_tracker(self):
        client, ctx, block = self.fixture()
        ctx.items_received = [SimpleNamespace(item=ITEM_TABLE[MINIGAMES[0].item_name][0])]
        with (
            patch("worlds._bizhawk.read", AsyncMock(return_value=[struct.pack("<I", 1), bytes(block)])),
            patch("worlds._bizhawk.guarded_write", AsyncMock(return_value=False)),
        ):
            await client._poll_minigames(ctx, server_connected=True)
        self.assertEqual(client.minigame_unlocked, 0)

    async def test_storage_merge_is_monotonic_and_timed_lower_is_better(self):
        client, ctx, block = self.fixture()
        client._minigame_storage_keys = {"race": 4, "score": 0}
        client._handle_minigame_storage("Retrieved", {"keys": {"race": quality(4, 960), "score": 30}})
        client._handle_minigame_storage("SetReply", {"key": "race", "value": quality(4, 1200)})
        self.assertEqual(client.minigame_bests[4], 960)
        self.assertEqual(client.minigame_bests[0], 30)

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
