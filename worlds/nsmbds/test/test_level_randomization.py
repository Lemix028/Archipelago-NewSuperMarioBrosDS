"""Regression coverage for level randomization and physical check navigation."""

from __future__ import annotations

import struct
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from test.general import gen_steps, setup_multiworld
from worlds.AutoWorld import call_all

from ..client.features.block_checks import BlockCheckTrackingMixin
from ..client.features.goals import GoalHandlingMixin
from ..client.features.locations import LocationTrackingMixin
from ..client.features.red_coins import RedCoinTrackingMixin
from ..data.level_randomization import (
    ALL_STORY_LEVELS,
    FINAL_CASTLE_STAGE,
    IDENTITY_LEVEL_MAPPING,
    LEVEL_AREA_ID_BY_NAME,
    LEVEL_NAME_BY_AREA_ID,
    LEVEL_NODE_OFFSET_BY_NAME,
    LEVEL_RANDOMIZATION_GLOBAL,
    LEVEL_RANDOMIZATION_VERSION,
    LEVEL_RANDOMIZATION_WITHIN_WORLD,
    LEVEL_SLOT_BY_NAME,
    LevelPool,
    generate_level_mapping,
    invert_level_mapping,
    location_map_slot,
    mapping_from_slot_data,
    level_mapping_digest,
    validate_level_mapping,
)
from ..data.ram_addresses import AP_EVENT_TYPE_BLOCK_BUMP, MINI_CASTLE_FLAGS_GAME_DATA_OFFSET
from ..locations import (
    ACTIVE_STAGE_BY_NAME,
    LOCATION_TABLE,
    RUNTIME_BLOCK_TO_BLOCKSANITY_LOCATION_NAME,
    RUNTIME_BLOCK_TO_ONE_UP_LOCATION_NAME,
    RUNTIME_MOVING_BLOCK_TO_BLOCKSANITY_LOCATION_NAME,
    RUNTIME_MOVING_BLOCK_TO_ONE_UP_LOCATION_NAME,
    RED_COIN_CHALLENGE_NAMES_BY_STAGE,
    STAGE_NAME_TO_RUNTIME_COURSE,
    build_boss_location_completion_sources,
    build_mapped_location_ram_map,
    build_secret_exit_ram_requirements,
)
from ..rom.level_randomization import (
    OVERLAY_FILE_ID,
    OVERLAY_ID,
    OVERLAY_RAM_ADDRESS,
    OVERLAY_RAM_SIZE,
    patch_level_randomization,
)
from .bases import NSMBDSTestBase


class TestUniversalTrackerDerivedState(TestCase):
    def test_slot_data_restores_randomized_location_state_with_a_different_seed(self) -> None:
        from .. import NSMBDSWorld

        options = {
            "blocksanity": True,
            "world_6_2_bonus_area": True,
            "blocksanity_global_check_percentage": 30,
            "level_randomization": "global",
            "star_coin_gate_mode": "vanilla",
        }
        original = setup_multiworld(NSMBDSWorld, seed=12345, options=options)
        slot_data = original.worlds[1].fill_slot_data()

        reconstructed = setup_multiworld(NSMBDSWorld, steps=(), seed=98765)
        reconstructed.re_gen_passthrough = {NSMBDSWorld.game: slot_data}
        for step in gen_steps:
            call_all(reconstructed, step)

        original_world = original.worlds[1]
        reconstructed_world = reconstructed.worlds[1]
        self.assertEqual(original_world.level_mapping, reconstructed_world.level_mapping)
        self.assertEqual(original_world.vanilla_gate_tiers, reconstructed_world.vanilla_gate_tiers)
        self.assertEqual(original_world.individual_gate_tiers, reconstructed_world.individual_gate_tiers)
        self.assertEqual(
            {name: getattr(original_world.options, name).value
             for name in original_world.options.__annotations__},
            {name: getattr(reconstructed_world.options, name).value
             for name in reconstructed_world.options.__annotations__},
        )
        self.assertEqual(
            {region.name: sorted(
                (entrance.name, entrance.connected_region.name)
                for entrance in region.exits
            ) for region in original.get_regions(1)},
            {region.name: sorted(
                (entrance.name, entrance.connected_region.name)
                for entrance in region.exits
            ) for region in reconstructed.get_regions(1)},
        )
        self.assertEqual(
            original_world.global_blocksanity_locations,
            reconstructed_world.global_blocksanity_locations,
        )
        self.assertEqual(
            {
                location.name: (
                    location.address,
                    location.progress_type,
                    bool(getattr(location, "is_local_filler_only", False)),
                    bool(getattr(location, "is_non_progression_only", False)),
                )
                for location in original.get_locations(1)
            },
            {
                location.name: (
                    location.address,
                    location.progress_type,
                    bool(getattr(location, "is_local_filler_only", False)),
                    bool(getattr(location, "is_non_progression_only", False)),
                )
                for location in reconstructed.get_locations(1)
            },
        )


