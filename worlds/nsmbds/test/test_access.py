"""Unit tests for NSMBDS item access rules and logic dependencies."""

from unittest.mock import patch

from ..data.level_randomization import IDENTITY_LEVEL_MAPPING
from ..data.star_coin_gates import STAR_COIN_GATES
from .bases import NSMBDSTestBase


class TestWorldAccessRules(NSMBDSTestBase):
    """Test destination Passes and their equivalent vanilla routes."""

    options = {
        "goal": "defeat_bowser",
        "tower_castle_keys": False,
    }

    def test_world_2_access(self) -> None:
        """World 2 access requires World 2 Access item."""
        self.collect_by_name("Desert Pass")
        self.assertTrue(self.can_reach_region("World 2"))

    def test_world_4_access(self) -> None:
        """Jungle Pass bypasses the Mini-Mario route into World 4."""
        self.collect_by_name("Desert Pass")
        self.collect_by_name("Jungle Pass")
        self.assertTrue(self.can_reach_region("World 4"))

    def test_world_5_warp_access(self) -> None:
        """Glacier Pass bypasses the Blue-Shell cannon route into World 5."""
        self.collect_by_name("Glacier Pass")
        self.assertTrue(self.can_reach_region("World 5"))


class TestStarCoinGoalFinalCastleAccess(NSMBDSTestBase):
    """Star Coin targets must not lock checks inside Bowser's Castle."""

    options = {
        "goal": "star_coin_hunt",
        "required_star_coins": 240,
        "tower_castle_keys": False,
    }

    def test_final_castle_does_not_require_star_coin_target(self) -> None:
        self.collect_by_name("Volcano Pass")
        self.assertEqual(self.count("Star Coin"), 0)
        self.assertTrue(self.can_reach_location("World 8-Bowser's Castle Goal"))


class TestCompletionistFinalCastleAccess(NSMBDSTestBase):
    """Completionist permits collecting final-castle checks before its Coin goal."""

    options = {
        "goal": "completionist",
        "required_star_coins": 240,
        "tower_castle_keys": False,
    }

    def test_final_castle_does_not_require_star_coin_target(self) -> None:
        self.collect_by_name("Volcano Pass")
        self.assertEqual(self.count("Star Coin"), 0)
        self.assertTrue(self.can_reach_location("World 8-Bowser's Castle Goal"))


class TestWorldTourFinalBowserAccess(NSMBDSTestBase):
    options = {
        "goal": "world_tour",
        "tower_castle_keys": False,
    }

    def test_final_bowser_is_independent_of_other_world_bosses(self) -> None:
        self.collect_by_name("Volcano Pass")
        self.assertTrue(self.can_reach_location(
            "World 8-Bowser's Castle Bowser & Bowser Jr. Defeated"
        ))


class TestVanillaWorldRoutes(NSMBDSTestBase):
    """Test normal exits, alternate boss exits, and Warp Cannons."""

    options = {
        "goal": "defeat_bowser",
        "tower_castle_keys": True,
        "secret_exit_checks": True,
        "secret_exit_shortcut_logic": True,
        "secret_exit_world_unlock_logic": True,
        "cannon_route_logic": True,
    }

    def test_world_five_castle_goal_opens_world_six(self) -> None:
        self.collect_by_name([
            "Glacier Pass",
            "Glacier Tower Key",
            "Glacier Castle Key",
        ])
        self.assertTrue(self.can_reach_location("World 5-Castle Goal"))
        self.assertTrue(self.can_reach_region("World 6"))

    def test_world_five_castle_secret_exit_opens_world_seven(self) -> None:
        self.collect_by_name([
            "Glacier Pass",
            "Glacier Tower Key",
            "Glacier Castle Key",
            "Mini Mushroom Permit",
        ])
        self.assertTrue(self.can_reach_location("World 5-Castle Secret Exit"))
        self.assertTrue(self.can_reach_region("World 7"))

    def test_world_one_cannon_opens_world_five(self) -> None:
        self.collect_by_name([
            "Grassland Tower Key",
            "Blue Shell Permit",
        ])
        self.assertTrue(self.can_reach_location("World 1-Tower Secret Exit"))
        self.assertTrue(self.can_reach_region("World 5"))


