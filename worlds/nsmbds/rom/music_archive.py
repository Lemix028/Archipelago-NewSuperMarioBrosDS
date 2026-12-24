"""Extend the retail SDAT with randomized stage sequences and smaller BGM banks."""

from __future__ import annotations

import struct
from collections.abc import Set

from .music_sequence import combine_music_sequences, has_music_events, music_programs, read_music_sequence


_SEQUENCE = 0
_BANK = 2
_WAVE_ARCHIVE = 3
_WORLD_MAP_BANK = 25
_WORLD_MAP_WAVE_ARCHIVE = 26


def _align(data: bytearray, alignment: int) -> None:
    data.extend(b"\0" * (-len(data) % alignment))


def _instrument_waves(bank: bytes, program: int) -> tuple[int, ...]:
    """Return offsets of PCM wave numbers in a program's note definitions."""
    kind, offset = struct.unpack_from("<BH", bank, 0x3C + 4 * program)
    if kind == 1:
        return (offset,)
    if kind == 16:
        first, last = struct.unpack_from("<BB", bank, offset)
        definitions = range(offset + 2, offset + 2 + 12 * (last - first + 1), 12)
    elif kind == 17:
        ends = bank[offset:offset + 8]
        count = next((index for index in range(1, 8) if not ends[index]), 8)
        definitions = range(offset + 8, offset + 8 + 12 * count, 12)
    elif kind in (0, 2, 3):
        return ()
    else:
        raise ValueError(f"Unknown world-map instrument type {kind}.")
    return tuple(
        note + 2 for note in definitions if struct.unpack_from("<H", bank, note)[0] == 1
    )


def _compact_world_bank(bank: bytes, waves: bytes, programs: Set[int]) -> tuple[bytes, bytes]:
    if bank[:4] != b"SBNK" or waves[:4] != b"SWAR":
        raise ValueError("Unexpected NSMBDS world-map sample bank.")
    count = struct.unpack_from("<I", bank, 0x38)[0]
    if any(program >= count for program in programs):
        raise ValueError("World-map music uses an unknown instrument.")
    bank_output = bytearray(bank)
    used_notes = set()
    for program in range(count):
        if program in programs:
            used_notes.update(_instrument_waves(bank, program))
        else:
            struct.pack_into("<I", bank_output, 0x3C + 4 * program, 0)

    wave_count = struct.unpack_from("<I", waves, 0x38)[0]
    wave_end = struct.unpack_from("<I", waves, 8)[0]
    wave_offsets = (*struct.unpack_from(f"<{wave_count}I", waves, 0x3C), wave_end)
    samples = sorted({struct.unpack_from("<H", bank, note)[0] for note in used_notes})
    remapped = {sample: index for index, sample in enumerate(samples)}
    for note in used_notes:
        sample, slot = struct.unpack_from("<HH", bank, note)
        if slot != 0:
            raise ValueError("A world-map instrument uses an unexpected sample archive.")
        struct.pack_into("<H", bank_output, note, remapped[sample])

    wave_output = bytearray(waves[:0x3C]) + b"\0" * (4 * len(samples))
    for index, sample in enumerate(samples):
        struct.pack_into("<I", wave_output, 0x3C + 4 * index, len(wave_output))
        wave_output.extend(waves[wave_offsets[sample]:wave_offsets[sample + 1]])
    struct.pack_into("<I", wave_output, 8, len(wave_output))
    struct.pack_into("<I", wave_output, 0x14, len(wave_output) - 0x10)
    struct.pack_into("<I", wave_output, 0x38, len(samples))
    return bytes(bank_output), bytes(wave_output)