class TestLevelMapping(TestCase):

    @staticmethod
    def _slot_data(mapping, mode=LEVEL_RANDOMIZATION_GLOBAL):
        return {
            "level_randomization": mode,
            "level_randomization_version": LEVEL_RANDOMIZATION_VERSION,
            "level_mapping": mapping,
            "level_mapping_digest": level_mapping_digest(mapping),
        }

    def test_area_catalog_covers_every_story_room_and_excludes_cannons(self) -> None:
        self.assertEqual(set(LEVEL_NAME_BY_AREA_ID), set(range(176)) - {20, 43, 65, 87, 106, 128})
        for stage, area in LEVEL_AREA_ID_BY_NAME.items():
            self.assertEqual(LEVEL_NAME_BY_AREA_ID[area], stage)
        for runtime_key, name in {
            **RUNTIME_BLOCK_TO_BLOCKSANITY_LOCATION_NAME,
            **RUNTIME_BLOCK_TO_ONE_UP_LOCATION_NAME,
            **RUNTIME_MOVING_BLOCK_TO_BLOCKSANITY_LOCATION_NAME,
            **RUNTIME_MOVING_BLOCK_TO_ONE_UP_LOCATION_NAME,
        }.items():
            self.assertTrue(name.startswith(LEVEL_NAME_BY_AREA_ID[runtime_key[2]] + " "), name)

    def test_invalid_mapping_fails_with_value_error_before_inversion(self) -> None:
        for mapping in ({"unknown": "unknown"}, {**IDENTITY_LEVEL_MAPPING, "World 1-1": "unknown"}):
            with self.assertRaises(ValueError):
                invert_level_mapping(mapping)

    def test_received_mapping_rejects_missing_version_digest_and_non_bijection(self) -> None:
        data = self._slot_data(generate_level_mapping("corruption", 1, LEVEL_RANDOMIZATION_GLOBAL))
        for field, value in (
            ("level_randomization_version", -1), ("level_mapping_digest", "wrong"),
            ("level_mapping", None), ("level_randomization", 999),
            ("level_mapping", {**IDENTITY_LEVEL_MAPPING, "World 1-1": "World 1-2"}),
        ):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                mapping_from_slot_data({**data, field: value})

    def test_every_shuffled_block_and_one_up_uses_loaded_area(self) -> None:
        from ..data.ram_addresses import AP_EVENT_TYPE_MOVING_BLOCK_OPEN

        catalogs = (
            (RUNTIME_BLOCK_TO_BLOCKSANITY_LOCATION_NAME, AP_EVENT_TYPE_BLOCK_BUMP),
            (RUNTIME_BLOCK_TO_ONE_UP_LOCATION_NAME, AP_EVENT_TYPE_BLOCK_BUMP),
            (RUNTIME_MOVING_BLOCK_TO_BLOCKSANITY_LOCATION_NAME, AP_EVENT_TYPE_MOVING_BLOCK_OPEN),
            (RUNTIME_MOVING_BLOCK_TO_ONE_UP_LOCATION_NAME, AP_EVENT_TYPE_MOVING_BLOCK_OPEN),
        )
        for mode in (LEVEL_RANDOMIZATION_GLOBAL, LEVEL_RANDOMIZATION_WITHIN_WORLD):
            for seed in ("audit-1", "audit-2", "audit-3"):
                mapping = generate_level_mapping(seed, 1, mode)
                inverse = invert_level_mapping(mapping)
                data = self._slot_data(mapping, mode)
                for catalog, event in catalogs:
                    for key, expected in catalog.items():
                        content = LEVEL_NAME_BY_AREA_ID[key[2]]
                        slot_world, slot_level = STAGE_NAME_TO_RUNTIME_COURSE[inverse[content]]
                        # Cover slot IDs, original IDs, and hybrid world/level IDs.
                        for world, level in ((slot_world, slot_level), key[:2], (slot_world, key[1])):
                            self.assertEqual(BlockCheckTrackingMixin._resolve_seed_block_location(
                                data, (world, level, *key[2:]), event,
                            ), expected, (seed, mode, key, expected))

    def test_every_shuffled_red_coin_ring_uses_loaded_area(self) -> None:
        for mode in (LEVEL_RANDOMIZATION_GLOBAL, LEVEL_RANDOMIZATION_WITHIN_WORLD):
            mapping = generate_level_mapping("rings-audit", 1, mode)
            data = self._slot_data(mapping, mode)
            inverse = invert_level_mapping(mapping)
            for content, names in RED_COIN_CHALLENGE_NAMES_BY_STAGE.items():
                content_world, content_level = STAGE_NAME_TO_RUNTIME_COURSE[content]
                slot_world, slot_level = STAGE_NAME_TO_RUNTIME_COURSE[inverse[content]]
                area = {"World 3-1": 45, "World 8-3": 157}.get(
                    content, LEVEL_AREA_ID_BY_NAME[content],
                )
                for index, expected in enumerate(names, 1):
                    x = (5, 217)[index - 1] if content == "World 8-3" else (41, 219)[index - 1]
                    for world, level in ((slot_world, slot_level), (content_world, content_level), (slot_world, content_level)):
                        self.assertEqual(RedCoinTrackingMixin._resolve_seed_red_coin_location(
                            data, world, level, area, x, index,
                        ), expected, (mode, content, world, level))
            for area in (20, 43, 65, 87, 106, 128, 255):
                self.assertIsNone(RedCoinTrackingMixin._resolve_seed_red_coin_location(
                    data, 0, 1, area, 0, 1,
                ))

    def test_directory_and_world_progress_use_physical_slots(self) -> None:
        from ..client.ui.tracker.state import build_level_directory, build_tracker_snapshot, filter_level_directory

        mapping = dict(IDENTITY_LEVEL_MAPPING)
        mapping["World 3-3"], mapping["World 1-1"] = "World 1-1", "World 3-3"
        mapping["World 2-Castle"], mapping["World 3-Castle"] = "World 3-Castle", "World 2-Castle"
        context = SimpleNamespace(
            slot_data=self._slot_data(mapping),
            checked_locations={LOCATION_TABLE["World 3-3 Star Coin 3"]},
            missing_locations={LOCATION_TABLE["World 2-Castle Secret Exit"]},
            items_received=[],
        )
        entries = build_level_directory(context)
        for query in ("W3-3", "World 3-3 Star Coin 3", "world 3-3"):
            found = filter_level_directory(entries, query)
            self.assertEqual(len(found), 1 if "Star Coin" in query else 2)
            self.assertEqual(found[0].map_slot, "World 1-1")
        mini = filter_level_directory(entries, "World 2-Castle Secret Exit")
        self.assertEqual(len(mini), 1)
        self.assertEqual(mini[0].map_slot, "World 2-Castle")
        self.assertEqual(mini[0].content_name, "World 3-Castle")
        self.assertNotIn("World 3-3", [entry.content_name for entry in filter_level_directory(entries, "W3-3", 3)])
        self.assertEqual(dict(build_tracker_snapshot(context).world_progress)["World 1"].checked, 1)
        self.assertEqual(location_map_slot(mapping, "World 2-Castle Star Coin 3"), "World 3-Castle")
        self.assertEqual(location_map_slot(mapping, "World 2-Castle Secret Exit"), "World 2-Castle")

    def test_global_mapping_is_stable_bijective_and_pool_safe(self) -> None:
        mapping = generate_level_mapping("mapping-test", 2, LEVEL_RANDOMIZATION_GLOBAL)
        self.assertEqual(
            mapping,
            generate_level_mapping("mapping-test", 2, LEVEL_RANDOMIZATION_GLOBAL),
        )
        self.assertEqual(set(mapping), set(ALL_STORY_LEVELS))
        self.assertEqual(set(mapping.values()), set(ALL_STORY_LEVELS))
        self.assertEqual(mapping[FINAL_CASTLE_STAGE], FINAL_CASTLE_STAGE)
        self.assertTrue(all(
            LEVEL_SLOT_BY_NAME[slot].pool is LEVEL_SLOT_BY_NAME[content].pool
            for slot, content in mapping.items()
        ))
        self.assertTrue(all(
            slot == FINAL_CASTLE_STAGE or slot != content
            for slot, content in mapping.items()
        ))

    def test_new_mappings_preserve_roaming_actor_spawn_support(self) -> None:
        for mode in (LEVEL_RANDOMIZATION_GLOBAL, LEVEL_RANDOMIZATION_WITHIN_WORLD):
            for seed in range(100):
                mapping = generate_level_mapping(str(seed), 1, mode)
                self.assertTrue(all(
                    LEVEL_SLOT_BY_NAME[slot].supports_hammer_bro
                    == LEVEL_SLOT_BY_NAME[content].supports_hammer_bro
                    for slot, content in mapping.items()
                ), (seed, mode))

    def test_legacy_mapping_version_remains_loadable(self) -> None:
        mapping = dict(IDENTITY_LEVEL_MAPPING)
        mapping["World 1-1"], mapping["World 8-3"] = "World 8-3", "World 1-1"
        data = {**self._slot_data(mapping), "level_randomization_version": 1}
        self.assertEqual(mapping_from_slot_data(data), mapping)

    def test_within_world_mapping_never_crosses_worlds(self) -> None:
        mapping = generate_level_mapping(
            "mapping-test", 2, LEVEL_RANDOMIZATION_WITHIN_WORLD
        )
        self.assertTrue(all(
            LEVEL_SLOT_BY_NAME[slot].world_number
            == LEVEL_SLOT_BY_NAME[content].world_number
            for slot, content in mapping.items()
        ))
        validate_level_mapping(mapping, LEVEL_RANDOMIZATION_WITHIN_WORLD)

    def test_global_mapping_rejects_cross_pool_corruption(self) -> None:
        mapping = generate_level_mapping("mapping-test", 1, LEVEL_RANDOMIZATION_GLOBAL)
        normal = next(name for name in mapping if LEVEL_SLOT_BY_NAME[name].pool is LevelPool.NORMAL)
        tower = next(name for name in mapping if LEVEL_SLOT_BY_NAME[name].pool is LevelPool.TOWER)
        mapping[normal], mapping[tower] = mapping[tower], mapping[normal]
        with self.assertRaisesRegex(ValueError, "Incompatible level mapping"):
            validate_level_mapping(mapping, LEVEL_RANDOMIZATION_GLOBAL)

    def test_secret_and_boss_sources_follow_destination_slots(self) -> None:
        mapping = generate_level_mapping("mapping-test", 1, LEVEL_RANDOMIZATION_GLOBAL)
        secret_requirements = build_secret_exit_ram_requirements(mapping)
        source = mapping["World 1-2"]
        self.assertIn(f"{source} Secret Exit", secret_requirements)
        self.assertEqual(
            secret_requirements[f"{source} Secret Exit"],
            ((0xD2, 0xC0), (0xDE, 0xC0)),
        )

        castle_content = mapping["World 2-Castle"]
        stage = ACTIVE_STAGE_BY_NAME["World 2-Castle"]
        goal_offset = stage.goal_ram_offset if stage.goal_ram_offset is not None else stage.ram_offset
        self.assertEqual(
            secret_requirements["World 2-Castle Secret Exit"],
            ((goal_offset, 0x10), (MINI_CASTLE_FLAGS_GAME_DATA_OFFSET, 0x01)),
        )
        boss_name = next(
            name for name in build_boss_location_completion_sources(mapping)
            if name.startswith(castle_content + " ")
        )
        self.assertIn(
            "World 2-Castle Secret Exit",
            build_boss_location_completion_sources(mapping)[boss_name],
        )

    def test_world_7_secret_exits_do_not_require_clearing_the_next_level(self) -> None:
        reported_mapping = {
            **IDENTITY_LEVEL_MAPPING,
            "World 7-Ghost House": "World 7-4",
            "World 7-4": "World 7-5",
            "World 7-5": "World 7-6",
            "World 7-6": "World 7-Ghost House",
        }
        validate_level_mapping(reported_mapping, LEVEL_RANDOMIZATION_WITHIN_WORLD)
        for level_mapping in (IDENTITY_LEVEL_MAPPING, reported_mapping):
            requirements = build_secret_exit_ram_requirements(level_mapping)
            for slot, entrance_path, separate_path, normal_path in (
                ("World 7-Ghost House", 0x189, 0x18A, 0x17E),
                ("World 7-5", 0x183, 0x184, 0x18E),
                ("World 7-6", 0x18F, 0x190, 0x18D),
            ):
                check = f"{level_mapping[slot]} Secret Exit"
                with self.subTest(check=check, slot=slot):
                    game_data = bytearray(0x191)
                    game_data[normal_path] = 0xC0
                    self.assertFalse(LocationTrackingMixin._is_location_completed(
                        check, bytes(game_data), secret_exit_requirements=requirements,
                    ))
                    game_data[separate_path] = 0xC0
                    self.assertFalse(LocationTrackingMixin._is_location_completed(
                        check, bytes(game_data), secret_exit_requirements=requirements,
                    ))
                    game_data[separate_path] = 0
                    game_data[entrance_path] = 0xC0
                    self.assertTrue(LocationTrackingMixin._is_location_completed(
                        check, bytes(game_data), secret_exit_requirements=requirements,
                    ))

    def test_course_checks_read_the_slot_that_hosts_the_content(self) -> None:
        mapping = dict(IDENTITY_LEVEL_MAPPING)
        mapping["World 1-1"], mapping["World 2-1"] = "World 2-1", "World 1-1"
        ram_map = build_mapped_location_ram_map(mapping)
        slot = ACTIVE_STAGE_BY_NAME["World 2-1"]
        goal_offset = slot.goal_ram_offset if slot.goal_ram_offset is not None else slot.ram_offset

        self.assertEqual(ram_map["World 1-1 Goal"], (goal_offset, 0x10))
        self.assertEqual(ram_map["World 1-1 Star Coin 2"], (slot.ram_offset, 0x02))

        goal_data = bytearray(goal_offset + 1)
        goal_data[goal_offset] = 0x90
        self.assertTrue(LocationTrackingMixin._is_location_completed(
            "World 1-1 Goal", bytes(goal_data), location_ram_map=ram_map
        ))
        coin_data = bytearray(slot.ram_offset + 1)
        coin_data[slot.ram_offset] = 0x02
        self.assertTrue(LocationTrackingMixin._is_location_completed(
            "World 1-1 Star Coin 2", bytes(coin_data), location_ram_map=ram_map
        ))

        goal_data[goal_offset] = 0x10
        self.assertFalse(LocationTrackingMixin._is_location_completed(
            "World 1-1 Goal", bytes(goal_data), location_ram_map=ram_map
        ))

    def test_randomized_boss_uses_the_host_slot_goal(self) -> None:
        mapping = dict(IDENTITY_LEVEL_MAPPING)
        mapping["World 1-Castle"], mapping["World 3-Castle"] = (
            "World 3-Castle", "World 1-Castle"
        )
        sources = build_boss_location_completion_sources(mapping)
        ram_map = build_mapped_location_ram_map(mapping)
        boss_name = next(name for name in sources if name.startswith("World 1-Castle "))
        slot = ACTIVE_STAGE_BY_NAME["World 3-Castle"]
        goal_offset = slot.goal_ram_offset if slot.goal_ram_offset is not None else slot.ram_offset
        game_data = bytearray(goal_offset + 1)
        game_data[goal_offset] = 0x90
        self.assertTrue(LocationTrackingMixin._is_location_completed(
            boss_name, bytes(game_data), boss_completion_sources=sources,
            location_ram_map=ram_map,
        ))

    def test_final_castle_gate_uses_the_course_in_tower_two_slot(self) -> None:
        mapping = generate_level_mapping("mapping-test", 1, LEVEL_RANDOMIZATION_GLOBAL)
        slot_data = {
            "goal": 0,
            "tower_castle_keys": False,
            "level_randomization": LEVEL_RANDOMIZATION_GLOBAL,
            "level_randomization_version": LEVEL_RANDOMIZATION_VERSION,
            "level_mapping": mapping,
            "level_mapping_digest": level_mapping_digest(mapping),
        }
        handler = GoalHandlingMixin()
        handler._observed_locations = {
            LOCATION_TABLE[f"{mapping['World 8-Tower 2']} Goal"]
        }
        context = SimpleNamespace(slot_data=slot_data, items_received=[])
        self.assertTrue(handler._final_castle_gate_should_open(context))

    def test_block_runtime_slot_identity_resolves_loaded_content(self) -> None:
        mapping = dict(IDENTITY_LEVEL_MAPPING)
        mapping["World 1-1"], mapping["World 8-3"] = "World 8-3", "World 1-1"
        slot_data = {
            "level_randomization": LEVEL_RANDOMIZATION_GLOBAL,
            "level_randomization_version": LEVEL_RANDOMIZATION_VERSION,
            "level_mapping": mapping,
            "level_mapping_digest": level_mapping_digest(mapping),
        }
        source_key, expected_name = next(
            (key, name)
            for key, name in RUNTIME_BLOCK_TO_BLOCKSANITY_LOCATION_NAME.items()
            if key[:2] == (7, 3)
        )
        reported_key = (0, 1, *source_key[2:])
        self.assertEqual(
            BlockCheckTrackingMixin._resolve_seed_block_location(
                slot_data,
                reported_key,
                AP_EVENT_TYPE_BLOCK_BUMP,
            ),
            expected_name,
        )
        self.assertEqual(
            BlockCheckTrackingMixin._resolve_seed_block_location(
                slot_data,
                source_key,
                AP_EVENT_TYPE_BLOCK_BUMP,
            ),
            expected_name,
        )

    def test_red_coin_runtime_slot_identity_resolves_loaded_content(self) -> None:
        mapping = dict(IDENTITY_LEVEL_MAPPING)
        mapping["World 1-1"], mapping["World 3-1"] = "World 3-1", "World 1-1"
        slot_data = {
            "level_randomization": LEVEL_RANDOMIZATION_GLOBAL,
            "level_randomization_version": LEVEL_RANDOMIZATION_VERSION,
            "level_mapping": mapping,
            "level_mapping_digest": level_mapping_digest(mapping),
        }
        self.assertEqual(
            RedCoinTrackingMixin._resolve_seed_red_coin_location(
                slot_data,
                2,
                1,
                0,
                0,
                1,
            ),
            "World 1-1 Red Coin Challenge",
        )