class TestSecretExitAccessRules(NSMBDSTestBase):
    """Test location access rules for secret exits requiring permits."""

    options = {
        "secret_exit_checks": True,
        "tower_castle_keys": False,
    }

    def test_mini_mushroom_secret_exits(self) -> None:
        """Mini Mushroom Permit is required for Mini Mushroom secret exits."""
        self.collect_by_name(["Desert Pass", "Jungle Pass", "Mini Mushroom Permit"])
        self.assertTrue(self.can_reach_location("World 2-4 Secret Exit"))

    def test_blue_shell_secret_exits(self) -> None:
        """Blue Shell Permit is required for Blue Shell secret exits."""
        self.collect_by_name("Blue Shell Permit")
        self.assertTrue(self.can_reach_location("World 1-Tower Secret Exit"))


class TestStarCoinPowerupAccessRules(NSMBDSTestBase):
    """Test strict form requirements for individual Star Coins."""

    options = {
        "tower_castle_keys": False,
        "license_mushroom": True,
    }

    def test_mini_mushroom_star_coin(self) -> None:
        self.collect_by_name(["Desert Pass", "Mini Mushroom Permit"])
        self.assertTrue(self.can_reach_location("World 2-Castle Star Coin 3"))

    def test_blue_shell_star_coin(self) -> None:
        self.collect_by_name(["Desert Pass", "Isle Pass", "Blue Shell Permit"])
        self.assertTrue(self.can_reach_location("World 3-Ghost House Star Coin 3"))

    def test_large_mario_accepts_any_large_form_permit(self) -> None:
        permits = (
            "Mushroom Permit",
            "Fire Flower Permit",
            "Blue Shell Permit",
            "Mega Mushroom Permit",
        )
        for permit in permits:
            with self.subTest(permit=permit):
                self.assertFalse(self.can_reach_location("World 1-1 Star Coin 3"))
                self.collect_by_name(permit)
                self.assertTrue(self.can_reach_location("World 1-1 Star Coin 3"))
                self.remove_by_name(permit)

    def test_world_3_1_star_coin_3_needs_no_large_form(self) -> None:
        self.collect_by_name("Isle Pass")
        self.assertTrue(self.can_reach_location("World 3-1 Star Coin 3"))

    def test_world_3_tower_star_coin_3_requires_large_mario(self) -> None:
        self.collect_by_name("Isle Pass")
        self.assertFalse(self.can_reach_location("World 3-Tower Star Coin 3"))
        self.collect_by_name("Mushroom Permit")
        self.assertTrue(self.can_reach_location("World 3-Tower Star Coin 3"))

    def test_world_3_a_requires_mini(self) -> None:
        self.collect_by_name(["Desert Pass", "Isle Pass"] + ["Star Coin"] * 5)
        self.assertFalse(self.can_reach_location("World 3-A Star Coin 3"))
        self.collect_by_name("Mega Mushroom Permit")
        self.assertFalse(self.can_reach_location("World 3-A Star Coin 3"))
        self.collect_by_name("Mini Mushroom Permit")
        self.assertTrue(self.can_reach_location("World 3-A Star Coin 3"))

    def test_powerup_rule_is_explainable(self) -> None:
        location = self.multiworld.get_location("World 3-A Star Coin 3", self.player)
        self.assertEqual(
            location.access_rule.explain_str(self.multiworld.state),
            "Missing Mini Mushroom Permit",
        )

    def test_world_7_5_star_coin_2_requires_mini_and_mega(self) -> None:
        self.collect_by_name([
            "Desert Pass",
            "Jungle Pass",
            "Cloud Pass",
        ])
        self.assertFalse(self.can_reach_location("World 7-5 Star Coin 2"))
        self.assertTrue(self.can_reach_location("World 7-5 Star Coin 1"))
        self.assertTrue(self.can_reach_location("World 7-5 Star Coin 3"))
        self.collect_by_name("Mini Mushroom Permit")
        self.assertFalse(self.can_reach_location("World 7-5 Star Coin 2"))
        self.collect_by_name("Mega Mushroom Permit")
        self.assertTrue(self.can_reach_location("World 7-5 Star Coin 2"))
        self.remove_by_name("Mini Mushroom Permit")
        self.assertFalse(self.can_reach_location("World 7-5 Star Coin 2"))


