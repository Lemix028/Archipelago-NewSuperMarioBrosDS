"""Archipelago patch-file support and ROM modification package for NSMBDS USA A2DE."""

from __future__ import annotations

import hashlib
import importlib.resources
import json
import struct
from pathlib import Path
from typing import TYPE_CHECKING

from worlds.Files import APPatchExtension, APProcedurePatch, APTokenMixin, APTokenTypes

from ..data.level_randomization import LEVEL_RANDOMIZATION_VERSION, level_mapping_digest
from ..data.music import MUSIC_MAPPING_VERSION
from ..data.minigames import MINIGAME_PROTOCOL_VERSION
from ..data.patch_protocol import PATCH_MARKER, PATCH_MARKER_ROM_OFFSET, PATCH_PROTOCOL_VERSION
from ..version import APWORLD_VERSION, DISPLAY_VERSION, RELEASE_CHANNEL
from .level_randomization import patch_level_randomization_from_json
from .music import patch_music_randomization_from_json
from .minigames import patch_minigames_from_json
from .palette import patch_player_palettes_from_json
from .secondary_screen import patch_secondary_screen_backgrounds_from_json
from .star_coin_gates import patch_star_coin_gates_from_json
from .title_logo import patch_title_logo

if TYPE_CHECKING:
    from .. import NSMBDSWorld


BASE_ROM_MD5 = "a2ddba012e5c3c2096d0be57cc273be5"
BASE_ROM_SHA256 = "9F67FEF1B4C73E966767F6153431ADA3751DC1B0DA2C70F386C14A5E3017F354"
BASE_ROM_SIZE = 33_554_432
BASE_GAME_CODE = b"A2DE"
BASE_ROM_GAME_CODE = BASE_GAME_CODE


def _settings():
    from settings import get_settings
    from ..settings import ensure_nsmbds_settings

    host = get_settings()
    ensure_nsmbds_settings(host)
    return host


def _base_rom_setting_path() -> Path | None:
    """Resolve the optional saved base-ROM path without requiring it to exist."""
    try:
        value = _settings().nsmbds_options.base_rom
    except (AttributeError, OSError):
        return None
    if value is None or str(value) in {"", "None"}:
        return None
    resolved = value.resolve() if hasattr(value, "resolve") else str(value)
    return Path(resolved).expanduser().resolve()


def _remember_base_rom_path(path: Path) -> None:
    settings = _settings()
    options = settings.nsmbds_options
    current = getattr(options, "base_rom", None)
    if current is not None and str(current) not in {"", "None"}:
        resolved = current.resolve() if hasattr(current, "resolve") else str(current)
        if Path(resolved).expanduser().resolve() == path.resolve():
            return
    value_type = type(current) if current is not None else getattr(type(options), "BaseRom", str)
    options.base_rom = value_type(str(path))
    settings.save()


def _select_base_rom_path(*, force_browse: bool = False) -> Path:
    """Use the saved clean ROM when present, otherwise ask the user to select it."""
    from Utils import open_filename

    saved_path = _base_rom_setting_path()
    if not force_browse and saved_path and saved_path.is_file():
        return saved_path

    chosen = open_filename(
        "Select New Super Mario Bros. DS (USA) Base ROM",
        [("Nintendo DS ROM", ["*.nds"]), ("All Files", ["*.*"])],
        str(saved_path or ""),
    )
    if not chosen:
        raise FileNotFoundError(
            "No NSMBDS ROM file was selected. Please select a clean USA copy of New Super Mario Bros. DS."
        )
    rom_path = Path(chosen).expanduser().resolve()
    if not rom_path.is_file():
        raise FileNotFoundError(f"The selected NSMBDS ROM is not a file: {rom_path}")
    return rom_path


def _validate_base_rom(path: Path) -> bytes:
    """Load and validate the exact clean ROM revision supported by this patch format."""
    if not path.is_file():
        raise FileNotFoundError(f"The selected NSMBDS ROM is not a file: {path}")
    rom_data = path.read_bytes()
    if len(rom_data) != BASE_ROM_SIZE:
        raise ValueError(
            f"Unsupported NSMBDS ROM size {len(rom_data)}; expected {BASE_ROM_SIZE}."
        )
    if rom_data[0x0C:0x10] != BASE_GAME_CODE:
        raise ValueError(
            f"Unsupported NSMBDS game code {rom_data[0x0C:0x10]!r}; expected {BASE_GAME_CODE!r}."
        )
    actual_md5 = hashlib.md5(rom_data, usedforsecurity=False).hexdigest()
    if actual_md5 != BASE_ROM_MD5:
        raise ValueError(
            "The selected NSMBDS ROM does not match the required clean USA A2DE base ROM "
            f"(expected MD5 {BASE_ROM_MD5}, got {actual_md5})."
        )
    marker_region = rom_data[PATCH_MARKER_ROM_OFFSET:PATCH_MARKER_ROM_OFFSET + len(PATCH_MARKER)]
    if marker_region != b"\xFF" * len(PATCH_MARKER):
        raise ValueError("The validated ROM does not have the expected padding reserved for the patch marker.")
    return rom_data