class TestGlobalLevelRandomizationGeneration(NSMBDSTestBase):
    options = {
        "level_randomization": "global",
        "secret_exit_checks": True,
        "secret_exit_shortcut_logic": True,
        "secret_exit_world_unlock_logic": True,
        "cannon_route_logic": True,
    }

    def test_slot_entrances_and_course_checks_use_the_same_mapping(self) -> None:
        mapping = self.world.level_mapping
        content = mapping["World 1-1"]
        entrance = self.multiworld.get_entrance("World 1 -> World 1-1", self.player)
        self.assertEqual(entrance.connected_region.name, content)
        goal = self.multiworld.get_location(f"{content} Goal", self.player)
        self.assertEqual(goal.parent_region.name, content)

        castle_content = mapping["World 2-Castle"]
        mini_exit = self.multiworld.get_location(
            "World 2-Castle Secret Exit", self.player
        )
        self.assertEqual(mini_exit.parent_region.name, castle_content)

    def test_mapping_round_trips_through_slot_data(self) -> None:
        original = dict(self.world.level_mapping)
        slot_data = self.world.fill_slot_data()
        self.assertEqual(slot_data["level_mapping"], original)
        self.assertEqual(slot_data["level_randomization_version"], LEVEL_RANDOMIZATION_VERSION)
        self.assertEqual(slot_data["level_mapping_digest"], level_mapping_digest(original))

        self.multiworld.re_gen_passthrough = {self.world.game: slot_data}
        self.world.level_mapping = {}
        self.world.generate_early()
        self.assertEqual(self.world.level_mapping, original)

    def test_hints_locate_every_course_check_and_mini_exit(self) -> None:
        hints = {}
        self.world.extend_hint_information(hints)
        for location in self.multiworld.get_locations(self.player):
            if location.address is None:
                continue
            slot = location_map_slot(self.world.level_mapping, location.name)
            if slot is not None:
                self.assertEqual(hints[self.player][location.address], f"Map slot: {slot}")