class TestWorldTwoFiveBlocks(NSMBDSTestBase):
    options = {
        "blocksanity": True,
        "tower_castle_keys": False,
        "license_mushroom": True,
        "license_fire_flower": True,
        "license_blue_shell": True,
        "license_mega_mushroom": True,
    }

    def test_middle_bricks_require_blue_shell(self) -> None:
        self.collect_by_name([
            "Desert Pass", "Mushroom Permit", "Fire Flower Permit", "Mega Mushroom Permit",
        ])
        self.assertTrue(self.can_reach_location("World 2-5 Goal"))
        for number in (15, 18):
            self.assertFalse(self.can_reach_location(f"World 2-5 Blocksanity Block {number}"))
        self.collect_by_name("Blue Shell Permit")
        for number in (15, 18):
            self.assertTrue(self.can_reach_location(f"World 2-5 Blocksanity Block {number}"))

    def test_bottom_inner_bricks_are_not_generated(self) -> None:
        names = {location.name for location in self.multiworld.get_locations(self.player)}
        for number in (16, 19):
            self.assertNotIn(f"World 2-5 Blocksanity Block {number}", names)


class TestWorldSevenFourBlocks(NSMBDSTestBase):
    options = {
        "blocksanity": True,
        "tower_castle_keys": False,
        "license_mini_mushroom": True,
    }

    def test_secret_exit_room_blocks_require_mini_mushroom_permit(self) -> None:
        self.collect_by_name("Cloud Pass")
        self.assertTrue(self.can_reach_location("World 7-4 Blocksanity Block 4"))
        for number in (5, 6, 8, 9):
            self.assertFalse(self.can_reach_location(f"World 7-4 Blocksanity Block {number}"))
        self.collect_by_name("Mini Mushroom Permit")
        for number in (5, 6, 8, 9):
            self.assertTrue(self.can_reach_location(f"World 7-4 Blocksanity Block {number}"))


class TestOptionalRouteLogic(NSMBDSTestBase):
    options = {
        "tower_castle_keys": False,
        "secret_exit_checks": True,
        "secret_exit_shortcut_logic": False,
        "secret_exit_world_unlock_logic": False,
        "cannon_route_logic": False,
    }

    def test_internal_secret_path_remains_usable_but_nonprogression(self) -> None:
        self.collect_by_name(["Desert Pass", "Mini Mushroom Permit"])
        self.assertTrue(self.can_reach_location("World 2-3 Secret Exit"))
        self.assertTrue(self.can_reach_location("World 2-A Goal"))
        location = self.multiworld.get_location("World 2-A Goal", self.player)
        self.assertFalse(location.item_rule(self.world.create_item("Desert Pass")))

    def test_alternate_castle_exit_does_not_open_world_four(self) -> None:
        self.collect_by_name(["Desert Pass", "Mini Mushroom Permit"])
        self.assertTrue(self.can_reach_location("World 2-Castle Secret Exit"))
        self.assertFalse(self.can_reach_region("World 4"))

    def test_checks_behind_ignored_routes_are_nonprogression(self) -> None:
        progression = self.world.create_item("Desert Pass")
        for name in ("World 3 Green Toad House Goal", "World 2-Castle Secret Exit"):
            location = self.multiworld.get_location(name, self.player)
            self.assertFalse(location.item_rule(progression), name)

    def test_cannon_exit_remains_usable_but_nonprogression(self) -> None:
        self.collect_by_name("Blue Shell Permit")
        self.assertTrue(self.can_reach_location("World 1-Tower Secret Exit"))
        location = self.multiworld.get_location("World 1-Tower Secret Exit", self.player)
        self.assertFalse(location.item_rule(self.world.create_item("Desert Pass")))