def _read_validated_base_rom() -> bytes:
    """Load a saved clean ROM or keep prompting until a newly selected ROM validates."""
    from Utils import messagebox

    rom_path = _select_base_rom_path()
    while True:
        try:
            rom_data = _validate_base_rom(rom_path)
        except (OSError, ValueError) as exc:
            messagebox(
                "Invalid NSMBDS Base ROM",
                f"{exc}\n\nPlease select a clean New Super Mario Bros. DS USA ROM.",
                error=True,
            )
            rom_path = _select_base_rom_path(force_browse=True)
            continue
        _remember_base_rom_path(rom_path)
        return rom_data


class NSMBDSPatchExtension(APPatchExtension):
    """Apply NSMBDS-specific steps used by the procedure patch."""

    game = "New Super Mario Bros. DS"
    patch_file_ending = ".apnsmbds"
    result_file_ending = ".nds"

    @staticmethod
    def apply_title_logo(caller: APProcedurePatch, rom: bytes) -> bytes:
        """Replace the small copyright graphic with the Archipelago footer."""
        return patch_title_logo(rom)

    @staticmethod
    def apply_minigames(caller: APProcedurePatch, rom: bytes, config_file: str) -> bytes:
        return patch_minigames_from_json(rom, caller.get_file(config_file))

    @staticmethod
    def apply_star_coin_gates(caller: APProcedurePatch, rom: bytes, config_file: str) -> bytes:
        return patch_star_coin_gates_from_json(rom, caller.get_file(config_file))

    @staticmethod
    def apply_level_randomization(
        caller: APProcedurePatch,
        rom: bytes,
        config_file: str,
    ) -> bytes:
        """Replace world-map node course IDs using the serialized seed mapping."""
        return patch_level_randomization_from_json(rom, caller.get_file(config_file))

    @staticmethod
    def apply_player_palettes(caller: APProcedurePatch, rom: bytes, config_file: str) -> bytes:
        """Apply deterministic in-level Mario and Luigi palette selections."""
        return patch_player_palettes_from_json(rom, caller.get_file(config_file))

    @staticmethod
    def apply_music_randomization(caller: APProcedurePatch, rom: bytes, config_file: str) -> bytes:
        """Apply seed-stable level and world-map sequence assignments."""
        return patch_music_randomization_from_json(rom, caller.get_file(config_file))

    @staticmethod
    def apply_secondary_screen_backgrounds(
        caller: APProcedurePatch,
        rom: bytes,
        config_file: str,
    ) -> bytes:
        """Apply the deterministic in-level lower-screen wallpaper shuffle."""
        return patch_secondary_screen_backgrounds_from_json(rom, caller.get_file(config_file))

    @staticmethod
    def verify_native_patch_marker(caller: APProcedurePatch, rom: bytes) -> bytes:
        """Catch later asset patches consuming the reserved ROM-tail marker."""
        fat_offset, fat_size = struct.unpack_from("<II", rom, 0x48)
        if fat_size % 8 or fat_offset + fat_size > len(rom):
            raise ValueError("Seed ROM has an invalid NitroFS allocation table.")
        if any(
            struct.unpack_from("<II", rom, entry)[1] > PATCH_MARKER_ROM_OFFSET
            for entry in range(fat_offset, fat_offset + fat_size, 8)
        ):
            raise ValueError("Seed ROM assets overlap the reserved patch-marker tail.")
        if rom[PATCH_MARKER_ROM_OFFSET:PATCH_MARKER_ROM_OFFSET + len(PATCH_MARKER)] != PATCH_MARKER:
            raise ValueError("Seed ROM has no valid native-block patch marker or an asset overwrote it.")
        return rom


class NSMBDSProcedurePatch(APProcedurePatch, APTokenMixin):
    """Create a per-player patch."""

    hash = BASE_ROM_MD5
    game = "New Super Mario Bros. DS"
    patch_file_ending = ".apnsmbds"
    result_file_ending = ".nds"
    procedure = [
        ("apply_bsdiff4", ["native_hooks.bsdiff4"]),
        ("apply_tokens", ["token_data.bin"]),
        ("apply_minigames", ["nsmbds_patch_config.json"]),
        ("apply_star_coin_gates", ["nsmbds_patch_config.json"]),
        ("apply_level_randomization", ["nsmbds_patch_config.json"]),
        ("apply_music_randomization", ["nsmbds_patch_config.json"]),
        ("apply_secondary_screen_backgrounds", ["nsmbds_patch_config.json"]),
        ("apply_player_palettes", ["nsmbds_patch_config.json"]),
        ("apply_title_logo", []),
        ("verify_native_patch_marker", []),
    ]

    @classmethod
    def get_source_data(cls) -> bytes:
        """Prompt for and return the verified clean base ROM for this patch operation."""
        return _read_validated_base_rom()