class TestWithinWorldLevelRandomizationGeneration(NSMBDSTestBase):
    options = {
        "level_randomization": "within_world",
        "secret_exit_checks": True,
    }


class TestRandomizedGenerationMatrix(TestCase):
    def test_goals_gates_routes_keys_and_check_categories_fill_and_remain_reachable(self) -> None:
        from BaseClasses import CollectionState
        from Fill import distribute_items_restrictive
        from .. import NSMBDSWorld

        for mode in ("global", "within_world"):
            for goal in range(4):
                for gate in range(3):
                    profile = goal * 3 + gate
                    with self.subTest(mode=mode, goal=goal, gate=gate):
                        options = {
                            "level_randomization": mode,
                            "goal": goal,
                            "required_star_coins": (30, 80, 160, 240)[goal],
                            "star_coin_gate_mode": gate,
                            "star_coin_gate_gap": (3, 4, 5)[gate],
                            "tower_castle_keys": bool(profile % 2),
                            "secret_exit_checks": bool(profile % 2),
                            "secret_exit_shortcut_logic": bool(profile & 1),
                            "secret_exit_world_unlock_logic": bool(profile & 2),
                            "cannon_route_logic": bool(profile & 4),
                            "toad_house_checks": bool(profile % 2),
                            "red_coin_checks": bool(profile % 2),
                            "one_up_block_checks": bool(profile % 2),
                            "blocksanity": profile % 3 == 0,
                            "world_6_2_bonus_area": bool(profile % 2),
                            "blocksanity_global_check_percentage": (0, 30, 100)[gate],
                            "blocksanity_item_placement": gate,
                            "license_mini_mushroom": bool(profile % 2),
                            "license_blue_shell": bool(profile % 2),
                        }
                        multiworld = setup_multiworld(NSMBDSWorld, seed=8400 + profile, options=options)
                        distribute_items_restrictive(multiworld)
                        call_all(multiworld, "post_fill")
                        call_all(multiworld, "finalize_multiworld")
                        state = CollectionState(multiworld)
                        remaining = set(multiworld.get_locations(1))
                        while remaining:
                            sphere = {location for location in remaining if location.can_reach(state)}
                            self.assertTrue(sphere, f"Unreachable: {sorted(location.name for location in remaining)}")
                            remaining -= sphere
                            for location in sphere:
                                if location.item:
                                    state.collect(location.item, True, location)
                        self.assertTrue(multiworld.has_beaten_game(state, 1))