class StageMusicArchive:
    def __init__(self, data: bytes, used_sequence_ids: Set[int]) -> None:
        if data[:4] != b"SDAT":
            raise ValueError("NSMBDS sound_data.sdat is missing its archive header.")
        self._data = data
        self._info_start, self._info_size, self._fat_start, _, self._file_start, self._file_size = (
            struct.unpack_from("<6I", data, 0x18)
        )
        self._info = bytearray(data[self._info_start:self._info_start + self._info_size])
        self._file_count = struct.unpack_from("<I", data, self._fat_start + 8)[0]
        self._extra_files: list[bytes] = []
        self._profiles = {}
        self._combinations: dict[tuple[int | None, int], int] = {}
        self._level_banks: dict[int, int] = {}
        self._tables = {category: self._read_table(category) for category in (_SEQUENCE, _BANK, _WAVE_ARCHIVE)}
        self._available_ids = [
            index for index, pointer in enumerate(self._tables[_SEQUENCE][:112])
            if not pointer and index not in used_sequence_ids
        ]

    def _read_table(self, category: int) -> list[int]:
        pointer = struct.unpack_from("<I", self._info, 8 + 4 * category)[0]
        size = struct.unpack_from("<I", self._info, pointer)[0]
        return list(struct.unpack_from(f"<{size}I", self._info, pointer + 4))

    def _file(self, file_id: int) -> bytes:
        start, size = struct.unpack_from("<II", self._data, self._fat_start + 12 + file_id * 16)
        return self._data[start:start + size]

    def _add_record(self, category: int, record: bytes, content: bytes, index: int | None = None) -> int:
        file_id = self._file_count + len(self._extra_files)
        self._extra_files.append(content)
        pointer = len(self._info)
        self._info.extend(struct.pack("<H", file_id) + record[2:])
        _align(self._info, 4)
        entries = self._tables[category]
        if index is None:
            index = len(entries)
            entries.append(pointer)
        else:
            entries[index] = pointer
        return index

    def _profile(self, seq_id: int):
        if seq_id not in self._profiles:
            pointer = self._tables[_SEQUENCE][seq_id]
            record = bytes(self._info[pointer:pointer + 12])
            content = self._file(struct.unpack_from("<H", record)[0])
            tracks = read_music_sequence(content)
            self._profiles[seq_id] = (record, content, tracks, has_music_events(tracks))
        return self._profiles[seq_id]

    def _level_bank(self, seq_id: int, bank_id: int) -> int:
        if bank_id != _WORLD_MAP_BANK:
            return bank_id
        if seq_id not in self._level_banks:
            bank_pointer = self._tables[_BANK][bank_id]
            bank_record = bytes(self._info[bank_pointer:bank_pointer + 12])
            wave_pointer = self._tables[_WAVE_ARCHIVE][_WORLD_MAP_WAVE_ARCHIVE]
            wave_record = bytes(self._info[wave_pointer:wave_pointer + 4])
            if struct.unpack_from("<4H", bank_record, 4) != (_WORLD_MAP_WAVE_ARCHIVE, 0xFFFF, 0xFFFF, 0xFFFF):
                raise ValueError("The NSMBDS world-map bank refers to unexpected sample archives.")
            bank, wave_archive = _compact_world_bank(
                self._file(struct.unpack_from("<H", bank_record)[0]),
                self._file(struct.unpack_from("<H", wave_record)[0]),
                music_programs(self._profile(seq_id)[2]),
            )
            wave_id = self._add_record(_WAVE_ARCHIVE, wave_record, wave_archive)
            record = bank_record[:4] + struct.pack("<H", wave_id) + bank_record[6:]
            self._level_banks[seq_id] = self._add_record(_BANK, record, bank)
        return self._level_banks[seq_id]

    def level_sequence(self, original_id: int, replacement_id: int) -> int:
        if original_id == replacement_id:
            return original_id
        _, _, original, original_has_cues = self._profile(original_id)
        record, content, replacement, replacement_has_cues = self._profile(replacement_id)
        bank_id = struct.unpack_from("<H", record, 4)[0]
        if not original_has_cues and not replacement_has_cues and bank_id != _WORLD_MAP_BANK:
            return replacement_id

        key = (original_id if original_has_cues else None, replacement_id)
        if key not in self._combinations:
            if not self._available_ids:
                raise ValueError("Randomized stage music exhausted the vacant BGM sequence IDs.")
            alias = self._available_ids.pop(0)
            if original_has_cues or replacement_has_cues:
                content = combine_music_sequences(original, replacement, keep_cues=original_has_cues)
            record = record[:4] + struct.pack("<H", self._level_bank(replacement_id, bank_id)) + record[6:]
            self._combinations[key] = self._add_record(_SEQUENCE, record, content, alias)
        return self._combinations[key]

    def save(self) -> bytes:
        if not self._extra_files:
            return self._data
        for category, pointers in self._tables.items():
            struct.pack_into("<I", self._info, 8 + 4 * category, len(self._info))
            self._info.extend(struct.pack(f"<{len(pointers) + 1}I", len(pointers), *pointers))
        struct.pack_into("<I", self._info, 4, len(self._info))

        data = bytearray(self._data[:self._info_start]) + self._info
        fat_start = len(data)
        count = self._file_count + len(self._extra_files)
        fat_size = 12 + count * 16
        data.extend(struct.pack("<4sII", b"FAT ", fat_size, count))
        data.extend(b"\0" * (count * 16))
        file_start = len(data)
        # Preserve the alignment of the archive's existing files.
        data.extend(b"\0" * ((self._file_start - file_start) % 32))
        file_start = len(data)
        delta = file_start - self._file_start
        data.extend(self._data[self._file_start:self._file_start + self._file_size])
        for index in range(self._file_count):
            start, size = struct.unpack_from("<II", self._data, self._fat_start + 12 + index * 16)
            struct.pack_into("<II", data, fat_start + 12 + index * 16, start + delta, size)
        for index, content in enumerate(self._extra_files, self._file_count):
            _align(data, 32)
            struct.pack_into("<II", data, fat_start + 12 + index * 16, len(data), len(content))
            data.extend(content)
        _align(data, 4)
        file_size = len(data) - file_start
        struct.pack_into("<II", data, file_start + 4, file_size, count)
        struct.pack_into("<I", data, 8, len(data))
        struct.pack_into("<6I", data, 0x18, self._info_start, len(self._info), fat_start, fat_size,
                         file_start, file_size)
        return bytes(data)
