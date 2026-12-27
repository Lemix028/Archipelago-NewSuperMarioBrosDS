"""Regression coverage for full-size template generation."""

from typing import ClassVar

from ..data.star_coin_gates import STAR_COIN_GATES
from .bases import NSMBDSTestBase


class TestDefaultTemplateFill(NSMBDSTestBase):
    """The generated default template must provide enough valid progression spots."""

    options: ClassVar[dict[str, object]] = {
        "red_coin_checks": True,
        "one_up_block_checks": True,
        "one_up_block_item_placement": "non_progression",
        "blocksanity": False,
        "world_6_2_bonus_area": True,
        "secret_exit_checks": True,
        "toad_house_checks": True,
        "secret_exit_shortcut_logic": False,
        "secret_exit_world_unlock_logic": False,
        "cannon_route_logic": False,
        "advanced_location_item_placement": "allow_progression",
        "star_coin_gate_mode": "vanilla",
        "tower_castle_keys": True,
        "trap_percentage": 20,
    }

    def setUp(self) -> None:
        # This seed originally exposed the production generator failure.
        self.world_setup(97142355401817360234)


class TestIoniumHighCoinGoalFill(NSMBDSTestBase):
    """A high coin goal and few progression-enabled checks."""

    options: ClassVar[dict[str, object]] = {
        "accessibility": "minimal",
        "progression_balancing": 11,
        "goal": "star_coin_hunt",
        "required_star_coins": 229,
        "red_coin_checks": False,
        "one_up_block_checks": True,
        "one_up_block_item_placement": "excluded",
        "blocksanity": False,
        "world_6_2_bonus_area": False,
        "secret_exit_checks": True,
        "toad_house_checks": False,
        "advanced_location_item_placement": "non_progression",
        "level_randomization": "off",
        "star_coin_gate_mode": "individual",
        "star_coin_gate_gap": 4,
        "star_coin_tracking": "after_level_completion",
        "tower_castle_keys": True,
        "fast_start": False,
        "secret_exit_shortcut_logic": False,
        "secret_exit_world_unlock_logic": False,
        "cannon_route_logic": False,
        "license_mini_mushroom": True,
        "license_blue_shell": False,
        "license_mega_mushroom": False,
        "license_mushroom": False,
        "license_fire_flower": False,
        "license_touchscreen_pocket": True,
        "powerup_permit_placement": "early",
        "selected_powerup_permits": [
            "Mega Mushroom Permit", "Blue Shell Permit", "Mini Mushroom Permit", "Fire Flower Permit",
        ],
        "filler_items": [
            "time_capsule", "life_insurance", "extra_lives", "starman_lite", "powerups",
            "care_package", "trap_shield", "starman", "coins",
        ],
        "trap_percentage": 56,
        "traps": [
            "bonk", "no_turnaround", "coin_thief", "powerup_pickpocket", "slow_speed",
            "button_roulette", "ground_clap", "retro_filter", "boo_curse", "hyper_speed",
            "no_sprint", "auto_run", "no_jump", "head_bonk", "camera_sway", "reverse_controls",
        ],
        "minigames": True,
        "minigame_passes": True,
        "minigame_selection": ["puzzle_panel", "bounce_and_trounce", "memory_match"],
        "minigame_checks": ["entry", "collection", "performance"],
        "minigame_difficulty": "easy",
        "minigame_difficulty_pool": [],
        "minigame_collection_length": "long",
        "minigame_item_placement": "progression",
        "music_randomization": "level",
    }

    def setUp(self) -> None:
        self.world_setup(859699818)

    def test_goal_coins_can_be_placed_behind_gates(self) -> None:
        coins = self.get_items_by_name("Star Coin")
        advancement = [coin for coin in coins if coin.advancement]
        gate_currency = [coin for coin in advancement if not coin.goal_only_star_coin]
        goal_currency = [coin for coin in advancement if coin.goal_only_star_coin]

        self.assertEqual(len(coins), 240)
        target = self.world.options.required_star_coins.value
        self.assertEqual(len(advancement), target)
        self.assertEqual(len(gate_currency), len(STAR_COIN_GATES) * 4)
        self.assertEqual(len(goal_currency), target - len(gate_currency))
        self.assertTrue(all(coin.skip_in_prog_balancing for coin in advancement))

        gated_location = self.multiworld.get_location("World 1-A Goal", self.player)
        self.assertFalse(gated_location.item_rule(gate_currency[0]))
        self.assertTrue(gated_location.item_rule(goal_currency[0]))
        self.assertFalse(gated_location.item_rule(self.world.create_item("Grassland Tower Key")))

        restricted_location = self.multiworld.get_location("World 1-2 Secret Exit", self.player)
        self.assertFalse(restricted_location.item_rule(goal_currency[0]))

    def test_fill_places_gate_budget_then_goal_currency_before_unlocks(self) -> None:
        progression = [item for item in self.multiworld.itempool if item.advancement]
        locations = self.multiworld.get_unfilled_locations(self.player)
        self.world.fill_hook(progression, [], [], locations)

        gate_budget = len(STAR_COIN_GATES) * 4
        target = self.world.options.required_star_coins.value
        self.assertTrue(all(item.name == "Star Coin" and not item.goal_only_star_coin
                            for item in progression[-gate_budget:]))
        self.assertTrue(all(item.name == "Star Coin" and item.goal_only_star_coin
                            for item in progression[-target:-gate_budget]))
        self.assertTrue(all(item.name != "Star Coin" for item in progression[:-target]))


class TestIoniumMaximumCoinGoalFill(TestIoniumHighCoinGoalFill):
    options = {**TestIoniumHighCoinGoalFill.options, "required_star_coins": 240}

    def setUp(self) -> None:
        self.world_setup(41442333)