class TestRandomizedRouteRequirements(NSMBDSTestBase):
    options = {
        "level_randomization": "global",
        "secret_exit_checks": True,
        "secret_exit_shortcut_logic": True,
        "secret_exit_world_unlock_logic": True,
        "cannon_route_logic": True,
        "tower_castle_keys": False,
        "license_blue_shell": True,
        "license_mini_mushroom": True,
    }

    def setUp(self) -> None:
        mapping = dict(IDENTITY_LEVEL_MAPPING)
        for first, second in (
            ("World 1-2", "World 1-Tower"),
            ("World 2-4", "World 5-B"),
            ("World 1-1", "World 6-2"),
        ):
            mapping[first], mapping[second] = mapping[second], mapping[first]
        with patch("worlds.nsmbds.generate_level_mapping", return_value=mapping):
            super().setUp()

    def test_tower_secret_exit_gates_destination_toad_house(self) -> None:
        self.collect_all_but("Blue Shell Permit")
        self.assertTrue(self.can_reach_location("World 1-Tower Goal"))
        self.assertFalse(self.can_reach_location("World 1-Tower Secret Exit"))
        self.assertFalse(self.can_reach_location("World 1 Red Toad House 1 Goal"))
        self.collect_by_name("Blue Shell Permit")
        self.assertTrue(self.can_reach_location("World 1 Red Toad House 1 Goal"))

    def test_toad_house_does_not_keep_vanilla_mini_requirement(self) -> None:
        self.collect_all_but("Mini Mushroom Permit")
        self.assertTrue(self.can_reach_location("World 5-B Secret Exit"))
        self.assertTrue(self.can_reach_location("World 2 Red Toad House 2 Goal"))

    def test_bonus_room_follows_world_six_two_content(self) -> None:
        region = self.multiworld.get_region("World 6-2 Bonus Area", self.player)
        self.assertEqual([entrance.parent_region.name for entrance in region.entrances],
                         ["World 6-2"])


