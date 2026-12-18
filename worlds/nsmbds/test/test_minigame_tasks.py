"""Task selection, frozen profiles, native recovery and player presentation."""

import itertools
import struct
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch

from test.general import gen_steps, setup_multiworld
from worlds.AutoWorld import call_all

from .. import NSMBDSWorld
from ..client import NSMBDSClient
from ..client.features.minigames import quality
from ..client.ui.tracker.minigames_state import build_minigame_snapshot
from ..data.minigames import (
    CHECK_TYPES,
    MAX_MINIGAME_RESULT,
    MINIGAME_CONTROL,
    MINIGAMES,
    checks_for_game,
    freeze_task_targets,
)
from ..items import ITEM_TABLE
from ..locations import LOCATION_TABLE


class TestTaskGeneration(TestCase):
    def test_every_type_subset_creates_exact_checks_and_passes(self):
        for size in (1, 2, 3):
            for checks in itertools.combinations(CHECK_TYPES, size):
                with self.subTest(checks=checks):
                    mw = setup_multiworld(NSMBDSWorld, seed=123, options={"minigames": True, "minigame_checks": checks})
                    locations = [loc for loc in mw.get_locations(1) if loc.name.startswith("Minigame - ")]
                    self.assertEqual(len(locations), 18 * size)
                    self.assertEqual(
                        {loc.name for loc in locations}, {g.location_name(c) for g in MINIGAMES for c in checks}
                    )
                    self.assertEqual(sum(i.name.endswith(" Minigame Pass") for i in mw.itempool), 18)
                    self.assertTrue(all(not loc.can_reach(mw.state) for loc in locations))

    def test_invalid_configuration_has_clear_errors(self):
        for options, message in (
            ({"minigame_checks": []}, "at least one Minigame Check"),
            ({"minigame_selection": []}, "at least one game"),
            ({"minigame_difficulty_overrides": {"wanted": "impossible"}}, "easy, normal or hard"),
        ):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, message):
                setup_multiworld(NSMBDSWorld, options={"minigames": True, **options})

    def test_no_passes_keeps_selected_checks_reachable_and_round_trips_in_slot_data(self):
        options = {
            "minigames": True,
            "minigame_passes": False,
            "minigame_selection": ["wanted", "memory_match"],
        }
        original = setup_multiworld(NSMBDSWorld, seed=123, options=options)
        slot = original.worlds[1].fill_slot_data()
        self.assertIs(slot["minigame_passes"], False)
        self.assertNotIn("minigame_medal_tiers", slot["options"])

        reconstructed = setup_multiworld(NSMBDSWorld, steps=(), seed=999)
        reconstructed.re_gen_passthrough = {NSMBDSWorld.game: slot}
        for step in gen_steps:
            call_all(reconstructed, step)
        for mw in (original, reconstructed):
            locations = [loc for loc in mw.get_locations(1) if loc.name.startswith("Minigame - ")]
            self.assertEqual(len(locations), 6)
            self.assertTrue(all(loc.can_reach(mw.state) for loc in locations))
            self.assertFalse(any(item.name.endswith(" Minigame Pass") for item in mw.itempool))

    def test_profiles_are_independent_and_timing_is_lower_is_better(self):
        base = {"minigames": True, "minigame_checks": CHECK_TYPES}
        normal = freeze_task_targets(base)
        hard = freeze_task_targets({**base, "minigame_difficulty": "hard"})
        long = freeze_task_targets({**base, "minigame_collection_length": "long"})
        overridden = freeze_task_targets({**base, "minigame_difficulty_overrides": {"wanted": "hard"}})
        for game in MINIGAMES:
            key = game.key
            self.assertEqual(normal[key]["entry"], hard[key]["entry"])
            self.assertEqual(normal[key]["collection"], hard[key]["collection"])
            self.assertEqual(normal[key]["performance"], long[key]["performance"])
            self.assertGreater(long[key]["collection"], normal[key]["collection"])
            self.assertEqual(overridden[key], hard[key] if key == "wanted" else normal[key])
        self.assertLess(hard["snowball_slalom"]["performance"], normal["snowball_slalom"]["performance"])

    def test_every_game_requires_a_better_result_for_each_difficulty(self):
        profiles = [
            {"minigames": True, "minigame_checks": ["performance"], "minigame_difficulty": difficulty}
            for difficulty in ("easy", "normal", "hard")
        ]
        for game in MINIGAMES:
            with self.subTest(game=game.key):
                checks = [checks_for_game(game, options)[0] for options in profiles]
                for difficulty, check in enumerate(checks):
                    self.assertEqual(
                        [goal.earned(check.target) for goal in checks],
                        [level <= difficulty for level in range(3)],
                        "Reaching a difficulty target must not also complete a harder target",
                    )

    def test_tracker_reconstructs_frozen_tasks(self):
        original = setup_multiworld(NSMBDSWorld, seed=123, options={"minigames": True})
        slot = original.worlds[1].fill_slot_data()
        slot["minigame_task_targets"]["wanted"]["performance"] = 99
        mw = setup_multiworld(NSMBDSWorld, steps=(), seed=999)
        mw.re_gen_passthrough = {NSMBDSWorld.game: slot}
        for step in gen_steps:
            call_all(mw, step)
        names = {loc.name for loc in mw.get_locations(1) if loc.name.startswith("Minigame - ")}
        self.assertEqual(len(names), 54)
        self.assertIn(MINIGAMES[0].location_name("entry"), names)
        self.assertEqual(mw.worlds[1].fill_slot_data()["minigame_task_targets"]["wanted"]["performance"], 99)

    def test_tracker_rejects_removed_minigame_protocol(self):
        original = setup_multiworld(NSMBDSWorld, seed=123, options={"minigames": True})
        slot = original.worlds[1].fill_slot_data()
        slot["minigame_protocol_version"] = 1
        mw = setup_multiworld(NSMBDSWorld, steps=(), seed=999)
        mw.re_gen_passthrough = {NSMBDSWorld.game: slot}
        with self.assertRaisesRegex(ValueError, "Unsupported Minigame protocol"):
            call_all(mw, "generate_early")


