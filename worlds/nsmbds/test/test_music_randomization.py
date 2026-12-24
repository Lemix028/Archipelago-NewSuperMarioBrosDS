"""Regression coverage for deterministic music randomization."""

from __future__ import annotations

import struct
from collections import Counter
from random import Random
from unittest import TestCase

from ..data.music import (
    BAH_SEQUENCE_IDS,
    LEVEL_MUSIC_CONTEXTS,
    LEVEL_TRACKS,
    MIXED_LEVEL_TRACKS,
    MUSIC_RANDOMIZATION_MIXED_LEVELS_AND_WORLD_MAPS,
    MUSIC_RANDOMIZATION_LEVELS,
    MUSIC_RANDOMIZATION_LEVELS_AND_WORLD_MAPS,
    MUSIC_RANDOMIZATION_OFF,
    SAFE_LEVEL_SEQUENCE_IDS,
    SAFE_MIXED_LEVEL_SEQUENCE_IDS,
    SAFE_WORLD_MAP_SEQUENCE_IDS,
    TRACK_BY_ID,
    WORLD_MAP_MUSIC_CONTEXTS,
    MusicCategory,
    MusicTrack,
    balanced_music_assignment,
    generate_music_mapping,
    validate_music_mapping,
)
from ..rom.map_music_hook import patch_map_music_loader
from ..rom.music import (
    WORLD_MAP_MUSIC_TABLE_OFFSET,
    patch_course_music_data,
    patch_music_randomization,
    patch_world_map_music_overlay,
)
from ..rom.music_sequence import combine_music_sequences, has_music_events, read_music_sequence


def _sequence(commands: bytes) -> bytes:
    return struct.pack(
        "<4sHHIHH4sII", b"SSEQ", 0xFEFF, 0x100, len(commands) + 28,
        16, 1, b"DATA", len(commands) + 12, 28,
    ) + commands