class TestShuffledCastleAndToadHouse(NSMBDSTestBase):
    options = {
        "level_randomization": "global",
        "secret_exit_checks": True,
        "tower_castle_keys": True,
        "license_mini_mushroom": True,
        "star_coin_gate_mode": "individual",
        "toad_house_checks": True,
    }

    def setUp(self) -> None:
        mapping = dict(IDENTITY_LEVEL_MAPPING)
        for first, second in (
            ("World 2-Castle", "World 7-Castle"),
            ("World 6-B", "World 6-5"),
        ):
            mapping[first], mapping[second] = mapping[second], mapping[first]
        with patch("worlds.nsmbds.generate_level_mapping", return_value=mapping):
            super().setUp()

    def test_mini_clear_and_regular_clear_use_the_same_physical_castle(self) -> None:
        regular = "World 7-Castle Goal"
        mini = "World 2-Castle Secret Exit"
        self.collect_by_name(["Desert Pass", "Desert Tower Key", "Sky Castle Key"])
        self.assertFalse(self.can_reach_location(regular))
        self.assertFalse(self.can_reach_location(mini))
        self.collect_by_name("Desert Castle Key")
        self.assertTrue(self.can_reach_location(regular))
        self.assertFalse(self.can_reach_location(mini))
        self.collect_by_name("Mini Mushroom Permit")
        self.assertTrue(self.can_reach_location(mini))
        self.assertFalse(self.can_reach_location("World 2-Castle Goal"))
        self.assertEqual(
            build_boss_location_completion_sources(self.world.level_mapping)["World 7-Castle Lakithunder Defeated"],
            (regular, mini),
        )

    def test_green_house_follows_the_six_b_sign_and_shuffled_course(self) -> None:
        house = "World 6 Green Toad House 2 Goal"
        shuffled_goal = "World 6-5 Goal"
        permit = "World 6-B Gate Pass"
        coins = self.world.individual_gate_tiers[permit] * self.world.options.star_coin_gate_gap.value
        self.collect_by_name(["Mountain Pass", "Mountain Tower 1 Key", "Mountain Tower 2 Key"])
        self.collect_n_by_name("Star Coin", coins - 1)
        self.collect_by_name("World 6 Red Toad House 2 Gate Pass")
        self.assertTrue(self.can_reach_location("World 6-B Goal"))  # Loaded at the ungated 6-5 slot.
        self.assertFalse(self.can_reach_location(shuffled_goal))
        self.assertFalse(self.can_reach_location(house))
        self.collect_by_name(permit)
        self.assertFalse(self.can_reach_location(house))
        self.collect_by_name("Star Coin")
        self.remove_by_name("World 6 Red Toad House 2 Gate Pass")
        self.assertTrue(self.can_reach_location(shuffled_goal))
        self.assertTrue(self.can_reach_location(house))