class TestDisabledShortcutAccess(NSMBDSTestBase):
    options = {
        "tower_castle_keys": True,
        "secret_exit_shortcut_logic": False,
        "secret_exit_world_unlock_logic": False,
        "cannon_route_logic": False,
    }

    def test_world_five_main_route_waits_for_tower_key(self) -> None:
        self.collect_by_name("Glacier Pass")
        for name in ("World 5-3 Goal", "World 5-Ghost House Goal", "World 5-4 Goal"):
            self.assertFalse(self.can_reach_location(name), name)

        self.collect_by_name("Glacier Tower Key")
        for name in ("World 5-3 Goal", "World 5-Ghost House Goal", "World 5-4 Goal"):
            self.assertTrue(self.can_reach_location(name), name)

    def test_world_seven_main_route_uses_world_7_6_secret_exit(self) -> None:
        self.collect_by_name(["Cloud Pass", "Sky Castle Key", "Blue Shell Permit"])
        for name in ("World 7-6 Secret Exit", "World 7-7 Goal", "World 7-Castle Goal"):
            self.assertFalse(self.can_reach_location(name), name)

        self.collect_by_name("Sky Tower Key")
        for name in ("World 7-6 Secret Exit", "World 7-7 Goal", "World 7-Castle Goal"):
            self.assertTrue(self.can_reach_location(name), name)

        self.assertTrue(self.can_reach_location("World 7-A Goal"))
        location = self.multiworld.get_location("World 7-A Goal", self.player)
        self.assertFalse(location.item_rule(self.world.create_item("Cloud Pass")))


class TestWorldFiveRedToadHouseAccess(NSMBDSTestBase):
    options = {
        "star_coin_gate_mode": "individual",
        "tower_castle_keys": True,
        "secret_exit_shortcut_logic": True,
        "secret_exit_world_unlock_logic": True,
        "secret_exit_checks": True,
    }

    def test_tower_key_and_sign_are_sufficient(self) -> None:
        self.collect_by_name([
            "Glacier Pass", "Glacier Tower Key", "Star Coin",
            "World 5 Red Toad House Gate Pass",
        ])
        self.assertTrue(self.can_reach_region(self.world.level_mapping["World 5-Tower"]))
        self.assertFalse(self.can_reach_location("World 5-Castle Secret Exit"))
        self.assertTrue(self.can_reach_location("World 5 Red Toad House Goal"))

    def test_castle_shortcut_does_not_replace_tower_key(self) -> None:
        self.collect_all_but("Glacier Tower Key")
        self.assertTrue(self.can_reach_location("World 5-Castle Secret Exit"))
        self.assertFalse(self.can_reach_location("World 5 Red Toad House Goal"))

    def test_sign_requires_its_pass_and_exact_coin_budget(self) -> None:
        permit = "World 5 Red Toad House Gate Pass"
        required = self.world.individual_gate_tiers[permit] * self.world.options.star_coin_gate_gap.value
        self.collect_by_name(["Glacier Pass", "Glacier Tower Key"])
        self.collect_n_by_name("Star Coin", required)
        self.assertFalse(self.can_reach_location("World 5 Red Toad House Goal"))
        self.collect_by_name(permit)
        self.assertTrue(self.can_reach_location("World 5 Red Toad House Goal"))
        self.remove(self.get_items_by_name("Star Coin")[:1])
        self.assertFalse(self.can_reach_location("World 5 Red Toad House Goal"))


class TestWorldFiveRedToadHouseWithoutOptionalRoutes(NSMBDSTestBase):
    options = {
        "tower_castle_keys": True,
        "secret_exit_shortcut_logic": False,
        "secret_exit_world_unlock_logic": False,
        "secret_exit_checks": False,
    }

    def test_house_remains_reachable_and_allows_progression(self) -> None:
        self.collect_by_name(["Glacier Pass", "Glacier Tower Key", "Star Coin"])
        location = self.multiworld.get_location("World 5 Red Toad House Goal", self.player)
        self.assertTrue(location.can_reach(self.multiworld.state))
        self.assertTrue(location.item_rule(self.world.create_item("Desert Pass")))


class TestWorldFiveRedToadHouseRandomizedAccess(TestWorldFiveRedToadHouseAccess):
    options = {**TestWorldFiveRedToadHouseAccess.options, "level_randomization": "global"}

    def setUp(self) -> None:
        mapping = dict(IDENTITY_LEVEL_MAPPING)
        mapping["World 5-Tower"], mapping["World 6-Tower 1"] = "World 6-Tower 1", "World 5-Tower"
        with patch("worlds.nsmbds.generate_level_mapping", return_value=mapping):
            super().setUp()

    def test_house_route_follows_tower_slot_content(self) -> None:
        rule = self.multiworld.get_entrance(
            "World 5 Gate: World 5 Red Toad House -> World 5 Red Toad House", self.player
        ).access_rule
        self.assertEqual(set(rule.region_dependencies()), {"World 6-Tower 1"})
        self.assertEqual(set(rule.location_dependencies()), set())
        self.collect_by_name([
            "Glacier Pass", "Glacier Tower Key", "Star Coin",
            "World 5 Red Toad House Gate Pass",
        ])
        self.assertFalse(self.can_reach_region("World 5-Tower"))
        self.assertTrue(self.can_reach_location("World 5 Red Toad House Goal"))