class TestTaskClient(IsolatedAsyncioTestCase):
    def fixture(self):
        client = NSMBDSClient()
        client._awaiting_item_history = False
        data = {
            "minigames": True,
            "minigame_checks": list(CHECK_TYPES),
            "minigame_protocol_version": 2,
            "minigame_seed": "ab" * 16,
        }
        data["minigame_task_targets"] = freeze_task_targets(data)
        ctx = SimpleNamespace(
            slot_data=data,
            slot=1,
            team=0,
            bizhawk_ctx=object(),
            items_received=[SimpleNamespace(item=ITEM_TABLE[g.item_name][0]) for g in MINIGAMES],
            checked_locations=set(),
            missing_locations={LOCATION_TABLE[g.location_name(c)] for g in MINIGAMES for c in CHECK_TYPES},
            send_msgs=AsyncMock(),
            client_handler=client,
            server=SimpleNamespace(socket=SimpleNamespace(open=True, closed=False)),
        )
        with patch("Utils.persistent_load", return_value={}):
            client._configure_minigames(ctx)
        client._persist_minigame_bests = Mock()
        block = bytearray(224)
        block[:4] = b"APMG"
        struct.pack_into("<II", block, 4, 2, (1 << 18) - 1)
        block[104:112] = bytes.fromhex("cd" * 8)
        block[112:128] = bytes.fromhex(data["minigame_seed"])
        return client, ctx, block

    async def poll(self, client, ctx, block, writes=True):
        with (
            patch("worlds._bizhawk.read", AsyncMock(return_value=[struct.pack("<I", 1), bytes(block)])),
            patch("worlds._bizhawk.guarded_write", AsyncMock(return_value=writes)) as writer,
        ):
            await client._poll_minigames(ctx, server_connected=True)
        return writer

    def recovered(self, client, values=None):
        if not client._minigame_session_confirmed:
            self.session(client)
        client._handle_minigame_storage(
            "Retrieved",
            {"keys": {key: (values or {}).get(metric) for key, metric in client._minigame_storage_keys.items()}},
        )

    async def test_no_passes_allows_submission_and_unlocked_tracker_state(self):
        client, ctx, block = self.fixture()
        ctx.slot_data["minigame_passes"] = False
        ctx.items_received = []
        self.recovered(client)
        entry = checks_for_game(MINIGAMES[0], ctx.slot_data)[0]
        struct.pack_into("<I", block, 16, entry.target)

        game = next(game for game in build_minigame_snapshot(ctx).games if game.key == "lakitu_launch")
        self.assertEqual(game.access, "Unlocked")
        self.assertEqual(tuple(check.state for check in game.checks), ("open", "open", "open"))

        writer = await self.poll(client, ctx, block)
        self.assertIn((MINIGAME_CONTROL + 12, [255, 255, 3, 0], "Main RAM"), writer.await_args.args[1])
        location = LOCATION_TABLE[MINIGAMES[0].location_name("entry")]
        self.assertEqual(client._sent_locations, {location})
        game = next(game for game in build_minigame_snapshot(ctx).games if game.key == "lakitu_launch")
        self.assertEqual(game.checks[0].state, "submitted")

    def session(self, client, value="cd" * 16, saved=None):
        with patch("Utils.persistent_load", return_value=saved or {}):
            client._handle_minigame_storage("SetReply", {"key": client._minigame_session_key, "value": value})

    async def test_session_is_confirmed_before_loading_or_uploading_cached_progress(self):
        client, ctx, block = self.fixture()
        old_key = f"arcade_v2_{ctx.slot_data['minigame_seed']}_0_1"
        old = {"best_4": quality(4, 1140), "total_4": 1, "best_12": 3, "total_12": 3}
        saved = {"nsmbds": {old_key: old}}
        with patch("Utils.persistent_load", return_value=saved):
            client._configure_minigames(ctx)
        self.assertFalse(any(client.minigame_bests))
        self.assertFalse(any(client.minigame_totals))
        writer = await self.poll(client, ctx, block)
        writer.assert_not_awaited()
        request = ctx.send_msgs.await_args.args[0][0]
        self.assertEqual(request["key"], client._minigame_session_key)
        self.assertEqual(request["operations"], [])
        self.assertTrue(request["want_reply"])
        self.assertEqual(len(request["default"]), 32)
        self.assertFalse(client._sent_locations)
        self.session(client, saved=saved)
        self.assertFalse(any(client.minigame_bests), "Unscoped older test runs are not the current server save")
        self.assertEqual(saved["nsmbds"][old_key], old)

    async def test_new_server_save_clears_old_ram_even_with_the_same_seed(self):
        client, ctx, block = self.fixture()
        self.recovered(client, {"best_4": quality(4, 1140), "total_4": 1, "best_12": 3, "total_12": 3})
        old_key = client._minigame_journal_key()
        struct.pack_into("<I", block, 16 + 4 * 4, 1140)
        struct.pack_into("<I", block, 16 + 12 * 4, 3)
        struct.pack_into("<I", block, 128 + 4 * 4, 1)
        struct.pack_into("<I", block, 128 + 12 * 4, 3)
        struct.pack_into("<6I", block, 200, 9, 9, 9, 9, 9, 3)
        client._configure_minigames(ctx)
        self.session(client, "ef" * 16)
        self.recovered(client)
        self.assertNotEqual(client._minigame_journal_key(), old_key)
        writer = await self.poll(client, ctx, block)
        self.assertFalse(any(client.minigame_bests))
        self.assertFalse(any(client.minigame_totals))
        self.assertFalse(client._sent_locations)
        writes = {addr - MINIGAME_CONTROL: bytes(value) for addr, value, _ in writer.await_args.args[1]}
        self.assertEqual(writes[16 + 4 * 4], bytes(4))
        self.assertEqual(writes[16 + 12 * 4], bytes(4))
        self.assertEqual(writes[128 + 12 * 4], bytes(4))
        self.assertEqual(writes[104], bytes.fromhex("ef" * 8))
        self.assertIn((MINIGAME_CONTROL, list(block), "Main RAM"), writer.await_args.args[2])
        self.assertEqual(struct.unpack("<I", writes[204])[0], 1)
        self.assertEqual(struct.unpack("<I", writes[212])[0], 1)

    async def test_reconnect_and_client_restart_restore_only_the_same_server_save(self):
        client, ctx, block = self.fixture()
        self.recovered(client, {"best_12": 2, "total_12": 2})
        key = client._minigame_journal_key()
        saved = {"nsmbds": {key: client._task_progress_values()}}
        client._configure_minigames(ctx)
        self.session(client, saved=saved)
        self.recovered(client)
        self.assertEqual(client.minigame_totals[12], 2)
        restarted = NSMBDSClient()
        restarted._configure_minigames(ctx)
        self.session(restarted, saved=saved)
        self.recovered(restarted)
        self.assertEqual(restarted.minigame_bests[12], 2)
        self.assertEqual(restarted.minigame_totals[12], 2)
        self.assertEqual(restarted._minigame_journal_key(), key)

    async def test_existing_server_progress_survives_first_session_marker_install(self):
        client, ctx, block = self.fixture()
        block[104:112] = bytes(8)
        self.recovered(client, {"best_12": 2, "total_12": 2})
        writer = await self.poll(client, ctx, block)
        self.assertEqual(client.minigame_totals[12], 2)
        writes = {addr - MINIGAME_CONTROL: bytes(value) for addr, value, _ in writer.await_args.args[1]}
        self.assertEqual(struct.unpack("<I", writes[128 + 12 * 4])[0], 2)
        self.assertEqual(writes[104], bytes.fromhex("cd" * 8))

    async def test_invalid_session_and_failed_marker_write_never_submit_checks(self):
        client, ctx, block = self.fixture()
        self.session(client, "not a session")
        writer = await self.poll(client, ctx, block)
        writer.assert_not_awaited()
        self.assertIn("Invalid", client.minigame_status)
        self.assertFalse(client._sent_locations)
        client, ctx, block = self.fixture()
        self.recovered(client)
        block[104:112] = bytes(8)
        await self.poll(client, ctx, block, writes=False)
        self.assertEqual(client.minigame_status, "Sync pending")
        self.assertEqual(client._minigame_claims["allocator"], 0)
        self.assertFalse(client._sent_locations)
        client, ctx, block = self.fixture()
        self.recovered(client)
        block[104:112] = bytes(8)
        client._persist_minigame_bests.side_effect = OSError("disk unavailable")
        with self.assertRaises(OSError):
            await self.poll(client, ctx, block)
        self.assertIn("Saving results failed", client.minigame_status)
        self.assertFalse(client._sent_locations)

    def test_ui_waits_for_session_and_progress_recovery_before_showing_earned(self):
        client, ctx, _block = self.fixture()
        client.minigame_bests[12] = 3
        client.minigame_totals[12] = 3
        game = next(g for g in build_minigame_snapshot(ctx).games if g.key == "picture_poker")
        self.assertEqual(game.best, "No result yet")
        self.assertTrue(all(check.state != "earned" for check in game.checks))
        self.session(client)
        client.minigame_bests[12] = 3
        client.minigame_totals[12] = 3
        game = next(g for g in build_minigame_snapshot(ctx).games if g.key == "picture_poker")
        self.assertEqual(game.best, "No result yet")
        self.recovered(client)
        game = next(g for g in build_minigame_snapshot(ctx).games if g.key == "picture_poker")
        self.assertEqual(game.best, "3 hands")
        self.assertEqual(game.checks[0].state, "earned")

    async def test_recovery_barrier_then_every_game_sends_only_selected_types_once(self):
        client, ctx, block = self.fixture()
        for i, game in enumerate(MINIGAMES):
            goals = checks_for_game(game, ctx.slot_data)
            struct.pack_into("<I", block, 16 + i * 4, goals[1].target)
            struct.pack_into("<I", block, 128 + i * 4, goals[2].target)
        writer = await self.poll(client, ctx, block)
        writer.assert_not_awaited()
        self.assertFalse(client._sent_locations)
        self.assertEqual(client.minigame_status, "Syncing saved progress")
        self.recovered(client)
        await self.poll(client, ctx, block)
        self.assertEqual(len(client._sent_locations), 54)
        count = ctx.send_msgs.await_count
        await self.poll(client, ctx, block)
        self.assertEqual(ctx.send_msgs.await_count, count)
        client._sent_locations.clear()
        ctx.slot_data["minigame_checks"] = ["collection"]
        await self.poll(client, ctx, block)
        self.assertEqual(client._sent_locations, {LOCATION_TABLE[g.location_name("collection")] for g in MINIGAMES})

    async def test_rewind_restores_counters_and_claims_before_unlock_in_one_transaction(self):
        client, ctx, block = self.fixture()
        card = (8 << 64) | (2 << 32) | 2
        self.recovered(client, {"total_0": 30, "allocator": 9, "score": 9, "card": card})
        writer = await self.poll(client, ctx, block)
        writes = {addr - MINIGAME_CONTROL: bytes(value) for addr, value, _ in writer.await_args.args[1]}
        self.assertEqual(struct.unpack("<I", writes[128])[0], 30)
        self.assertEqual(struct.unpack("<I", writes[200])[0], 9)
        self.assertEqual(struct.unpack("<I", writes[216])[0], 8)
        self.assertEqual(struct.unpack("<I", writes[92])[0], 2)
        self.assertIn(12, writes)
        self.assertNotIn(88, writes)
        self.assertNotIn(204, writes)
        self.assertNotIn(212, writes)
        self.assertIn((MINIGAME_CONTROL + 112, list(block[112:224]), "Main RAM"), writer.await_args.args[2])
        self.assertEqual(client.minigame_totals[0], 30)
        await self.poll(client, ctx, block)
        self.assertEqual(client.minigame_totals[0], 30, "Repeated snapshots cannot add totals")

    async def test_history_disk_and_guard_failures_cannot_submit_or_unlock(self):
        client, ctx, block = self.fixture()
        self.recovered(client)
        struct.pack_into("<I", block, 16, 30)
        client._awaiting_item_history = True
        await self.poll(client, ctx, block)
        self.assertFalse(client._sent_locations)

        self.assertEqual(client.minigame_unlocked, 0)
        client._awaiting_item_history = False
        await self.poll(client, ctx, block, writes=False)
        self.assertFalse(client._sent_locations)
        self.assertEqual(client.minigame_unlocked, 0)
        client._minigame_journal_dirty = True
        client._persist_minigame_bests.side_effect = OSError("disk unavailable")
        with self.assertRaises(OSError):
            await self.poll(client, ctx, block)
        self.assertFalse(client._sent_locations)

    async def test_stale_offline_replay_cannot_inflate_totals(self):
        client, ctx, block = self.fixture()
        self.recovered(client, {"total_0": 30, "allocator": 9, "score": 9})
        struct.pack_into("<I", block, 128, 100)
        struct.pack_into("<III", block, 200, 5, 5, 5)
        await self.poll(client, ctx, block)
        self.assertEqual(client.minigame_totals[0], 30)
        struct.pack_into("<III", block, 200, 10, 10, 10)
        struct.pack_into("<I", block, 128, 31)
        await self.poll(client, ctx, block)
        self.assertEqual(client.minigame_totals[0], 31)

    async def test_collection_is_independent_of_performance_and_race_direction(self):
        client, ctx, block = self.fixture()
        self.recovered(client)
        ctx.slot_data["minigame_checks"] = ["collection"]
        for i in (0, 1, 2, 3, 4):
            struct.pack_into(
                "<I", block, 128 + i * 4, ctx.slot_data["minigame_task_targets"][MINIGAMES[i].key]["collection"]
            )
        await self.poll(client, ctx, block)
        self.assertEqual(len(client._sent_locations), 5)
        self.assertFalse(any(client.minigame_bests))
        race = checks_for_game(MINIGAMES[4], ctx.slot_data)[0]
        self.assertFalse(race.earned(900, race.target - 1))
        self.assertTrue(race.earned(0, race.target))
        snapshot = build_minigame_snapshot(ctx)
        self.assertEqual(snapshot.total, 18)
        game = next(g for g in snapshot.games if g.key == "snowball_slalom")
        self.assertEqual(tuple(m.name for m in game.checks), ("Entry", "Performance", "Collection"))
        self.assertEqual(game.checks[2].goal, f"{race.target} / {race.target} finishes total")
        self.assertEqual(game.checks[0].state, "inactive")

    def test_frozen_profile_rejects_malformed_data_and_validates_boundaries(self):
        _client, ctx, _block = self.fixture()
        for game in MINIGAMES:
            for check in checks_for_game(game, ctx.slot_data):
                self.assertFalse(check.earned(0, 0))
                best = check.target if not check.cumulative else 0
                total = check.target if check.cumulative else 0
                self.assertTrue(check.earned(best, total))
                self.assertFalse(check.earned(MAX_MINIGAME_RESULT + 1, 0))
        ctx.slot_data["minigame_task_targets"]["wanted"]["entry"] = True
        self.assertEqual(build_minigame_snapshot(ctx).tone, "error")
