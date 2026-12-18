"""Player-facing Minigame states and server-confirmed check progress."""

from types import SimpleNamespace
from unittest import TestCase

from ..client.ui.tracker.minigames_state import build_minigame_snapshot
from ..data.minigames import CHECK_TYPES, MINIGAMES, SAVE_INDEX_TO_GAME, freeze_task_targets
from ..items import ITEM_TABLE
from ..locations import LOCATION_TABLE


class TestMinigameTracker(TestCase):
    def fixture(self):
        handler = SimpleNamespace(
            minigame_status="Ready",
            minigame_bests=[0] * 18,
            minigame_totals=[0] * 18,
            minigame_unlocked=0,
            _sent_locations=set(),
            _awaiting_item_history=False,
        )
        ctx = SimpleNamespace(
            slot_data={"minigames": True, "minigame_protocol_version": 2},
            client_handler=handler,
            items_received=[],
            checked_locations=set(),
            missing_locations={LOCATION_TABLE[game.location_name(tier)] for game in MINIGAMES for tier in CHECK_TYPES},
            bizhawk_ctx=SimpleNamespace(connection_status=SimpleNamespace(name="CONNECTED")),
            server=SimpleNamespace(socket=SimpleNamespace(closed=False)),
        )
        return ctx, handler

    def test_every_game_identifiable_and_item_locked_in_native_menu_order(self):
        ctx, handler = self.fixture()
        handler.minigame_unlocked = (1 << 18) - 1  # RAM alone cannot prove Pass ownership.
        snapshot = build_minigame_snapshot(ctx)
        self.assertEqual(tuple(game.index for game in snapshot.games), SAVE_INDEX_TO_GAME)
        self.assertEqual((snapshot.passes, snapshot.checked, snapshot.total), (0, 0, 54))
        for game in snapshot.games:
            self.assertEqual(game.access, "Locked")
            self.assertIn(game.pass_name, game.access_detail)
            self.assertEqual(tuple(check.name for check in game.checks), ("Entry", "Performance", "Collection"))
            self.assertTrue(all(check.state == "locked" for check in game.checks))
            self.assertTrue(game.recognition and game.menu_hint and game.instructions)

    def test_received_pass_and_pending_rom_write_have_distinct_help(self):
        ctx, handler = self.fixture()
        ctx.items_received = [SimpleNamespace(item=ITEM_TABLE[MINIGAMES[0].item_name][0])]
        game = next(game for game in build_minigame_snapshot(ctx).games if game.index == 0)
        self.assertEqual(game.access, "Unlocked")
        self.assertIn("waiting for ROM sync", game.access_detail)
        handler.minigame_unlocked = 1
        game = next(game for game in build_minigame_snapshot(ctx).games if game.index == 0)
        self.assertEqual(game.access_detail, "Pass received")

    def test_earned_sent_and_server_confirmed_checks_are_distinct(self):
        ctx, handler = self.fixture()
        lakitu = MINIGAMES[0]
        ctx.items_received = [SimpleNamespace(item=ITEM_TABLE[lakitu.item_name][0])]
        targets = freeze_task_targets(ctx.slot_data)[lakitu.key]
        handler.minigame_bests[0] = max(targets["entry"], targets["performance"])
        handler.minigame_totals[0] = targets["collection"]
        entry = LOCATION_TABLE[lakitu.location_name("entry")]
        handler._sent_locations.add(entry)
        snapshot = build_minigame_snapshot(ctx)
        game = next(game for game in snapshot.games if game.index == 0)
        self.assertEqual(tuple(m.state for m in game.checks), ("submitted", "earned", "earned"))
        self.assertEqual(snapshot.checked, 0)
        ctx.checked_locations.add(entry)
        self.assertEqual(build_minigame_snapshot(ctx).checked, 1)
        ctx.checked_locations.update(LOCATION_TABLE[MINIGAMES[0].location_name(t)] for t in CHECK_TYPES)
        snapshot = build_minigame_snapshot(ctx)
        self.assertEqual(snapshot.unfinished_unlocked, 0)
        self.assertTrue(next(game for game in snapshot.games if game.index == 0).complete)

    def test_selected_games_and_optional_checks_do_not_invent_active_checks(self):
        ctx, handler = self.fixture()
        ctx.slot_data.update(minigame_selection=["wanted"], minigame_checks=["entry"])
        snapshot = build_minigame_snapshot(ctx)
        self.assertEqual(len(snapshot.games), 1)
        self.assertEqual(snapshot.total, 1)
        self.assertEqual(tuple(m.state for m in snapshot.games[0].checks), ("locked", "inactive", "inactive"))

    def test_empty_disconnected_and_invalid_states_explain_the_next_step(self):
        ctx, handler = self.fixture()
        ctx.slot_data = None
        snapshot = build_minigame_snapshot(ctx)
        self.assertEqual(snapshot.status, "")
        self.assertEqual(snapshot.detail, "Connect to a seed to load progress.")
        self.assertFalse(snapshot.games)
        ctx.slot_data = {}
        self.assertEqual(build_minigame_snapshot(ctx).status, "Minigames not enabled")
        ctx.slot_data = {"minigames": True, "minigame_protocol_version": 2}
        ctx.server = None
        snapshot = build_minigame_snapshot(ctx)
        self.assertEqual(snapshot.detail, "Connect to a seed to load progress.")
        self.assertFalse(snapshot.enabled)
        self.assertFalse(snapshot.games)
        ctx.server = SimpleNamespace(socket=SimpleNamespace(closed=True))
        self.assertEqual(build_minigame_snapshot(ctx).detail, "Connect to a seed to load progress.")
        ctx.server = SimpleNamespace(socket=SimpleNamespace(closed=False))
        self.assertEqual(len(build_minigame_snapshot(ctx).games), 18)
        handler.minigame_status = "ROM/seed mismatch - regenerate patch and cold boot"
        self.assertEqual(build_minigame_snapshot(ctx).tone, "error")
        self.assertIn("cold boot", build_minigame_snapshot(ctx).detail)

    def test_history_sync_never_shows_stale_passes_as_unlocked(self):
        ctx, handler = self.fixture()
        ctx.items_received = [SimpleNamespace(item=ITEM_TABLE[MINIGAMES[0].item_name][0])]
        handler._awaiting_item_history = True
        snapshot = build_minigame_snapshot(ctx)
        self.assertEqual(snapshot.status, "Syncing items")
        self.assertEqual(snapshot.passes, 0)
        self.assertTrue(all(game.access == "Checking Pass" for game in snapshot.games))

    def test_cached_results_cannot_show_earned_checks_for_locked_games(self):
        ctx, handler = self.fixture()
        handler.minigame_bests[12] = 3
        game = next(game for game in build_minigame_snapshot(ctx).games if game.key == "picture_poker")
        self.assertEqual(game.access, "Locked")
        self.assertTrue(all(check.state == "locked" for check in game.checks))

    def test_timing_and_visit_units_are_clear_and_targets_follow_the_seed(self):
        ctx, handler = self.fixture()
        ctx.slot_data["minigame_task_targets"] = freeze_task_targets(ctx.slot_data)
        ctx.slot_data["minigame_task_targets"]["snowball_slalom"]["performance"] = 1100
        handler.minigame_bests[4] = 1100
        games = {game.key: game for game in build_minigame_snapshot(ctx).games}
        self.assertEqual(games["snowball_slalom"].best, "18.33 s")
        self.assertEqual(games["snowball_slalom"].checks[1].goal, "≤ 18.33 s")
        self.assertIn("lower is better", games["snowball_slalom"].measurement)
        self.assertEqual(games["memory_match"].best_label, "Best visit")
        self.assertIn("one visit", games["picture_poker"].measurement)

    def test_invalid_seed_settings_produce_a_readable_error(self):
        ctx, handler = self.fixture()
        ctx.slot_data["minigame_checks"] = []
        snapshot = build_minigame_snapshot(ctx)
        self.assertEqual(snapshot.tone, "error")
        self.assertFalse(snapshot.games)