class TestMusicMapping(TestCase):

    def test_off_has_no_mapping(self) -> None:
        self.assertEqual(generate_music_mapping(Random(1), MUSIC_RANDOMIZATION_OFF), ({}, {}))

    def test_level_mapping_is_deterministic_balanced_and_safe(self) -> None:
        first = generate_music_mapping(Random(12345), MUSIC_RANDOMIZATION_LEVELS)
        second = generate_music_mapping(Random(12345), MUSIC_RANDOMIZATION_LEVELS)
        different = generate_music_mapping(Random(54321), MUSIC_RANDOMIZATION_LEVELS)
        self.assertEqual(first, second)
        self.assertNotEqual(first, different)
        levels, maps = first
        self.assertFalse(maps)
        self.assertEqual(set(levels), {context.name for context in LEVEL_MUSIC_CONTEXTS})
        self.assertEqual(len(levels), 80)
        for has_bah in (True, False):
            counts = Counter(
                value for value in levels.values()
                if (value in BAH_SEQUENCE_IDS) == has_bah
            )
            self.assertLessEqual(max(counts.values()) - min(counts.values()), 1)
        self.assertEqual(
            {name for name, value in levels.items() if value in BAH_SEQUENCE_IDS},
            {context.name for context in LEVEL_MUSIC_CONTEXTS
             if context.original_sequence_id in BAH_SEQUENCE_IDS},
        )
        self.assertTrue(set(levels.values()) <= SAFE_LEVEL_SEQUENCE_IDS)
        self.assertTrue(set(levels.values()) <= set(TRACK_BY_ID))
        self.assertTrue(set(levels.values()).isdisjoint(SAFE_WORLD_MAP_SEQUENCE_IDS))
        self.assertTrue(all(TRACK_BY_ID[value].category is MusicCategory.LEVEL for value in levels.values()))
        validate_music_mapping(MUSIC_RANDOMIZATION_LEVELS, levels, maps)
        self.assertIn(levels["World 2-5"], BAH_SEQUENCE_IDS)
        incompatible = dict(levels)
        incompatible["World 2-5"] = 10
        with self.assertRaisesRegex(ValueError, "music-event availability"):
            validate_music_mapping(MUSIC_RANDOMIZATION_LEVELS, incompatible, maps)

    def test_world_maps_are_a_safe_derangement(self) -> None:
        levels, maps = generate_music_mapping(
            Random(777), MUSIC_RANDOMIZATION_LEVELS_AND_WORLD_MAPS
        )
        self.assertEqual(set(maps.values()), SAFE_WORLD_MAP_SEQUENCE_IDS)
        self.assertTrue(all(
            maps[context.name] != context.original_sequence_id
            for context in WORLD_MAP_MUSIC_CONTEXTS
        ))
        validate_music_mapping(MUSIC_RANDOMIZATION_LEVELS_AND_WORLD_MAPS, levels, maps)
        invalid_maps = dict.fromkeys(maps, 100)
        with self.assertRaisesRegex(ValueError, "one-to-one permutation"):
            validate_music_mapping(
                MUSIC_RANDOMIZATION_LEVELS_AND_WORLD_MAPS, levels, invalid_maps
            )

    def test_mixed_mode_uses_all_19_tracks_across_levels_and_worlds(self) -> None:
        levels, maps = generate_music_mapping(
            Random(2468), MUSIC_RANDOMIZATION_MIXED_LEVELS_AND_WORLD_MAPS
        )
        self.assertEqual(len(MIXED_LEVEL_TRACKS), 19)
        combined_values = (*levels.values(), *maps.values())
        self.assertEqual(set(combined_values), SAFE_MIXED_LEVEL_SEQUENCE_IDS)
        self.assertTrue(set(maps.values()) & SAFE_LEVEL_SEQUENCE_IDS)
        self.assertTrue(set(levels.values()) & SAFE_WORLD_MAP_SEQUENCE_IDS)
        counts = Counter(combined_values)
        self.assertLessEqual(max(counts.values()) - min(counts.values()), 1)
        validate_music_mapping(
            MUSIC_RANDOMIZATION_MIXED_LEVELS_AND_WORLD_MAPS, levels, maps
        )

    def test_small_pools_terminate(self) -> None:
        contexts = LEVEL_MUSIC_CONTEXTS[:5]
        one = (MusicTrack("one", "One", 200, MusicCategory.LEVEL, True),)
        two = one + (MusicTrack("two", "Two", 201, MusicCategory.LEVEL, True),)
        with self.assertRaises(ValueError):
            balanced_music_assignment(contexts, (), Random(1))
        self.assertEqual(set(balanced_music_assignment(contexts, one, Random(1)).values()), {200})
        counts = Counter(balanced_music_assignment(contexts, two, Random(1)).values())
        self.assertLessEqual(max(counts.values()) - min(counts.values()), 1)


