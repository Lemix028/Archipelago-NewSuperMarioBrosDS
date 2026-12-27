"""Seed-stable per-game difficulty pools, YAML and frozen client/tracker data."""

from copy import deepcopy
from io import StringIO
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from Options import OptionError
from yaml import safe_load

from test.general import gen_steps, setup_multiworld
from worlds.AutoWorld import call_all

from .. import NSMBDSWorld
from ..client.ui.tracker.minigames_state import build_minigame_snapshot
from ..data.minigames import (
    DIFFICULTIES,
    MINIGAMES,
    checks_for_game,
    freeze_task_targets,
    generate_minigame_difficulties,
)


RANDOM_OPTIONS = {
    "minigames": True,
    "minigame_checks": ["entry", "performance", "collection"],
    "minigame_difficulty": "randomized",
    "minigame_difficulty_pool": ["easy", "normal"],
}


class TestMinigameDifficultyPools(TestCase):
    def test_pool_order_duplicates_and_other_options_do_not_change_choices(self):
        expected = generate_minigame_difficulties(RANDOM_OPTIONS, "123", 1)
        self.assertEqual(set(expected.values()), {"easy", "normal"})
        changed = {
            **RANDOM_OPTIONS,
            "minigame_difficulty_pool": ["normal", "easy", "normal"],
            "minigame_checks": ["performance"],
            "minigame_collection_length": "long",
        }
        self.assertEqual(generate_minigame_difficulties(changed, "123", 1), expected)
        changed["minigame_selection"] = ["wanted", "snowball_slalom", "memory_match"]
        self.assertEqual(
            generate_minigame_difficulties(changed, "123", 1),
            {key: expected[key] for key in changed["minigame_selection"]},
        )

    def test_seed_and_player_both_affect_the_per_game_choices(self):
        original = generate_minigame_difficulties(RANDOM_OPTIONS, "123", 1)
        self.assertNotEqual(generate_minigame_difficulties(RANDOM_OPTIONS, "456", 1), original)
        self.assertNotEqual(generate_minigame_difficulties(RANDOM_OPTIONS, "123", 2), original)
        self.assertEqual(generate_minigame_difficulties(RANDOM_OPTIONS, "123", 1), original)

    def test_single_profile_fixed_modes_and_overrides_have_clear_priority(self):
        for difficulty in DIFFICULTIES:
            with self.subTest(difficulty=difficulty):
                singleton = {**RANDOM_OPTIONS, "minigame_difficulty_pool": [difficulty]}
                self.assertEqual(set(generate_minigame_difficulties(singleton, "123", 1).values()), {difficulty})
                fixed = {**RANDOM_OPTIONS, "minigame_difficulty": difficulty, "minigame_difficulty_pool": []}
                self.assertEqual(set(generate_minigame_difficulties(fixed, "123", 1).values()), {difficulty})
        original = generate_minigame_difficulties(RANDOM_OPTIONS, "123", 1)
        overridden = {**RANDOM_OPTIONS, "minigame_difficulty_overrides": {"wanted": "hard"}}
        self.assertEqual(generate_minigame_difficulties(overridden, "123", 1), {**original, "wanted": "hard"})

    def test_invalid_pools_and_unresolved_random_targets_are_rejected(self):
        for pool in ([], ["impossible"], ["randomized"], [True], "easy", {"easy": 1}):
            with self.subTest(pool=pool), self.assertRaisesRegex(ValueError, "Minigame Difficulty Pool"):
                generate_minigame_difficulties({**RANDOM_OPTIONS, "minigame_difficulty_pool": pool}, "123", 1)
        with self.assertRaisesRegex(ValueError, "requires frozen per-game difficulties"):
            freeze_task_targets(RANDOM_OPTIONS)
        with self.assertRaisesRegex(OptionError, "at least one difficulty"):
            setup_multiworld(NSMBDSWorld, options={**RANDOM_OPTIONS, "minigame_difficulty_pool": []})
        disabled = setup_multiworld(NSMBDSWorld, options={**RANDOM_OPTIONS, "minigames": False,
                                                        "minigame_difficulty_pool": []})
        self.assertFalse(disabled.worlds[1].fill_slot_data()["minigame_difficulties"])

    def test_empty_minigame_selection_and_checks_are_option_errors_only_when_enabled(self):
        for field in ("minigame_selection", "minigame_checks"):
            with self.subTest(field=field):
                with self.assertRaises(OptionError):
                    setup_multiworld(NSMBDSWorld, options={**RANDOM_OPTIONS, field: []})
                disabled = setup_multiworld(
                    NSMBDSWorld, options={**RANDOM_OPTIONS, "minigames": False, field: []}
                )
                self.assertFalse(disabled.worlds[1].minigame_difficulties)