class TestTrackerWorldFiveRedToadHouseAccess(TestWorldFiveRedToadHouseRandomizedAccess):
    def setUp(self) -> None:
        super().setUp()
        if not hasattr(self, "world"):
            return
        from .. import NSMBDSWorld

        slot_data = NSMBDSWorld.interpret_slot_data(self.world.fill_slot_data())
        generate_early = NSMBDSWorld.generate_early

        def restore_seed(world):
            world.multiworld.re_gen_passthrough = {world.game: slot_data}
            generate_early(world)

        self.options = {}
        with patch.object(NSMBDSWorld, "generate_early", restore_seed), patch(
            "worlds.nsmbds.generate_level_mapping",
            side_effect=AssertionError("Tracker must restore the seed's mapping"),
        ):
            self.world_setup(seed=12345)


class TestSplitTowerCastleKeyAccess(NSMBDSTestBase):
    """Worlds with duplicate structures require one key per structure."""

    options = {
        "tower_castle_keys": True,
    }

    def test_world_six_tower_one_requires_its_own_key(self) -> None:
        self.collect_all_but("Mountain Tower 1 Key")
        self.assertFalse(self.can_reach_location("World 6-Tower 1 Goal"))

        self.collect_by_name("Mountain Tower 1 Key")
        self.assertTrue(self.can_reach_location("World 6-Tower 1 Goal"))

    def test_world_six_tower_two_requires_its_own_key(self) -> None:
        self.collect_all_but("Mountain Tower 2 Key")
        self.assertFalse(self.can_reach_location("World 6-Tower 2 Goal"))

        self.collect_by_name("Mountain Tower 2 Key")
        self.assertTrue(self.can_reach_location("World 6-Tower 2 Goal"))

    def test_world_eight_tower_two_requires_its_own_key(self) -> None:
        self.collect_all_but("Volcano Tower 2 Key")
        self.assertFalse(self.can_reach_location("World 8-Tower 2 Goal"))

        self.collect_by_name("Volcano Tower 2 Key")
        self.assertTrue(self.can_reach_location("World 8-Tower 2 Goal"))

    def test_world_eight_tower_one_requires_its_own_key(self) -> None:
        self.collect_all_but("Volcano Tower 1 Key")
        self.assertFalse(self.can_reach_location("World 8-Tower 1 Goal"))

        self.collect_by_name("Volcano Tower 1 Key")
        self.assertTrue(self.can_reach_location("World 8-Tower 1 Goal"))

    def test_bowser_castle_requires_its_own_key(self) -> None:
        self.collect_all_but("Volcano Bowser's Castle Key")
        self.assertFalse(self.can_reach_location("World 8-Bowser's Castle Goal"))

        self.collect_by_name("Volcano Bowser's Castle Key")
        self.assertTrue(self.can_reach_location("World 8-Bowser's Castle Goal"))


class TestPowerupLicensesDisabledAccess(NSMBDSTestBase):
    """Disabled License toggles remove Permit items and their access requirements."""

    options = {
        "license_mini_mushroom": False,
        "license_blue_shell": False,
        "license_mega_mushroom": False,
        "license_mushroom": False,
        "license_fire_flower": False,
        "license_touchscreen_pocket": False,
        "tower_castle_keys": False,
        "secret_exit_checks": True,
    }

    def test_world_route_needs_no_license(self) -> None:
        self.collect_by_name(["Desert Pass", "Jungle Pass"])
        self.assertTrue(self.can_reach_region("World 4"))

    def test_secret_exit_needs_no_license(self) -> None:
        self.collect_by_name(["Desert Pass", "Jungle Pass"])
        self.assertTrue(self.can_reach_location("World 2-4 Secret Exit"))

    def test_disabled_large_form_license_satisfies_alternative(self) -> None:
        self.assertTrue(self.can_reach_location("World 1-1 Star Coin 3"))