class TestMiniExitInTowerSlot(NSMBDSTestBase):
    options = {
        "level_randomization": "global",
        "secret_exit_checks": True,
        "secret_exit_shortcut_logic": True,
        "tower_castle_keys": False,
        "license_blue_shell": True,
        "license_mini_mushroom": True,
    }

    def setUp(self) -> None:
        mapping = dict(IDENTITY_LEVEL_MAPPING)
        mapping["World 1-Tower"], mapping["World 2-4"] = "World 2-4", "World 1-Tower"
        with patch("worlds.nsmbds.generate_level_mapping", return_value=mapping):
            super().setUp()

    def test_tower_slot_requires_mini_for_loaded_secret_exit(self) -> None:
        self.collect_all_but("Mini Mushroom Permit")
        entrance = self.multiworld.get_entrance("World 1 -> World 1-Tower", self.player)
        self.assertEqual(entrance.connected_region.name, "World 2-4")
        self.assertTrue(self.can_reach_location("World 2-4 Goal"))
        self.assertFalse(self.can_reach_location("World 2-4 Secret Exit"))
        self.collect_by_name("Mini Mushroom Permit")
        self.assertTrue(self.can_reach_location("World 2-4 Secret Exit"))

    def test_tower_slot_does_not_keep_original_blue_shell_requirement(self) -> None:
        self.collect_all_but("Blue Shell Permit")
        self.assertTrue(self.can_reach_location("World 2-4 Secret Exit"))
        self.assertFalse(self.can_reach_location("World 1-Tower Secret Exit"))
        self.collect_by_name("Blue Shell Permit")
        self.assertTrue(self.can_reach_location("World 1-Tower Secret Exit"))


