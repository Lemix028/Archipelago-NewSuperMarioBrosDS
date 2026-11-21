"""Seed-specific native single-player minigame gates and result capture."""

from __future__ import annotations

import json
import struct

from ..data.minigames import (
    MINIGAME_CONTROL,
    MINIGAME_MAGIC,
    control_size,
    enabled_mask,
    protocol_version,
    requires_minigame_passes,
    seed_fingerprint,
)
from ..data.patch_protocol import PATCH_MARKER_ROM_OFFSET
from .level_randomization import _overlay_entry_offset, decompress_code_overlay
from .minigame_hook import GAMEPLAY_ADDRESS, GAMEPLAY_CODE, MENU_ADDRESS, MENU_CODE


def _branch(source: int, target: int) -> bytes:
    delta = target - source - 8
    if delta % 4 or not -(1 << 25) <= delta < (1 << 25):
        raise ValueError("Minigame hook branch is out of range.")
    return struct.pack("<I", 0xEA000000 | ((delta >> 2) & 0xFFFFFF))


def patch_minigames(rom: bytes, payload: dict) -> bytes:
    options = payload.get("options", payload)
    mask = enabled_mask(options)
    if not mask:
        return rom
    protocol = protocol_version(options)
    size_control = control_size(options)
    if protocol == 1:
        from . import minigame_hook_v1

        gameplay, menu = minigame_hook_v1.GAMEPLAY_CODE, minigame_hook_v1.MENU_CODE
    else:
        gameplay, menu = GAMEPLAY_CODE, MENU_CODE
    patched = bytearray(rom)
    arm9_offset, _, arm9_address = struct.unpack_from("<III", rom, 0x20)
    if arm9_address != 0x02000000:
        raise ValueError("Unsupported Minigame ARM9 address.")
    control_offset = arm9_offset + MINIGAME_CONTROL
    if len(rom[control_offset : control_offset + size_control]) != size_control or any(
        rom[control_offset : control_offset + size_control]
    ):
        raise ValueError("Minigame control block overlaps existing ARM9 code.")
    control = bytearray(size_control)
    control[:4] = MINIGAME_MAGIC
    passes_required = protocol == 1 or requires_minigame_passes(options)
    struct.pack_into("<III", control, 4, protocol, mask, 0 if passes_required else mask)
    control[112:128] = seed_fingerprint(
        str(payload["seed_name"]), int(payload["player"]), passes_required=passes_required
    )
    patched[control_offset : control_offset + len(control)] = control
    fat_offset, fat_size = struct.unpack_from("<II", rom, 0x48)
    if fat_size % 8 or fat_offset + fat_size > len(rom):
        raise ValueError("Invalid Minigame FAT.")
    for overlay_id, address, code, hooks in (
        (
            128,
            GAMEPLAY_ADDRESS,
            gameplay,
            (
                (0x020B949C, bytes.fromhex("10402de9"), 0),
                (0x020B92CC, bytes.fromhex("70402de9"), 0x100),
                (0x020B914C, bytes.fromhex("30402de9"), 0x200),
                (0x020BB3F4, bytes.fromhex("004080e5"), 0x300),
                *(((0x020B93D8, bytes.fromhex("10402de9"), 0xC00),) if protocol == 2 else ()),
            ),
        ),
        (
            130,
            MENU_ADDRESS,
            menu,
            (
                (0x02133C34, bytes.fromhex("ecc3fbfa"), 0),
                (0x0213403C, bytes.fromhex("0a91fbfa"), 0x200),
                (0x021333E0, bytes.fromhex("f0402de9"), 0x400),
            ),
        ),
    ):
        entry = _overlay_entry_offset(rom, overlay_id)
        ram, size, bss = struct.unpack_from("<III", rom, entry + 4)
        if ram + size + bss != address:
            raise ValueError(f"Unsupported Minigame overlay {overlay_id} layout.")
        file_id = struct.unpack_from("<I", rom, entry + 24)[0]
        if file_id * 8 + 8 > fat_size:
            raise ValueError("Invalid Minigame overlay file ID.")
        fat_entry = fat_offset + file_id * 8
        start, end = struct.unpack_from("<II", rom, fat_entry)
        if not 0 <= start < end <= len(rom):
            raise ValueError("Invalid Minigame overlay allocation.")
        data = bytearray(decompress_code_overlay(rom[start:end]))
        if len(data) != size:
            raise ValueError("Minigame overlay decompressed size mismatch.")
        for site, original, offset in hooks:
            pos = site - ram
            if data[pos : pos + 4] != original:
                raise ValueError(f"Minigame hook signature mismatch at {site:#x}: {data[pos : pos + 4].hex()}")
            # Native call sites retain LR. The draw-entry hook instead replays
            # its displaced prologue and branches into the original function.
            branch = _branch(site, address + offset)
            if site in (0x02133C34, 0x0213403C):
                branch = struct.pack("<I", struct.unpack("<I", branch)[0] | 0x01000000)
            data[pos : pos + 4] = branch
        data.extend(bytes(bss))
        data.extend(code)
        file_end = max(
            struct.unpack_from("<I", patched, pos + 4)[0] for pos in range(fat_offset, fat_offset + fat_size, 8)
        )
        new_start = (file_end + 3) & ~3
        new_end = new_start + len(data)
        if new_end > PATCH_MARKER_ROM_OFFSET:
            raise ValueError("Minigame overlays do not fit before the patch marker.")
        patched[new_start:new_end] = data
        struct.pack_into("<II", patched, fat_entry, new_start, new_end)
        struct.pack_into("<II", patched, entry + 8, len(data), 0)
        struct.pack_into("<I", patched, entry + 28, 0)
    return bytes(patched)


def patch_minigames_from_json(rom: bytes, config_data: bytes) -> bytes:
    return patch_minigames(rom, json.loads(config_data.decode("utf-8")))