class TestProgressiveStarCoinGateAccess(NSMBDSTestBase):
    """Test locations moved behind the global progressive Gate order."""

    options = {
        "star_coin_gate_mode": "progressive",
        "tower_castle_keys": False,
    }

    def test_passes_and_cumulative_coin_budget_limit_progression(self) -> None:
        gates = STAR_COIN_GATES[:3]
        entrances = [
            f"{gate.source_region} -> {gate.region_name}" for gate in gates
        ]

        self.collect_n_by_name("Progressive Gate Pass", 1)
        self.collect_n_by_name("Star Coin", 5)
        self.assertTrue(self.can_reach_entrance(entrances[0]))
        self.assertFalse(self.can_reach_entrance(entrances[1]))

        self.collect_n_by_name("Progressive Gate Pass", 3)
        self.assertTrue(self.can_reach_entrance(entrances[0]))
        self.assertFalse(self.can_reach_entrance(entrances[1]))
        self.assertFalse(self.can_reach_entrance(entrances[2]))

        self.collect_n_by_name("Star Coin", 10)
        self.assertTrue(self.can_reach_entrance(entrances[0]))
        self.assertTrue(self.can_reach_entrance(entrances[1]))
        self.assertFalse(self.can_reach_entrance(entrances[2]))

        self.collect_n_by_name("Star Coin", 15)
        self.assertTrue(self.can_reach_entrance(entrances[0]))
        self.assertTrue(self.can_reach_entrance(entrances[1]))
        self.assertTrue(self.can_reach_entrance(entrances[2]))

    def test_fifth_gate_enters_world_two_mask(self) -> None:
        self.collect_by_name("Desert Pass")
        self.collect_n_by_name("Star Coin", 25)
        self.collect_n_by_name("Progressive Gate Pass", 4)
        self.assertFalse(self.can_reach_location("World 2 Red Toad House 1 Goal"))
        self.collect_n_by_name("Progressive Gate Pass", 5)
        self.assertTrue(self.can_reach_location("World 2 Red Toad House 1 Goal"))


class TestIndividualStarCoinGateAccess(NSMBDSTestBase):
    """Test that signs in different worlds accept only their assigned Pass."""

    options = {
        "star_coin_gate_mode": "individual",
        "tower_castle_keys": False,
    }

    def test_randomized_tiers_are_a_complete_non_catalog_permutation(self) -> None:
        tiers = self.world.individual_gate_tiers
        self.assertEqual(
            set(tiers),
            {gate.permit_item_name for gate in STAR_COIN_GATES},
        )
        self.assertEqual(set(tiers.values()), set(range(1, 33)))
        self.assertTrue(any(
            tiers[gate.permit_item_name] != gate.progressive_index
            for gate in STAR_COIN_GATES
        ))

    def test_named_permits_respect_their_cumulative_tiers(self) -> None:
        # Use direct gates so another physical sign cannot raise the effective
        # coin requirement above the gate's own randomized tier.
        gates_by_target = {gate.target_stage_name: gate for gate in STAR_COIN_GATES}
        gates = sorted(
            (
                gates_by_target["World 1 Green Toad House 1"],
                gates_by_target["World 2 Red Toad House 1"],
                gates_by_target["World 3-A"],
            ),
            key=lambda gate: self.world.individual_gate_tiers[gate.permit_item_name],
        )
        self.collect_by_name([
            "Desert Pass", "Isle Pass", "Jungle Pass", "Glacier Pass",
            "Mountain Pass", "Cloud Pass", "Volcano Pass",
        ])

        for gate in gates:
            entrance = f"{gate.source_region} -> {gate.region_name}"
            required_coins = (
                self.world.individual_gate_tiers[gate.permit_item_name]
                * gate.star_coin_cost
            )
            self.collect_n_by_name("Star Coin", required_coins - 1)
            self.assertFalse(self.can_reach_entrance(entrance))
            self.collect_by_name(gate.permit_item_name)
            self.assertFalse(self.can_reach_entrance(entrance))
            self.collect_n_by_name("Star Coin", required_coins)
            self.assertTrue(self.can_reach_entrance(entrance))

    def test_world_4_orange_toad_house_requires_both_physical_signs(self) -> None:
        gates = {gate.target_stage_name: gate for gate in STAR_COIN_GATES}
        first_gate = gates["World 4-A"]
        direct_gate = gates["World 4 Orange Toad House"]
        self.collect_by_name([
            "Jungle Pass",
            "Star Coin",
            direct_gate.permit_item_name,
        ])

        self.assertFalse(self.can_reach_location("World 4 Orange Toad House Goal"))
        self.collect_by_name(first_gate.permit_item_name)
        self.assertTrue(self.can_reach_location("World 4 Orange Toad House Goal"))

    def test_slot_data_restores_the_exact_tier_mapping(self) -> None:
        original = dict(self.world.individual_gate_tiers)
        slot_data = self.world.fill_slot_data()
        self.multiworld.re_gen_passthrough = {self.world.game: slot_data}
        self.world.individual_gate_tiers = {}

        self.world.generate_early()

        self.assertEqual(self.world.individual_gate_tiers, original)

    def test_old_slot_data_without_individual_tiers_is_rejected(self) -> None:
        slot_data = self.world.fill_slot_data()
        del slot_data["individual_gate_tiers"]
        self.multiworld.re_gen_passthrough = {self.world.game: slot_data}

        with self.assertRaisesRegex(ValueError, "missing required individual_gate_tiers"):
            self.world.generate_early()


