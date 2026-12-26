"""Unit tests for NSMBDS YAML option combinations."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from BaseClasses import ItemClassification, LocationProgressType
from test.general import setup_multiworld

from ..data.star_coin_gates import STAR_COIN_GATES, TOTAL_STAR_COIN_GATE_COST
from ..items import FILLER_ITEM_WEIGHTS, KEY_ITEM_NAMES
from ..locations import (
    BLOCKSANITY_DEFINITIONS,
    BOSS_LOCATION_NAMES,
    ONE_UP_BLOCK_DEFINITIONS,
    WORLD_6_2_BONUS_AREA_LOCATION_NAMES,
)
from ..options import (
    CannonRouteLogic,
    DeathLinkAmnesty,
    DeathLinkCooldownSeconds,
    DeathLinkEffect,
    DeathLinkGracePercentage,
    DeathLinkRandomEffects,
    FillerItems,
    LicenseMushroom,
    LicenseTouchscreenPocket,
    MusicRandomization,
    OneUpBlockChecks,
    RequiredStarCoins,
    SecondaryScreenBackground,
    SecretExitChecks,
    SecretExitShortcutLogic,
    SecretExitWorldUnlockLogic,
    StarCoinTracking,
    TrapPercentage,
    Traps,
    WorldSixTwoBonusArea,
)
from .bases import NSMBDSTestBase


def advancement_star_coins_behind_gates(test: NSMBDSTestBase) -> list:
    gated_regions = {gate.target_stage_name for gate in STAR_COIN_GATES}
    return [
        location
        for location in test.multiworld.get_locations(test.player)
        if location.parent_region.name in gated_regions
        and location.item is not None
        and location.item.name == "Star Coin"
        and location.item.advancement
    ]


def keys_behind_gates(test: NSMBDSTestBase) -> list:
    gated_regions = {gate.target_stage_name for gate in STAR_COIN_GATES}
    return [
        location
        for location in test.multiworld.get_locations(test.player)
        if location.parent_region.name in gated_regions
        and location.item is not None
        and location.item.name in KEY_ITEM_NAMES
    ]


class TestStarCoinsAlwaysIncluded(NSMBDSTestBase):
    """Star Coin checks and their randomized items are part of every seed."""

    def test_all_star_coin_checks_and_items_are_present(self) -> None:
        locations = [
            location for location in self.multiworld.get_locations(self.player)
            if "Star Coin" in location.name
        ]
        items = [item for item in self.multiworld.get_items() if item.name == "Star Coin"]
        self.assertEqual(len(locations), 240)
        self.assertEqual(len(items), 240)

    def test_gate_currency_progression_is_not_balanced_early(self) -> None:
        items = [item for item in self.multiworld.get_items() if item.name == "Star Coin"]
        advancement = [item for item in items if item.advancement]
        useful = [item for item in items if item.useful]
        self.assertEqual(TOTAL_STAR_COIN_GATE_COST, 160)
        self.assertEqual(len(advancement), 160)
        self.assertTrue(all(item.skip_in_prog_balancing for item in advancement))
        self.assertEqual(len(useful), 80)

    def test_required_gate_currency_is_never_behind_a_star_coin_sign(self) -> None:
        self.assertFalse(advancement_star_coins_behind_gates(self))

    def test_useful_star_coin_still_counts_as_gate_currency(self) -> None:
        item = next(
            item for item in self.multiworld.itempool
            if item.name == "Star Coin" and not item.advancement
        )
        before = self.multiworld.state.count("Star Coin", self.player)
        self.multiworld.state.collect(item, True)
        self.assertEqual(self.multiworld.state.count("Star Coin", self.player), before + 1)


class TestMaximumStarCoinGoalClassification(NSMBDSTestBase):
    options = {
        "goal": "star_coin_hunt",
        "required_star_coins": 240,
    }

    def test_all_coins_are_progression_for_a_240_coin_goal(self) -> None:
        items = [item for item in self.multiworld.get_items() if item.name == "Star Coin"]
        self.assertEqual(len(items), 240)
        self.assertTrue(all(
            item.advancement and item.skip_in_prog_balancing
            for item in items
        ))


class TestBalancingDefaults(NSMBDSTestBase):
    def test_goal_and_trap_defaults(self) -> None:
        self.assertEqual(RequiredStarCoins.range_start, 30)
        self.assertEqual(RequiredStarCoins.default, 80)
        self.assertEqual(TrapPercentage.default, 15)
        self.assertEqual(SecondaryScreenBackground.default, 0)
        self.assertEqual(SecondaryScreenBackground.options["classic_overworld"], 6)
        self.assertEqual(MusicRandomization.default, MusicRandomization.option_off)
        self.assertEqual(MusicRandomization.from_any("level").value, 1)
        self.assertEqual(MusicRandomization.from_any("level_and_worlds").value, 2)
        self.assertEqual(MusicRandomization.from_any("mixed_level_and_worlds").value, 3)
        self.assertEqual(StarCoinTracking.default, StarCoinTracking.option_instant)

    def test_star_coin_tracking_reaches_slot_data(self) -> None:
        self.assertEqual(
            self.world.fill_slot_data()["star_coin_tracking"],
            StarCoinTracking.option_instant,
        )

    def test_casual_defaults(self) -> None:
        self.assertEqual(OneUpBlockChecks.default, 0)
        self.assertEqual(WorldSixTwoBonusArea.default, 0)
        self.assertEqual(SecretExitChecks.default, 0)
        self.assertEqual(SecretExitShortcutLogic.default, 0)
        self.assertEqual(SecretExitWorldUnlockLogic.default, 0)
        self.assertEqual(CannonRouteLogic.default, 0)
        self.assertEqual(LicenseMushroom.default, 0)
        self.assertEqual(LicenseTouchscreenPocket.default, 0)

    def test_filler_and_trap_list_defaults(self) -> None:
        self.assertTrue(FillerItems.default)
        self.assertEqual(FillerItems.default, FillerItems.valid_keys)
        self.assertEqual(Traps.default, Traps.valid_keys)

    def test_death_link_defaults_and_ranges(self) -> None:
        self.assertEqual(DeathLinkAmnesty.range_start, 1)
        self.assertEqual(DeathLinkAmnesty.range_end, 30)
        self.assertEqual(DeathLinkAmnesty.default, 1)
        self.assertEqual(DeathLinkGracePercentage.range_start, 0)
        self.assertEqual(DeathLinkGracePercentage.range_end, 75)
        self.assertEqual(DeathLinkGracePercentage.default, 0)
        self.assertEqual(DeathLinkCooldownSeconds.range_start, 0)
        self.assertEqual(DeathLinkCooldownSeconds.range_end, 300)
        self.assertEqual(DeathLinkCooldownSeconds.default, 0)
        self.assertEqual(DeathLinkEffect.default, DeathLinkEffect.option_death)
        self.assertEqual(
            DeathLinkRandomEffects.default,
            frozenset({"death", "damage", "timer_drain", "lose_all_coins"}),
        )
        self.assertEqual(DeathLinkRandomEffects.valid_keys, DeathLinkRandomEffects.default)
        self.assertEqual(
            {
                DeathLinkEffect.option_death,
                DeathLinkEffect.option_damage,
                DeathLinkEffect.option_timer_drain,
                DeathLinkEffect.option_lose_all_coins,
                DeathLinkEffect.option_random_effect,
            },
            set(DeathLinkEffect.name_lookup),
        )

    def test_strong_filler_items_are_weighted_below_common_items(self) -> None:
        self.assertLess(FILLER_ITEM_WEIGHTS["3-Up Moon"], FILLER_ITEM_WEIGHTS["Small Coin Bundle"])
        self.assertLess(FILLER_ITEM_WEIGHTS["Trap Shield"], FILLER_ITEM_WEIGHTS["Mushroom"])
        self.assertLess(FILLER_ITEM_WEIGHTS["Life Insurance"], FILLER_ITEM_WEIGHTS["Coin Bundle"])

    def test_filler_item_weights(self) -> None:
        self.assertEqual(
            {
                name: FILLER_ITEM_WEIGHTS[name]
                for name in (
                    "Small Coin Bundle", "Coin Bundle", "Large Coin Bundle",
                    "Time Capsule", "Starman Lite", "Trap Shield",
                    "Small Care Package", "Life Insurance", "1-Up Mushroom",
                    "3-Up Moon",
                )
            },
            {
                "Small Coin Bundle": 5,
                "Coin Bundle": 4,
                "Large Coin Bundle": 3,
                "Time Capsule": 4,
                "Starman Lite": 4,
                "Trap Shield": 2,
                "Small Care Package": 2,
                "Life Insurance": 1,
                "1-Up Mushroom": 2,
                "3-Up Moon": 1,
            },
        )


class TestDeathLinkConfiguration(NSMBDSTestBase):
    options = {
        "death_link": True,
        "death_link_amnesty": 5,
        "death_link_grace_percentage": 35,
        "death_link_cooldown_seconds": 20,
        "death_link_effect": "random_effect",
        "death_link_random_effects": {"damage", "timer_drain"},
        "death_link_triggers_on_insured_death": True,
    }

    def test_complete_death_link_configuration_reaches_slot_data(self) -> None:
        slot_data = self.world.fill_slot_data()
        self.assertTrue(slot_data["death_link"])
        self.assertEqual(slot_data["death_link_amnesty"], 5)
        self.assertEqual(slot_data["death_link_grace_percentage"], 35)
        self.assertEqual(slot_data["death_link_cooldown_seconds"], 20)
        self.assertEqual(slot_data["death_link_effect"], DeathLinkEffect.option_random_effect)
        self.assertEqual(slot_data["death_link_random_effects"], ["damage", "timer_drain"])
        self.assertTrue(slot_data["death_link_triggers_on_insured_death"])


class TestEmptyTrapList(NSMBDSTestBase):
    options = {
        "trap_percentage": 50,
        "traps": set(),
    }

    def test_empty_trap_list_disables_all_traps(self) -> None:
        self.assertFalse(any(
            item.classification & ItemClassification.trap
            for item in self.multiworld.get_items()
        ))


class TestRedCoinChecksEnabled(NSMBDSTestBase):
    options = {"red_coin_checks": True}

    def test_both_world_8_3_rings_are_separate_randomized_checks(self) -> None:
        locations = self.multiworld.get_locations(self.player)
        red_coins = [location for location in locations if "Red Coin Challenge" in location.name]
        self.assertEqual(len(red_coins), 30)
        rings = [self.multiworld.get_location(
            f"World 8-3 Red Coin Challenge {index}", self.player,
        ) for index in (1, 2)]
        self.assertEqual(len({location.address for location in rings}), 2)
        self.assertTrue(all(location.address is not None and not location.locked for location in rings))


class TestRedCoinChecksDisabled(NSMBDSTestBase):
    """Test world generation when Red Coin checks are disabled."""

    options = {
        "red_coin_checks": False,
    }

    def test_red_coins_excluded(self) -> None:
        """Red Coin Challenge locations should not exist in the location pool when disabled."""
        for loc in self.multiworld.get_locations(self.player):
            self.assertNotIn("Red Coin Challenge", loc.name)


class TestCastleBossLocations(NSMBDSTestBase):
    """Castle bosses are genuine randomized AP checks, not locked events."""

    def test_all_nine_boss_checks_are_randomized_locations(self) -> None:
        locations = [
            self.multiworld.get_location(name, self.player)
            for name in BOSS_LOCATION_NAMES
        ]
        self.assertEqual(len(locations), 9)
        self.assertTrue(all(location.address is not None for location in locations))
        self.assertTrue(all(not location.locked for location in locations))


class TestOneUpBlockChecksDisabled(NSMBDSTestBase):
    """Test world generation when 1-Up Block checks are disabled."""

    options = {
        "one_up_block_checks": False,
    }

    def test_one_up_blocks_excluded(self) -> None:
        """1-Up Block locations should not exist in the location pool when disabled."""
        for loc in self.multiworld.get_locations(self.player):
            self.assertNotIn("1-Up Block", loc.name)


class TestBlocksanityDisabled(NSMBDSTestBase):
    options = {
        "blocksanity": False,
    }

    def test_blocksanity_locations_excluded(self) -> None:
        for loc in self.multiworld.get_locations(self.player):
            self.assertNotIn("Blocksanity", loc.name)


class TestBlocksanityEnabled(NSMBDSTestBase):
    options = {
        "blocksanity": True,
        "world_6_2_bonus_area": True,
    }

    def test_all_blocksanity_locations_included(self) -> None:
        locations = [
            loc for loc in self.multiworld.get_locations(self.player)
            if "Blocksanity" in loc.name
        ]
        self.assertEqual(len(locations), len(BLOCKSANITY_DEFINITIONS))


class TestDisabledFillersStayOutOfLocalBlocks(NSMBDSTestBase):
    """Locked local block placements must respect the filler category list."""

    options = {
        "blocksanity": True,
        "one_up_block_checks": True,
        "blocksanity_global_check_percentage": 0,
        "filler_items": {"powerups"},
        "traps": set(),
        "trap_percentage": 0,
    }

    def test_disabled_fillers_are_replaced_with_nothing(self) -> None:
        local_items = [
            location.item.name
            for location in self.multiworld.get_locations(self.player)
            if getattr(location, "is_local_filler_only", False)
        ]
        self.assertTrue(local_items)
        self.assertEqual(set(local_items), {"Nothing"})


class TestWorldSixTwoBonusArea(NSMBDSTestBase):
    options = {
        "blocksanity": True,
        "one_up_block_checks": True,
        "world_6_2_bonus_area": True,
    }

    def test_bonus_area_is_separate_and_nonprogression(self) -> None:
        bonus_locations = [
            location
            for location in self.multiworld.get_locations(self.player)
            if location.parent_region.name == "World 6-2 Bonus Area"
        ]
        self.assertEqual(len(bonus_locations), 128)
        self.assertTrue(all(
            location.progress_type == LocationProgressType.EXCLUDED
            for location in bonus_locations
        ))


class TestWorldSixTwoBonusAreaDisabled(NSMBDSTestBase):
    options = {
        "blocksanity": True,
        "one_up_block_checks": True,
        "world_6_2_bonus_area": False,
    }

    def test_bonus_area_locations_are_removed(self) -> None:
        self.assertFalse(any(
            location.parent_region.name == "World 6-2 Bonus Area"
            for location in self.multiworld.get_locations(self.player)
        ))


class TestNormalBlockPlacementProgression(NSMBDSTestBase):
    options = {
        "blocksanity": True,
        "one_up_block_checks": True,
        "blocksanity_item_placement": "progression",
        "one_up_block_item_placement": "progression",
        "world_6_2_bonus_area": False,
        "secret_exit_shortcut_logic": True,
        "secret_exit_world_unlock_logic": True,
        "cannon_route_logic": True,
    }

    def test_normal_block_checks_allow_progression(self) -> None:
        block_locations = [
            location
            for location in self.multiworld.get_locations(self.player)
            if (
                "Blocksanity" in location.name
                or "1-Up Block" in location.name
            )
        ]
        self.assertEqual(
            len(block_locations),
            len(BLOCKSANITY_DEFINITIONS)
            + len(ONE_UP_BLOCK_DEFINITIONS)
            - len(WORLD_6_2_BONUS_AREA_LOCATION_NAMES),
        )
        global_locations = [
            location for location in block_locations
            if location.progress_type == LocationProgressType.DEFAULT
        ]
        self.assertTrue(global_locations)
        self.assertTrue(all(
            location.item_rule(self.world.create_item("Desert Pass"))
            for location in global_locations
        ))


class TestNormalBlockPlacementNonProgression(NSMBDSTestBase):
    options = {
        "blocksanity": True,
        "one_up_block_checks": True,
        "blocksanity_item_placement": "non_progression",
        "one_up_block_item_placement": "non_progression",
        "world_6_2_bonus_area": False,
    }

    def test_normal_blocks_allow_useful_but_reject_progression(self) -> None:
        world = self.multiworld.worlds[self.player]
        progression = world.create_item("Desert Pass")
        useful = world.create_item("Mushroom")
        filler = world.create_item("1-Up Mushroom")
        block_locations = [
            location
            for location in self.multiworld.get_locations(self.player)
            if ("Blocksanity" in location.name or "1-Up Block" in location.name)
            and location.progress_type == LocationProgressType.DEFAULT
        ]
        self.assertTrue(block_locations)
        self.assertTrue(all(
            location.progress_type == LocationProgressType.DEFAULT
            and not location.item_rule(progression)
            and location.item_rule(useful)
            and location.item_rule(filler)
            for location in block_locations
        ))


class TestUnsafeHostOptions(NSMBDSTestBase):
    def test_percentage_cap_boundary_matrix(self) -> None:
        world = self.multiworld.worlds[self.player]
        cases = (
            (30, 50, False),
            (42, 73, False),
            (30, 50, True),
        )
        for block_cap, trap_cap, unsafe in cases:
            host = SimpleNamespace(nsmbds_options=SimpleNamespace(
                blocksanity_global_check_percentage_cap=block_cap,
                trap_percentage_cap=trap_cap,
                allow_unsafe_nsmbds_options=unsafe,
            ))
            for block_value in (0, block_cap - 1, block_cap, block_cap + 1, 99, 100):
                for trap_value in (0, trap_cap - 1, trap_cap, trap_cap + 1, 99, 100):
                    with self.subTest(block_cap=block_cap, trap_cap=trap_cap,
                                      unsafe=unsafe, block=block_value, trap=trap_value):
                        world.options.blocksanity_global_check_percentage.value = block_value
                        world.options.trap_percentage.value = trap_value
                        with patch("worlds.nsmbds.get_settings", return_value=host):
                            world.generate_early()
                        self.assertEqual(
                            world.options.blocksanity_global_check_percentage.value,
                            block_value if unsafe else min(block_value, block_cap),
                        )
                        self.assertEqual(
                            world.options.trap_percentage.value,
                            trap_value if unsafe else min(trap_value, trap_cap),
                        )

    def test_empty_filler_list_is_normalized_by_item_generation(self) -> None:
        world = self.multiworld.worlds[self.player]
        world.options.filler_items.value = set()
        world.options.traps.value = set()
        world.options.trap_percentage.value = 0
        host = SimpleNamespace(nsmbds_options=SimpleNamespace(
            allow_unsafe_nsmbds_options=False,
        ))
        with patch("worlds.nsmbds.get_settings", return_value=host):
            world.generate_early()

    def test_traps_can_be_empty_with_nonzero_percentage(self) -> None:
        world = self.multiworld.worlds[self.player]
        world.options.trap_percentage.value = 15
        world.options.traps.value = set()
        host = SimpleNamespace(nsmbds_options=SimpleNamespace(
            allow_unsafe_nsmbds_options=False,
        ))
        with patch("worlds.nsmbds.get_settings", return_value=host):
            world.generate_early()

    def test_random_death_link_restores_the_default_effect_pool(self) -> None:
        world = self.multiworld.worlds[self.player]
        world.options.death_link_effect.value = DeathLinkEffect.option_random_effect
        world.options.death_link_random_effects.value = set()
        host = SimpleNamespace(nsmbds_options=SimpleNamespace(
            allow_unsafe_nsmbds_options=False,
        ))
        with patch("worlds.nsmbds.get_settings", return_value=host):
            world.generate_early()
        self.assertEqual(
            world.options.death_link_random_effects.value,
            DeathLinkRandomEffects.default,
        )
        self.assertEqual(
            set(world.fill_slot_data()["options"]["death_link_random_effects"]),
            DeathLinkRandomEffects.default,
        )

    def test_fixed_death_link_allows_an_empty_random_pool(self) -> None:
        world = self.multiworld.worlds[self.player]
        world.options.death_link_effect.value = DeathLinkEffect.option_damage
        world.options.death_link_random_effects.value = set()
        host = SimpleNamespace(nsmbds_options=SimpleNamespace(
            allow_unsafe_nsmbds_options=False,
        ))
        with patch("worlds.nsmbds.get_settings", return_value=host):
            world.generate_early()

    def test_host_clamps_percentages_by_default(self) -> None:
        world = self.multiworld.worlds[self.player]
        world.options.blocksanity_global_check_percentage.value = 100
        world.options.trap_percentage.value = 100
        host = SimpleNamespace(nsmbds_options=SimpleNamespace(
            allow_unsafe_nsmbds_options=False,
        ))
        with patch("worlds.nsmbds.get_settings", return_value=host):
            world.generate_early()
        self.assertEqual(world.options.blocksanity_global_check_percentage.value, 30)
        self.assertEqual(world.options.trap_percentage.value, 50)

    def test_host_can_configure_percentage_caps(self) -> None:
        world = self.multiworld.worlds[self.player]
        world.options.blocksanity_global_check_percentage.value = 99
        world.options.trap_percentage.value = 99
        host = SimpleNamespace(nsmbds_options=SimpleNamespace(
            blocksanity_global_check_percentage_cap=42,
            trap_percentage_cap=73,
            allow_unsafe_nsmbds_options=False,
        ))
        with patch("worlds.nsmbds.get_settings", return_value=host):
            world.generate_early()
        self.assertEqual(world.options.blocksanity_global_check_percentage.value, 42)
        self.assertEqual(world.options.trap_percentage.value, 73)

    def test_host_can_allow_unsafe_percentages(self) -> None:
        world = self.multiworld.worlds[self.player]
        world.options.blocksanity_global_check_percentage.value = 31
        world.options.trap_percentage.value = 51
        host = SimpleNamespace(nsmbds_options=SimpleNamespace(
            allow_unsafe_nsmbds_options=True,
        ))
        with patch("worlds.nsmbds.get_settings", return_value=host):
            world.generate_early()
        self.assertEqual(world.options.blocksanity_global_check_percentage.value, 31)
        self.assertEqual(world.options.trap_percentage.value, 51)


class TestEmptyFillerWithoutTraps(NSMBDSTestBase):
    options = {
        "filler_items": [],
        "traps": [],
        "trap_percentage": 0,
    }

    def test_generation_uses_nothing_for_ordinary_filler(self) -> None:
        names = [item.name for item in self.multiworld.itempool]
        self.assertIn("Nothing", names)
        self.assertFalse(any(
            ItemClassification.trap in item.classification
            for item in self.multiworld.itempool
        ))


class TestEmptyFillerWithTraps(NSMBDSTestBase):
    options = {
        "filler_items": [],
        "traps": ["timer_drain"],
        "trap_percentage": 25,
    }

    def test_generation_uses_traps_and_nothing(self) -> None:
        names = [item.name for item in self.multiworld.itempool]
        self.assertIn("Time Drain", names)
        self.assertIn("Nothing", names)


class TestEmptyFillerWithAllTraps(NSMBDSTestBase):
    def test_unsafe_one_hundred_percent_traps_generates(self) -> None:
        from .. import NSMBDSWorld

        host = SimpleNamespace(nsmbds_options=SimpleNamespace(
            allow_unsafe_nsmbds_options=True,
        ))
        with patch("worlds.nsmbds.get_settings", return_value=host):
            multiworld = setup_multiworld(NSMBDSWorld, seed=12345, options={
                "filler_items": [],
                "traps": sorted(Traps.valid_keys),
                "trap_percentage": 100,
            })
        self.assertEqual(multiworld.worlds[1].options.trap_percentage.value, 100)
        self.assertTrue(any(
            ItemClassification.trap in item.classification
            for item in multiworld.itempool
        ))


class TestLargeOptionalBlockPools(NSMBDSTestBase):
    def test_all_percentages_and_placement_modes_generate(self) -> None:
        from .. import NSMBDSWorld

        host = SimpleNamespace(nsmbds_options=SimpleNamespace(
            allow_unsafe_nsmbds_options=True,
        ))
        for percentage in (0, 30, 100):
            for placement in ("progression", "non_progression", "excluded"):
                with self.subTest(percentage=percentage, placement=placement):
                    with patch("worlds.nsmbds.get_settings", return_value=host):
                        multiworld = setup_multiworld(NSMBDSWorld, seed=12345, options={
                            "blocksanity": True,
                            "world_6_2_bonus_area": True,
                            "blocksanity_global_check_percentage": percentage,
                            "blocksanity_item_placement": placement,
                        })
                    world = multiworld.worlds[1]
                    self.assertEqual(world.options.blocksanity_global_check_percentage.value,
                                     percentage)
                    self.assertLessEqual(
                        len(set(world.global_blocksanity_locations) &
                            WORLD_6_2_BONUS_AREA_LOCATION_NAMES), 16,
                    )
                    self.assertEqual(
                        len(multiworld.itempool),
                        len([location for location in multiworld.get_locations(1)
                             if location.address is not None and location.item is None]),
                    )


class TestTowerCastleKeysEnabled(NSMBDSTestBase):
    """Test item pool construction when Tower & Castle Keys are enabled."""

    options = {
        "tower_castle_keys": True,
    }

    def test_keys_in_item_pool(self) -> None:
        """Keys should be added to the item pool when enabled."""
        item_names = [item.name for item in self.multiworld.get_items()]
        for key_name in KEY_ITEM_NAMES:
            self.assertEqual(item_names.count(key_name), 1, key_name)

    def test_keys_stay_outside_optional_star_coin_gates(self) -> None:
        self.assertFalse(keys_behind_gates(self))


class TestFastStart(TestCase):
    def test_starting_key_and_item_pool(self) -> None:
        from .. import NSMBDSWorld

        key = "Grassland Tower Key"
        for fast_start, keys_enabled, manual_start_key in (
            (False, True, False),
            (True, True, False),
            (True, True, True),
            (True, False, False),
        ):
            with self.subTest(fast_start=fast_start, keys_enabled=keys_enabled, manual_start_key=manual_start_key):
                multiworld = setup_multiworld(
                    NSMBDSWorld,
                    steps=("generate_early", "create_regions"),
                    seed=1337,
                    options={"fast_start": fast_start, "tower_castle_keys": keys_enabled},
                )
                world = multiworld.worlds[1]
                if manual_start_key:
                    world.push_precollected(world.create_item(key))
                world.create_items()
                world.set_rules()

                starts_with_key = fast_start and keys_enabled
                self.assertEqual(multiworld.state.count(key, 1), int(starts_with_key))
                self.assertEqual([item.name for item in multiworld.precollected_items[1]], [key] if starts_with_key else [])
                expected_keys = [name for name in KEY_ITEM_NAMES if keys_enabled and (not starts_with_key or name != key)]
                self.assertCountEqual([item.name for item in multiworld.itempool if item.name in KEY_ITEM_NAMES], expected_keys)
                self.assertEqual(len(multiworld.itempool), len(multiworld.get_unfilled_locations(1)))
                self.assertEqual(
                    multiworld.state.can_reach_location("World 1-Tower Goal", 1),
                    starts_with_key or not keys_enabled,
                )


class TestPowerupLicensesOff(NSMBDSTestBase):
    options = {
        "license_mini_mushroom": False,
        "license_blue_shell": False,
        "license_mega_mushroom": False,
        "license_mushroom": False,
        "license_fire_flower": False,
        "license_touchscreen_pocket": False,
        "tower_castle_keys": False,
    }

    def test_license_items_are_absent(self) -> None:
        item_names = [item.name for item in self.multiworld.get_items()]
        self.assertNotIn("Mini Mushroom Permit", item_names)
        self.assertNotIn("Blue Shell Permit", item_names)
        self.assertNotIn("Mega Mushroom Permit", item_names)
        self.assertNotIn("Mushroom Permit", item_names)
        self.assertNotIn("Fire Flower Permit", item_names)
        self.assertNotIn("Touchscreen Pocket Permit", item_names)


class TestExistingPowerupLicenses(NSMBDSTestBase):
    options = {
        "license_mega_mushroom": False,
        "license_mushroom": False,
        "license_fire_flower": False,
        "license_touchscreen_pocket": False,
        "tower_castle_keys": False,
    }

    def test_only_existing_licenses_are_in_pool(self) -> None:
        item_names = [item.name for item in self.multiworld.get_items()]
        self.assertIn("Mini Mushroom Permit", item_names)
        self.assertIn("Blue Shell Permit", item_names)
        self.assertNotIn("Mega Mushroom Permit", item_names)
        self.assertNotIn("Mushroom Permit", item_names)
        self.assertNotIn("Fire Flower Permit", item_names)
        self.assertNotIn("Touchscreen Pocket Permit", item_names)


class TestMajorPowerupLicenses(NSMBDSTestBase):
    options = {
        "license_mushroom": False,
        "license_fire_flower": False,
        "license_touchscreen_pocket": False,
        "tower_castle_keys": False,
    }

    def test_mega_license_is_added(self) -> None:
        item_names = [item.name for item in self.multiworld.get_items()]
        self.assertIn("Mega Mushroom Permit", item_names)
        self.assertNotIn("Mushroom Permit", item_names)
        self.assertNotIn("Fire Flower Permit", item_names)
        self.assertNotIn("Touchscreen Pocket Permit", item_names)


class TestFullPowerupLicenses(NSMBDSTestBase):
    options = {
        "tower_castle_keys": False,
        "license_mushroom": True,
        "license_touchscreen_pocket": True,
    }

    def test_all_licenses_are_added(self) -> None:
        item_names = [item.name for item in self.multiworld.get_items()]
        for item_name in (
            "Mini Mushroom Permit",
            "Blue Shell Permit",
            "Mega Mushroom Permit",
            "Mushroom Permit",
            "Fire Flower Permit",
            "Touchscreen Pocket Permit",
        ):
            self.assertIn(item_name, item_names)


class TestProgressiveStarCoinGatesEnabled(NSMBDSTestBase):
    """Test the complete progressive Gate Permit catalog."""

    options = {
        "star_coin_gate_mode": "progressive",
        "tower_castle_keys": False,
    }

    def test_permits_in_item_pool(self) -> None:
        """The pool needs exactly one progressive copy per verified gate."""
        item_names = [item.name for item in self.multiworld.get_items()]
        self.assertEqual(item_names.count("Progressive Gate Pass"), 32)

    def test_required_gate_currency_stays_outside_progressive_gates(self) -> None:
        self.assertFalse(advancement_star_coins_behind_gates(self))


class TestIndividualStarCoinGatesEnabled(NSMBDSTestBase):
    """Test all explicitly assigned individual Permit items."""

    options = {
        "star_coin_gate_mode": "individual",
        "tower_castle_keys": False,
    }

    def test_individual_permits_in_item_pool(self) -> None:
        item_names = [item.name for item in self.multiworld.get_items()]
        from ..data.star_coin_gates import STAR_COIN_GATES

        expected = {gate.permit_item_name for gate in STAR_COIN_GATES}
        self.assertEqual({name for name in item_names if name in expected}, expected)
        self.assertNotIn("Progressive Gate Pass", item_names)

    def test_required_gate_currency_stays_outside_individual_gates(self) -> None:
        self.assertFalse(advancement_star_coins_behind_gates(self))


class TestAdvancedLocationsNonProgression(NSMBDSTestBase):
    options = {
        "advanced_location_item_placement": "non_progression",
        "blocksanity": True,
        "one_up_block_checks": True,
        "blocksanity_item_placement": "progression",
        "one_up_block_item_placement": "progression",
        "world_6_2_bonus_area": False,
        "secret_exit_checks": True,
    }

    def test_advanced_locations_reject_progression(self) -> None:
        from ..data.logic_data import ADVANCED_LOCATION_NAMES

        progression = self.world.create_item("Desert Pass")
        active = [
            location for location in self.multiworld.get_locations(self.player)
            if location.name in ADVANCED_LOCATION_NAMES
        ]
        self.assertTrue(active)
        self.assertTrue(all(
            getattr(location, "is_non_progression_only", False)
            and not location.item_rule(progression)
            for location in active
        ))