class TestMusicRomPatching(TestCase):

    def test_off_returns_exact_original(self) -> None:
        original = b"not even a ROM"
        self.assertIs(patch_music_randomization(original, {"music_randomization": 0}), original)

    def test_course_patch_only_replaces_safe_view_music(self) -> None:
        course = bytearray(160)
        struct.pack_into("<II", course, 7 * 8, 112, 48)
        course[122] = 26
        course[138] = 15
        course[154] = 80
        patched, count = patch_course_music_data(bytes(course), 6, lambda _source, target: target)
        self.assertEqual(count, 1)
        self.assertEqual(patched[122], 6)
        self.assertEqual(patched[138], 15)
        self.assertEqual(patched[154], 80)
        self.assertEqual(len(patched), len(course))

    def test_course_patch_preserves_music_event_availability_per_view(self) -> None:
        course = bytearray(160)
        struct.pack_into("<II", course, 7 * 8, 112, 48)
        course[122] = 6   # Desert has music events.
        course[138] = 10  # Bonus Room has none.
        course[154] = 9   # Underground has music events.
        calls = []

        def resolve(source: int, target: int) -> int:
            calls.append((source, target))
            return {6: 35, 9: 36, 10: 16}[source]

        patched, count = patch_course_music_data(bytes(course), 24, resolve)
        self.assertEqual(count, 2)
        self.assertEqual((patched[122], patched[138], patched[154]), (35, 10, 36))
        self.assertEqual(calls, [(6, 24), (9, 24)])
        patched, count = patch_course_music_data(bytes(course), 16, resolve)
        self.assertEqual(count, 1)
        self.assertEqual((patched[122], patched[138], patched[154]), (6, 16, 9))

    def test_world_map_patch_preserves_non_world_entries(self) -> None:
        overlay = bytearray(WORLD_MAP_MUSIC_TABLE_OFFSET + 40)
        struct.pack_into(
            "<10I", overlay, WORLD_MAP_MUSIC_TABLE_OFFSET,
            *range(100, 108), 29, 112,
        )
        mapping = {
            context.name: 100 + ((context.table_index + 1) % 8)
            for context in WORLD_MAP_MUSIC_CONTEXTS
        }
        patched = patch_world_map_music_overlay(bytes(overlay), mapping)
        values = struct.unpack_from("<10I", patched, WORLD_MAP_MUSIC_TABLE_OFFSET)
        self.assertEqual(values[:8], tuple(mapping[f"World {index}"] for index in range(1, 9)))
        self.assertEqual(values[8:], (29, 112))
        self.assertEqual(len(patched), len(overlay))

    def test_map_loader_redirects_both_loading_and_playback(self) -> None:
        ram = 0x020CC2E0
        overlay = bytearray(0x22060)
        load_call = 0x020D02EC - ram
        play_call = 0x020D6AAC - ram
        struct.pack_into("<I", overlay, load_call, 0xEBFD0641)
        struct.pack_into("<I", overlay, play_call, 0xEBFCECF2)
        patched = patch_map_music_loader(bytes(overlay), ram)
        self.assertEqual(len(patched), len(overlay))
        self.assertEqual(struct.unpack_from("<I", patched, load_call)[0], 0xEB007683)
        self.assertEqual(struct.unpack_from("<I", patched, play_call)[0], 0xEB005C9E)

    def test_bounds_are_rejected(self) -> None:
        course = bytearray(112)
        struct.pack_into("<II", course, 7 * 8, 112, 16)
        with self.assertRaisesRegex(ValueError, "invalid view block"):
            patch_course_music_data(bytes(course), 6, lambda _source, target: target)
        with self.assertRaisesRegex(ValueError, "too short"):
            patch_world_map_music_overlay(b"", {
                context.name: context.original_sequence_id
                for context in WORLD_MAP_MUSIC_CONTEXTS
            })


class TestMusicSequence(TestCase):
    def test_original_cue_ticks_and_loop_survive_tempo_change(self) -> None:
        original = read_music_sequence(_sequence(bytes.fromhex(
            "e1 42 00 80 04 e1 6e 00 b0 02 01 00 80 07 b0 02 01 00 80 03 94 08 00 00"
        )))
        replacement = read_music_sequence(_sequence(bytes.fromhex(
            "e1 a0 00 c7 00 81 01 3c 64 08 b0 01 01 00 80 10 94 05 00 00"
        )))
        tracks = read_music_sequence(combine_music_sequences(original, replacement, keep_cues=True))
        self.assertEqual(tracks[0], original[0])
        self.assertFalse(has_music_events(tracks[1:]))
        self.assertIn(b"\x3c\x64", [event.command for event in tracks[1].events])

    def test_music_cannot_introduce_cues_to_a_cueless_view(self) -> None:
        original = read_music_sequence(_sequence(bytes.fromhex("e1 78 00 80 10 ff")))
        replacement = read_music_sequence(_sequence(bytes.fromhex(
            "e1 a0 00 c7 00 3c 64 08 b0 02 01 00 80 10 94 05 00 00"
        )))
        tracks = read_music_sequence(combine_music_sequences(original, replacement, keep_cues=False))
        self.assertFalse(has_music_events(tracks))
        self.assertEqual(tracks[0].events[0], replacement[0].events[0])
        self.assertEqual(tracks[1].events[0], replacement[0].events[1])
