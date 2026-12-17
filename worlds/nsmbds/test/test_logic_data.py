"""Catalog integrity tests for the stage-level NSMBDS logic graph."""

import unittest

from ..client.features.block_checks import BlockCheckTrackingMixin
from ..data.logic_data import (
    ADVANCED_LOCATION_NAMES,
    ALL_SECRET_EXITS,
    STAGE_ENTRY_REQUIREMENTS,
    TOAD_HOUSE_ENTRY_REQUIREMENTS,
)
from ..data.powerup_licenses import (
    LARGE_MARIO_LOCATIONS,
    POWERUP_ABILITY_REQUIREMENTS,
    POWERUP_ALTERNATIVE_REQUIREMENTS,
)
from ..data.ram_addresses import AP_EVENT_TYPE_BLOCK_BUMP, AP_EVENT_TYPE_BLOCK_GROUND_POUND
from ..data.star_coin_gates import STAR_COIN_GATES
from ..locations import (
    ACTIVE_STAGE_DEFINITIONS,
    ALL_ACTIVE_DEFINITIONS,
    BOSS_LOCATION_COMPLETION_SOURCES,
    BOSS_LOCATION_NAMES,
    LOCATION_TABLE,
    LocationKind,
    RUNTIME_BLOCK_TO_BLOCKSANITY_LOCATION_NAME,
    STATIC_BLOCKSANITY_DEFINITIONS,
)
from ..data.blocksanity_data import BLOCKSANITY_SPECS
from ..regions import REGION_LIST, REGION_LOCATIONS