class TestRandomizedHiddenExitRequirements(TestRandomizedRouteRequirements):
    options = {**TestRandomizedRouteRequirements.options, "secret_exit_checks": False}


class TestTrackerRandomizedRouteRequirements(TestRandomizedHiddenExitRequirements):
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

        # UT starts from defaults and must restore all options and the mapping.
        self.options = {}
        with patch.object(NSMBDSWorld, "generate_early", restore_seed), patch(
            "worlds.nsmbds.generate_level_mapping",
            side_effect=AssertionError("Tracker must not generate a new mapping"),
        ):
            self.world_setup(seed=12345)


class TestLevelRandomizationRomPatch(TestCase):

    @staticmethod
    def _synthetic_rom() -> tuple[bytes, int, int]:
        overlay_table_offset = 0x100
        fat_offset = 0x200
        old_start = 0x1000
        old_end = old_start + OVERLAY_RAM_SIZE
        rom = bytearray(old_end + OVERLAY_RAM_SIZE + 0x1000)
        struct.pack_into("<II", rom, 0x50, overlay_table_offset, 32)
        struct.pack_into("<II", rom, 0x48, fat_offset, (OVERLAY_FILE_ID + 1) * 8)
        struct.pack_into(
            "<IIIIIIII",
            rom,
            overlay_table_offset,
            OVERLAY_ID,
            OVERLAY_RAM_ADDRESS,
            OVERLAY_RAM_SIZE,
            0,
            0,
            0,
            OVERLAY_FILE_ID,
            0,
        )
        struct.pack_into(
            "<II", rom, fat_offset + OVERLAY_FILE_ID * 8, old_start, old_end
        )
        for stage_name in ALL_STORY_LEVELS:
            rom[old_start + LEVEL_NODE_OFFSET_BY_NAME[stage_name]] = (
                LEVEL_AREA_ID_BY_NAME[stage_name]
            )
        return bytes(rom), overlay_table_offset, fat_offset

    def test_rom_patch_rehomes_uncompressed_overlay_and_writes_all_nodes(self) -> None:
        rom, overlay_entry, fat_offset = self._synthetic_rom()
        mapping = generate_level_mapping("rom-test", 1, LEVEL_RANDOMIZATION_GLOBAL)
        slot_data = {
            "level_randomization": LEVEL_RANDOMIZATION_GLOBAL,
            "level_randomization_version": LEVEL_RANDOMIZATION_VERSION,
            "level_mapping": mapping,
            "level_mapping_digest": level_mapping_digest(mapping),
        }
        patched = patch_level_randomization(rom, slot_data)
        new_start, new_end = struct.unpack_from(
            "<II", patched, fat_offset + OVERLAY_FILE_ID * 8
        )
        self.assertEqual(new_end - new_start, OVERLAY_RAM_SIZE)
        self.assertEqual(struct.unpack_from("<I", patched, overlay_entry + 0x1C)[0], 0)
        for slot_name in ALL_STORY_LEVELS:
            self.assertEqual(
                patched[new_start + LEVEL_NODE_OFFSET_BY_NAME[slot_name]],
                LEVEL_AREA_ID_BY_NAME[mapping[slot_name]],
            )