def write_patch_payload(world: "NSMBDSWorld", patch: NSMBDSProcedurePatch) -> None:
    """Store seed metadata, native markers, and configuration payload."""
    options = {
        "minigames": bool(world.options.minigames.value),
        "minigame_passes": bool(world.options.minigame_passes.value),
        "minigame_selection": sorted(world.options.minigame_selection.value),
        "minigame_checks": sorted(world.options.minigame_checks.value),
        "minigame_protocol_version": MINIGAME_PROTOCOL_VERSION,
        "minigame_item_placement": world.options.minigame_item_placement.value,
        "goal": world.options.goal.value,
        "level_randomization": world.options.level_randomization.value,
        "star_coin_checks": True,
        "red_coin_checks": bool(world.options.red_coin_checks.value),
        "one_up_block_checks": bool(world.options.one_up_block_checks.value),
        "one_up_block_item_placement": world.options.one_up_block_item_placement.value,
        "blocksanity": bool(world.options.blocksanity.value),
        "blocksanity_item_placement": world.options.blocksanity_item_placement.value,
        "world_6_2_bonus_area": world.options.world_6_2_bonus_area.value,
        "secret_exit_shortcut_logic": bool(world.options.secret_exit_shortcut_logic.value),
        "secret_exit_world_unlock_logic": bool(world.options.secret_exit_world_unlock_logic.value),
        "cannon_route_logic": bool(world.options.cannon_route_logic.value),
        "advanced_location_item_placement": world.options.advanced_location_item_placement.value,
        "required_star_coins": world.options.required_star_coins.value,
        "trap_percentage": world.options.trap_percentage.value,
        "filler_items": sorted(world.options.filler_items.value),
        "traps": sorted(world.options.traps.value),
        "mario_palette": world.options.mario_palette.value,
        "luigi_palette": world.options.luigi_palette.value,
        "secondary_screen_background": world.options.secondary_screen_background.value,
        "music_randomization": world.options.music_randomization.value,
        "tower_castle_keys": bool(world.options.tower_castle_keys.value),
        "license_mini_mushroom": bool(world.options.license_mini_mushroom.value),
        "license_blue_shell": bool(world.options.license_blue_shell.value),
        "license_mega_mushroom": bool(world.options.license_mega_mushroom.value),
        "license_mushroom": bool(world.options.license_mushroom.value),
        "license_fire_flower": bool(world.options.license_fire_flower.value),
        "license_touchscreen_pocket": bool(world.options.license_touchscreen_pocket.value),
        "star_coin_gate_mode": world.options.star_coin_gate_mode.value,
        "star_coin_gate_gap": world.options.star_coin_gate_gap.value,
        "star_coin_tracking": world.options.star_coin_tracking.value,
        "death_link": bool(world.options.death_link.value),
        "death_link_amnesty": world.options.death_link_amnesty.value,
        "death_link_grace_percentage": world.options.death_link_grace_percentage.value,
        "death_link_cooldown_seconds": world.options.death_link_cooldown_seconds.value,
        "death_link_effect": world.options.death_link_effect.value,
        "death_link_random_effects": sorted(world.options.death_link_random_effects.value),
        "death_link_triggers_on_insured_death": bool(
            world.options.death_link_triggers_on_insured_death.value
        ),
    }
    payload = {
        "protocol_version": PATCH_PROTOCOL_VERSION,
        "apworld_version": APWORLD_VERSION,
        "release_channel": RELEASE_CHANNEL,
        "display_version": DISPLAY_VERSION,
        "base_rom_sha256": BASE_ROM_SHA256,
        "player": world.player,
        "player_name": world.multiworld.player_name[world.player],
        "seed_name": world.multiworld.seed_name,
        "level_randomization": world.options.level_randomization.value,
        "level_randomization_version": LEVEL_RANDOMIZATION_VERSION,
        "level_mapping": dict(world.level_mapping),
        "level_mapping_digest": level_mapping_digest(world.level_mapping),
        "music_mapping_version": MUSIC_MAPPING_VERSION,
        "level_music_mapping": dict(world.level_music_mapping),
        "world_map_music_mapping": dict(world.world_map_music_mapping),
        "options": options,
    }
    patch.write_token(APTokenTypes.WRITE, PATCH_MARKER_ROM_OFFSET, PATCH_MARKER)
    native_patch = (
        importlib.resources.files(__package__)
        .joinpath("native_hooks.bsdiff4")
        .read_bytes()
    )
    if not native_patch.startswith(b"BSDIFF40"):
        raise ValueError("Packaged native hook delta is missing or invalid.")
    patch.write_file("native_hooks.bsdiff4", native_patch)
    patch.write_file("nsmbds_patch_config.json", json.dumps(payload, sort_keys=True).encode("utf-8"))
    patch.write_file("token_data.bin", patch.get_token_binary())


__all__ = [
    "BASE_GAME_CODE",
    "BASE_ROM_MD5",
    "BASE_ROM_SHA256",
    "BASE_ROM_SIZE",
    "NSMBDSPatchExtension",
    "NSMBDSProcedurePatch",
    "PATCH_MARKER",
    "PATCH_MARKER_ROM_OFFSET",
    "PATCH_PROTOCOL_VERSION",
    "write_patch_payload",
]