class TestLogicCatalog(unittest.TestCase):
    def test_world_eight_seven_hidden_coin_block_is_second(self) -> None:
        blocks = [spec for spec in BLOCKSANITY_SPECS if spec[3] == "World 8-7"]
        self.assertEqual(
            [(spec[2], spec[8], spec[9], spec[10]) for spec in blocks],
            [
                (f"World 8-7 Blocksanity Block {number}", x, y, object_id)
                for number, (x, y, object_id) in enumerate((
                    (22, -38, 30), (46, -42, 73), (115, -42, 37),
                    (118, -38, 30), (140, -40, 48), (141, -40, 37),
                    (143, -40, 31), (144, -40, 48), (182, -43, 49),
                ), start=1)
            ],
        )
        self.assertEqual(blocks[1][1], "course/H07_1.bin@block7+0x02E8:cell:1")
        for spec in blocks:
            self.assertEqual(
                RUNTIME_BLOCK_TO_BLOCKSANITY_LOCATION_NAME[spec[5:10]], spec[2],
            )
        # Inserting the hidden source must preserve the existing blocks' AP IDs.
        self.assertEqual(
            [spec[4] for spec in blocks if spec[10] != 73],
            [17335, 17337, 17336, 17341, 17340, 17339, 17338, 17342],
        )

    def test_world_two_five_inaccessible_bricks_keep_other_ids_stable(self) -> None:
        excluded = {"World 2-5 Blocksanity Block 16", "World 2-5 Blocksanity Block 19"}
        self.assertTrue(excluded.isdisjoint(LOCATION_TABLE))
        self.assertNotIn((1, 5, 30, 60, -29), RUNTIME_BLOCK_TO_BLOCKSANITY_LOCATION_NAME)
        self.assertNotIn((1, 5, 30, 61, -29), RUNTIME_BLOCK_TO_BLOCKSANITY_LOCATION_NAME)
        catalog_ids = {spec[1]: spec[4] for spec in BLOCKSANITY_SPECS}
        for definition in STATIC_BLOCKSANITY_DEFINITIONS:
            self.assertEqual(definition.location_id_offset, catalog_ids[definition.stable_key])
        self.assertEqual(sum(
            definition.stage_name == "World 2-5" for definition in STATIC_BLOCKSANITY_DEFINITIONS
        ), 22)

    def test_bowsers_castle_rotated_room_hits_resolve_to_original_checks(self) -> None:
        stage = "World 8-Bowser's Castle"
        originals_by_copy = {
            7: (6, -32), 8: (3, -32), 9: (4, -32), 10: (5, -32), 11: (2, -32), 12: (1, -32),
            19: (15, 0), 20: (18, -32), 21: (17, -32), 22: (13, 0), 23: (16, -32), 24: (14, -32),
        }
        for spec in BLOCKSANITY_SPECS:
            if spec[3] != stage:
                continue
            name, runtime_key = spec[2], spec[5:10]
            number = int(name.rsplit(" ", 1)[1])
            if number not in originals_by_copy:
                self.assertEqual(RUNTIME_BLOCK_TO_BLOCKSANITY_LOCATION_NAME[runtime_key], name)
                continue
            self.assertNotIn(name, LOCATION_TABLE)
            original, x_offset = originals_by_copy[number]
            if x_offset:
                self.assertIsNone(BlockCheckTrackingMixin._resolve_block_location(
                    runtime_key, AP_EVENT_TYPE_BLOCK_BUMP,
                ))
            rotated_key = (*runtime_key[:3], runtime_key[3] + x_offset, runtime_key[4])
            for event_type in (AP_EVENT_TYPE_BLOCK_BUMP, AP_EVENT_TYPE_BLOCK_GROUND_POUND):
                self.assertEqual(
                    BlockCheckTrackingMixin._resolve_block_location(rotated_key, event_type),
                    f"{stage} Blocksanity Block {original}",
                )

    def test_world_one_four_surface_and_underground_blocks(self) -> None:
        for number, area, x, y, location_id in (
            (22, 7, 137, -24, 0xE54048),
            (23, 7, 137, -28, 0xE5404A),
            (24, 7, 138, -30, 0xE5404D),
            (25, 7, 143, -27, 0xE54052),
            (26, 7, 144, -27, 0xE54053),
            (27, 7, 162, -23, 0xE54055),
            (28, 7, 185, -22, 0xE54054),
            (29, 8, 10, -29, 0xE54059),
            (30, 8, 27, -27, 0xE5405A),
        ):
            name = f"World 1-4 Blocksanity Block {number}"
            event = AP_EVENT_TYPE_BLOCK_GROUND_POUND if number == 29 else AP_EVENT_TYPE_BLOCK_BUMP
            with self.subTest(block=number):
                self.assertEqual(BlockCheckTrackingMixin._resolve_seed_block_location(
                    None, (0, 4, area, x, y), event,
                ), name)
                self.assertEqual(LOCATION_TABLE[name], location_id)
                self.assertEqual(name in LARGE_MARIO_LOCATIONS, area == 8)

    def test_every_stage_and_toad_house_has_an_entry_rule(self) -> None:
        self.assertEqual(
            set(STAGE_ENTRY_REQUIREMENTS),
            {definition.name for definition in ACTIVE_STAGE_DEFINITIONS},
        )
        self.assertEqual(
            set(TOAD_HOUSE_ENTRY_REQUIREMENTS),
            {
                definition.name for definition in ALL_ACTIVE_DEFINITIONS
                if definition.kind is LocationKind.STATIC_TOAD_HOUSE
            },
        )

    def test_every_logic_reference_is_a_real_location(self) -> None:
        route_references = {
            atom
            for requirement in (
                *STAGE_ENTRY_REQUIREMENTS.values(),
                *TOAD_HOUSE_ENTRY_REQUIREMENTS.values(),
            )
            for alternative in requirement
            for atom in alternative
        }
        powerup_references = {
            name
            for requirement in POWERUP_ABILITY_REQUIREMENTS
            for name in requirement.locations
        } | {
            name
            for requirement in POWERUP_ALTERNATIVE_REQUIREMENTS
            for name in requirement.locations
        }
        self.assertLessEqual(
            {reference for reference in route_references if not reference.startswith("REGION:")},
            LOCATION_TABLE.keys(),
        )
        self.assertLessEqual(powerup_references, LOCATION_TABLE.keys())
        self.assertLessEqual(ADVANCED_LOCATION_NAMES, LOCATION_TABLE.keys())

    def test_all_locations_are_assigned_to_exactly_one_region(self) -> None:
        from ..data.minigames import MINIGAME_LOCATION_NAMES
        assigned = [name for names in REGION_LOCATIONS.values() for name in names]
        # Minigame regions are generated from the selected games, separately
        # from the static Story graph. Their complete graph is tested too.
        assigned.extend(MINIGAME_LOCATION_NAMES)
        self.assertEqual(len(assigned), len(set(assigned)))
        self.assertEqual(set(assigned), set(LOCATION_TABLE))
        self.assertEqual(len(LOCATION_TABLE.values()), len(set(LOCATION_TABLE.values())))
        self.assertEqual(len(REGION_LIST), len(set(REGION_LIST)))

    def test_castle_boss_catalog_is_complete(self) -> None:
        self.assertEqual(len(BOSS_LOCATION_NAMES), 9)
        self.assertIn("World 8-Castle Dry Bowser Defeated", BOSS_LOCATION_NAMES)
        self.assertEqual(
            BOSS_LOCATION_COMPLETION_SOURCES["World 2-Castle Mummipokey Defeated"],
            ("World 2-Castle Goal", "World 2-Castle Secret Exit"),
        )
        self.assertTrue(all(
            source in LOCATION_TABLE
            for sources in BOSS_LOCATION_COMPLETION_SOURCES.values()
            for source in sources
        ))

    def test_secret_exit_and_gate_catalogs_are_complete(self) -> None:
        runtime_secret_exits = {
            name for name in LOCATION_TABLE if name.endswith(" Secret Exit")
        }
        self.assertEqual(ALL_SECRET_EXITS, runtime_secret_exits)
        self.assertEqual(len(STAR_COIN_GATES), 32)
        gate_targets = {gate.target_stage_name for gate in STAR_COIN_GATES}
        self.assertIn("World 2 Red Toad House 3", gate_targets)
        self.assertNotIn("World 2 Red Toad House 2", gate_targets)