class TestRandomMinigameGeneration(TestCase):
    def test_yaml_generates_and_freezes_each_profile_and_its_matching_target(self):
        options = safe_load("""
            minigames: true
            minigame_checks: [entry, performance, collection]
            minigame_difficulty: randomized
            minigame_difficulty_pool: [easy, normal]
            minigame_collection_length: short
            minigame_item_placement: progression
        """)
        world = setup_multiworld(NSMBDSWorld, seed=123, options=options).worlds[1]
        slot = world.fill_slot_data()
        self.assertEqual(slot["minigame_difficulty"], "randomized")
        self.assertEqual(set(slot["minigame_difficulty_pool"]), {"easy", "normal"})
        self.assertEqual(set(slot["minigame_difficulties"].values()), {"easy", "normal"})
        normal = freeze_task_targets({**RANDOM_OPTIONS, "minigame_difficulty": "normal"})
        for game in MINIGAMES:
            profile = slot["minigame_difficulties"][game.key]
            targets = slot["minigame_task_targets"][game.key]
            self.assertEqual(targets["performance"], game.performance_targets[profile])
            self.assertEqual(targets["entry"], normal[game.key]["entry"])
            self.assertEqual(targets["collection"], normal[game.key]["collection"])
        state = world.random.getstate()
        self.assertEqual(world.fill_slot_data(), slot)
        self.assertEqual(world.random.getstate(), state)

    def test_tracker_restores_profiles_and_targets_without_rerolling_or_rebalancing(self):
        original = setup_multiworld(NSMBDSWorld, seed=123, options=RANDOM_OPTIONS).worlds[1].fill_slot_data()
        original["minigame_task_targets"]["wanted"]["performance"] = 99
        reconstructed = setup_multiworld(NSMBDSWorld, steps=(), seed=999)
        reconstructed.re_gen_passthrough = {NSMBDSWorld.game: deepcopy(original)}
        with patch("worlds.nsmbds.generate_minigame_difficulties", side_effect=AssertionError("Rerolled a frozen seed")):
            for step in gen_steps:
                call_all(reconstructed, step)
        restored = reconstructed.worlds[1].fill_slot_data()
        self.assertEqual(restored["minigame_difficulties"], original["minigame_difficulties"])
        self.assertEqual(restored["minigame_task_targets"], original["minigame_task_targets"])
        with patch("worlds.nsmbds.data.minigames.freeze_task_targets", side_effect=AssertionError("Rebuilt frozen targets")):
            wanted = next(game for game in MINIGAMES if game.key == "wanted")
            self.assertEqual(checks_for_game(wanted, restored)[1].target, 99)

    def test_incomplete_randomized_slot_data_cannot_reroll(self):
        original = setup_multiworld(NSMBDSWorld, seed=123, options=RANDOM_OPTIONS).worlds[1].fill_slot_data()
        for field in ("minigame_difficulties", "minigame_task_targets"):
            with self.subTest(field=field):
                incomplete = deepcopy(original)
                incomplete.pop(field)
                reconstructed = setup_multiworld(NSMBDSWorld, steps=(), seed=999)
                reconstructed.re_gen_passthrough = {NSMBDSWorld.game: incomplete}
                with self.assertRaisesRegex(ValueError, "missing frozen per-game"):
                    call_all(reconstructed, "generate_early")

    def test_client_and_spoiler_show_each_frozen_profile(self):
        world = setup_multiworld(NSMBDSWorld, seed=123, options=RANDOM_OPTIONS).worlds[1]
        slot = world.fill_slot_data()
        ctx = SimpleNamespace(
            slot_data=slot,
            client_handler=SimpleNamespace(minigame_status="Ready", minigame_bests=[0] * 18,
                                           minigame_unlocked=0, _sent_locations=set()),
            server=SimpleNamespace(socket=SimpleNamespace(closed=False)),
            bizhawk_ctx=SimpleNamespace(connection_status=SimpleNamespace(name="CONNECTED")),
        )
        snapshot = build_minigame_snapshot(ctx)
        self.assertEqual(snapshot.tone, "ready")
        self.assertIn("Performance: randomized (easy, normal)", snapshot.detail)
        for game in snapshot.games:
            self.assertIn(f"Performance profile: {slot['minigame_difficulties'][game.key]}", game.measurement)
        spoiler = StringIO()
        world.write_spoiler_header(spoiler)
        for game in MINIGAMES:
            self.assertIn(f"{game.name}: {slot['minigame_difficulties'][game.key]}", spoiler.getvalue())