class TestVanillaStarCoinGateAccess(NSMBDSTestBase):
    """Vanilla gates use randomized logical budgets without permit items."""

    options = {
        "star_coin_gate_mode": "vanilla",
        "tower_castle_keys": False,
    }

    def test_randomized_tiers_are_complete_and_require_no_gate_passes(self) -> None:
        self.assertEqual(
            set(self.world.vanilla_gate_tiers),
            {gate.name for gate in STAR_COIN_GATES},
        )
        self.assertEqual(
            set(self.world.vanilla_gate_tiers.values()),
            set(range(1, 33)),
        )
        item_names = {item.name for item in self.multiworld.get_items()}
        self.assertNotIn("Progressive Gate Pass", item_names)
        self.assertFalse(any(
            gate.permit_item_name in item_names for gate in STAR_COIN_GATES
        ))

    def test_vanilla_gate_logic_respects_cumulative_tiers(self) -> None:
        gates_by_target = {gate.target_stage_name: gate for gate in STAR_COIN_GATES}
        gates_by_tier = {
            tier: next(
                gate for gate in STAR_COIN_GATES
                if self.world.vanilla_gate_tiers[gate.name] == tier
            )
            for tier in (1, 2, 3)
        }
        self.collect_by_name([
            "Desert Pass", "Isle Pass", "Jungle Pass", "Glacier Pass",
            "Mountain Pass", "Cloud Pass", "Volcano Pass",
        ])
        entrances = {
            tier: f"{gate.source_region} -> {gate.region_name}"
            for tier, gate in gates_by_tier.items()
        }

        def effective_tier(gate) -> int:
            return max([
                self.world.vanilla_gate_tiers[gate.name],
                *(
                    effective_tier(gates_by_target[target_name])
                    for target_name in gate.prerequisite_target_stage_names
                ),
            ])

        for available_tier in (1, 2, 3):
            self.collect_n_by_name("Star Coin", available_tier * 5)
            for assigned_tier, gate in gates_by_tier.items():
                self.assertEqual(
                    self.can_reach_entrance(entrances[assigned_tier]),
                    effective_tier(gate) <= available_tier,
                )

    def test_slot_data_restores_the_exact_tier_mapping(self) -> None:
        original = dict(self.world.vanilla_gate_tiers)
        slot_data = self.world.fill_slot_data()
        self.multiworld.re_gen_passthrough = {self.world.game: slot_data}
        self.world.vanilla_gate_tiers = {}

        self.world.generate_early()

        self.assertEqual(self.world.vanilla_gate_tiers, original)

    def test_old_slot_data_without_vanilla_tiers_is_rejected(self) -> None:
        slot_data = self.world.fill_slot_data()
        del slot_data["vanilla_gate_tiers"]
        self.multiworld.re_gen_passthrough = {self.world.game: slot_data}

        with self.assertRaisesRegex(ValueError, "missing required vanilla_gate_tiers"):
            self.world.generate_early()
