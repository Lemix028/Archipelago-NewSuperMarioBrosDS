"""Stable single-player catalog, task profiles and native protocol (USA/A2DE).

The native control block stores bests and totals. Totals are at
128..199, an attempt allocator at 200, active run/visit IDs at 204/212,
claimed run at 208, and the last claimed card visit/win ordinal at 216/220.
88 is the live visit's win count; 92 preserves its claimed win count.
104..111 identifies the server save session owning the RAM counters.
The client restores totals and claims, never the active IDs in a savestate.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from random import Random
from typing import Any

MINIGAME_PROTOCOL_VERSION = 2
MINIGAME_MAGIC = b"APMG"
MINIGAME_CONTROL = 0x00000EC0
MINIGAME_CONTROL_SIZE = 224
MAX_COLLECTION_RESULT = 1_000_000_000
CHECK_TYPES = ("entry", "performance", "collection")
CHECK_LABELS = ("Entry", "Performance", "Collection")
MINIGAME_LOCATION_OFFSET = 0x20000
MINIGAME_ITEM_OFFSET = 0x90
MINIGAME_CATEGORIES = ("Action", "Puzzle", "Table", "Variety")
MAX_MINIGAME_RESULT = 1_000_000
DIFFICULTIES = ("easy", "normal", "hard")
DIFFICULTY_MODES = (*DIFFICULTIES, "randomized")
COLLECTION_LENGTHS = ("short", "normal", "long")


@dataclass(frozen=True)
class Minigame:
    key: str
    name: str
    category: str
    metric: str
    entry_target: int
    performance_targets: Mapping[str, int] = field(hash=False)
    collection_targets: Mapping[str, int] = field(hash=False)
    scene_id: int = 0
    timed: bool = False
    table: bool = False

    @property
    def item_name(self) -> str:
        return f"{self.name} Minigame Pass"

    @property
    def region_name(self) -> str:
        return f"Minigame - {self.name}"

    def location_name(self, check: str) -> str:
        label = CHECK_LABELS[CHECK_TYPES.index(check)]
        return f"Minigame - {self.name} - {label}"

    @property
    def menu_position(self) -> int:
        """One-based icon position within the retail single-player category."""
        games = [MINIGAMES[index] for index in SAVE_INDEX_TO_GAME if MINIGAMES[index].category == self.category]
        return games.index(self) + 1

    @property
    def menu_size(self) -> int:
        return sum(game.category == self.category for game in MINIGAMES)

    @property
    def menu_hint(self) -> str:
        positions = ("top left", "top middle", "top right", "bottom left", "bottom middle")
        return f"{self.category} / {positions[self.menu_position - 1]}"


# Keep the catalog order stable for ROM indices and AP IDs. New seeds store
# their task targets in slot data. Race times are measured in 60 Hz frames.
MINIGAMES = (
    Minigame(
        key="lakitu_launch",
        name="Lakitu Launch",
        category="Action",
        metric="Star Points",
        entry_target=8,
        performance_targets={"easy": 10, "normal": 15, "hard": 23},
        collection_targets={"short": 40, "normal": 80, "long": 120},
        scene_id=0x157,
    ),
    Minigame(
        key="wanted",
        name="Wanted!",
        category="Puzzle",
        metric="characters found",
        entry_target=5,
        performance_targets={"easy": 10, "normal": 15, "hard": 30},
        collection_targets={"short": 25, "normal": 40, "long": 80},
        scene_id=0x155,
    ),
    Minigame(
        key="memory_match",
        name="Memory Match",
        category="Table",
        metric="tables cleared in one visit",
        entry_target=1,
        performance_targets={"easy": 2, "normal": 3, "hard": 5},
        collection_targets={"short": 4, "normal": 6, "long": 10},
        scene_id=0x154,
        table=True,
    ),
    Minigame(
        key="trampoline_time",
        name="Trampoline Time",
        category="Variety",
        metric="Marios rescued",
        entry_target=3,
        performance_targets={"easy": 6, "normal": 12, "hard": 20},
        collection_targets={"short": 25, "normal": 60, "long": 120},
        scene_id=0x160,
    ),
    Minigame(
        key="snowball_slalom",
        name="Snowball Slalom",
        category="Action",
        metric="finish time (60 Hz frames)",
        entry_target=MAX_MINIGAME_RESULT,
        performance_targets={"easy": 1170, "normal": 1080, "hard": 990},
        collection_targets={"short": 2, "normal": 3, "long": 4},
        scene_id=0x15B,
        timed=True,
    ),
    Minigame(
        key="danger_bob_omb",
        name="Danger, Bob-omb! Danger!",
        category="Action",
        metric="survival points",
        entry_target=1500,
        performance_targets={"easy": 2250, "normal": 3250, "hard": 4250},
        collection_targets={"short": 10000, "normal": 17500, "long": 30000},
        scene_id=0x165,
    ),
    Minigame(
        key="whack_a_monty",
        name="Whack-a-Monty",
        category="Action",
        metric="Monty points",
        entry_target=30,
        performance_targets={"easy": 40, "normal": 60, "hard": 75},
        collection_targets={"short": 150, "normal": 250, "long": 400},
        scene_id=0x164,
    ),
    Minigame(
        key="balloon_racing",
        name="Balloon Racing",
        category="Action",
        metric="finish time (60 Hz frames)",
        entry_target=MAX_MINIGAME_RESULT,
        performance_targets={"easy": 840, "normal": 660, "hard": 570},
        collection_targets={"short": 3, "normal": 6, "long": 10},
        scene_id=0x163,
        timed=True,
    ),
    Minigame(
        key="which_wiggler",
        name="Which Wiggler?",
        category="Puzzle",
        metric="patterns matched",
        entry_target=2,
        performance_targets={"easy": 4, "normal": 7, "hard": 12},
        collection_targets={"short": 15, "normal": 25, "long": 50},
        scene_id=0x161,
    ),
    Minigame(
        key="hide_and_boo_seek",
        name="Hide and Boo Seek",
        category="Puzzle",
        metric="rounds cleared",
        entry_target=2,
        performance_targets={"easy": 4, "normal": 7, "hard": 10},
        collection_targets={"short": 12, "normal": 18, "long": 30},
        scene_id=0x162,
    ),
    Minigame(
        key="puzzle_panel",
        name="Puzzle Panel",
        category="Puzzle",
        metric="puzzles solved",
        entry_target=2,
        performance_targets={"easy": 4, "normal": 8, "hard": 12},
        collection_targets={"short": 8, "normal": 15, "long": 25},
        scene_id=0x15E,
    ),
    Minigame(
        key="coincentration",
        name="Coincentration",
        category="Puzzle",
        metric="coins uncovered",
        entry_target=4,
        performance_targets={"easy": 8, "normal": 12, "hard": 22},
        collection_targets={"short": 25, "normal": 60, "long": 120},
        scene_id=0x15C,
    ),
    Minigame(
        key="picture_poker",
        name="Picture Poker",
        category="Table",
        metric="hands won in one visit",
        entry_target=1,
        performance_targets={"easy": 2, "normal": 4, "hard": 6},
        collection_targets={"short": 4, "normal": 8, "long": 12},
        scene_id=0x15D,
        table=True,
    ),
    Minigame(
        key="pair_a_gone",
        name="Pair-a-Gone",
        category="Table",
        metric="tables cleared in one visit",
        entry_target=1,
        performance_targets={"easy": 1, "normal": 2, "hard": 3},
        collection_targets={"short": 3, "normal": 5, "long": 8},
        scene_id=0x15F,
        table=True,
    ),
    Minigame(
        key="marios_slides",
        name="Mario's Slides",
        category="Variety",
        metric="Stars collected",
        entry_target=2,
        performance_targets={"easy": 4, "normal": 7, "hard": 10},
        collection_targets={"short": 15, "normal": 30, "long": 50},
        scene_id=0x159,
    ),
    Minigame(
        key="sort_or_splode",
        name="Sort or 'Splode",
        category="Variety",
        metric="Bob-ombs sorted",
        entry_target=10,
        performance_targets={"easy": 22, "normal": 35, "hard": 50},
        collection_targets={"short": 60, "normal": 100, "long": 250},
        scene_id=0x158,
    ),
    Minigame(
        key="bounce_and_trounce",
        name="Bounce and Trounce",
        category="Variety",
        metric="Fly Guys defeated",
        entry_target=10,
        performance_targets={"easy": 15, "normal": 25, "hard": 45},
        collection_targets={"short": 45, "normal": 80, "long": 120},
        scene_id=0x15A,
    ),
    Minigame(
        key="bob_omb_squad",
        name="Bob-omb Squad",
        category="Variety",
        metric="points",
        entry_target=1000,
        performance_targets={"easy": 10000, "normal": 20000, "hard": 28000},
        collection_targets={"short": 70000, "normal": 120000, "long": 250000},
        scene_id=0x156,
    ),
)
SAVE_INDEX_TO_GAME = (4, 0, 5, 6, 7, 1, 8, 9, 10, 11, 2, 12, 13, 14, 15, 16, 17, 3)
MINIGAME_KEYS = frozenset(game.key for game in MINIGAMES)
MINIGAME_LOCATION_NAMES = frozenset(
    game.location_name(check) for game in MINIGAMES for check in CHECK_TYPES
)


@dataclass(frozen=True)
class MinigameGuide:
    recognition: str
    instructions: str
    tip: str
    controls: str = "Stylus"


MINIGAME_GUIDES = {
    "lakitu_launch": MinigameGuide(
        "Slingshot, Spinies and flying shells",
        "Launch Spinies into the moving shells to score Star Points.",
        "A short pull is easier to aim. Single-run goals use your best score.",
    ),
    "wanted": MinigameGuide(
        "Find the wanted face in a crowd",
        "Tap the character shown on the wanted poster among the crowd.",
        "The counter updates when the next round begins.",
    ),
    "memory_match": MinigameGuide(
        "Luigi's face-down pairs of cards",
        "Find matching pairs and clear the entire table.",
        "Only cleared tables count. Keep retrying without leaving the game to build up wins.",
    ),
    "trampoline_time": MinigameGuide(
        "Draw trampolines for falling Marios",
        "Draw trampoline lines to guide the falling Marios to safety.",
        "Start with short lines. The score counts rescued Marios.",
    ),
    "snowball_slalom": MinigameGuide(
        "Roll a snowball through an icy course",
        "Roll the snowball to the finish as quickly as possible.",
        "Lower is better. A timeout or an unfinished run does not count.",
    ),
    "danger_bob_omb": MinigameGuide(
        "Guide a Bob-omb past Bowser's fireballs",
        "Drag the Bob-omb away from incoming fireballs and Bowser's flame breath.",
        "Keep moving to survive. The best survival score reached in a run is kept.",
    ),
    "whack_a_monty": MinigameGuide(
        "Monty Moles popping out of holes",
        "Tap the Monty Moles as they pop up to build your score.",
        "Avoid tapping Luigi: that costs points. Your run peak is kept if your score later drops.",
    ),
    "balloon_racing": MinigameGuide(
        "Blow Yoshi's balloons to the finish",
        "Use the DS microphone to lift Yoshi to the finish.",
        "Configure BizHawk's microphone input first. Only completed races count; lower is better.",
        "Microphone",
    ),
    "which_wiggler": MinigameGuide(
        "Match the pattern on a Wiggler",
        "Choose the Wiggler whose pattern matches the example.",
        "Compare the whole pattern before tapping. Each solved round advances the counter.",
    ),
    "hide_and_boo_seek": MinigameGuide(
        "Rub the screen to reveal hidden Boos",
        "Reveal the hidden Boos and find them all to clear the round.",
        "The score counts cleared rounds, not individual Boos.",
    ),
    "puzzle_panel": MinigameGuide(
        "Flip panels to match a picture",
        "Tap panels to flip the surrounding panels until they match the target picture.",
        "One completely solved puzzle counts as one round.",
    ),
    "coincentration": MinigameGuide(
        "Remember which blocks hide coins",
        "Watch the coins fall, then uncover the blocks where they landed.",
        "The target is uncovered coins in one run, not the Story coin counter.",
    ),
    "picture_poker": MinigameGuide(
        "Play a picture-card hand against Luigi",
        "Keep or exchange cards to beat Luigi's hand.",
        "Only winning hands count; ties, refunds and old coins do not. Retry in the same visit.",
    ),
    "pair_a_gone": MinigameGuide(
        "Remove matching cards from a table",
        "Find removable pairs and clear all cards from the table.",
        "A cleared table counts as one win. Stay in the game to accumulate the next win.",
    ),
    "marios_slides": MinigameGuide(
        "Draw paths down slides to a Star",
        "Draw lines to guide Mario down the slides to the Star.",
        "The score counts collected Stars.",
    ),
    "sort_or_splode": MinigameGuide(
        "Sort red and black Bob-ombs",
        "Move each Bob-omb to the carpet of the matching color.",
        "Keep a steady rhythm. Each correctly sorted Bob-omb adds to the run score.",
    ),
    "bounce_and_trounce": MinigameGuide(
        "Bounce Mario onto flying Fly Guys",
        "Guide Mario's bounces to stomp on the Fly Guys.",
        "Each defeated Fly Guy advances the score during the current run.",
    ),
    "bob_omb_squad": MinigameGuide(
        "Slingshot defence against parachuting Bob-ombs",
        "Shoot the falling Bob-ombs before they reach your flowers.",
        "Single-run goals use the highest points score reached.",
    ),
}


def locked_message(game: Minigame) -> str:
    """Preserve the chosen ROM wording and fit long Pass names in its text box."""
    import textwrap

    item_lines = textwrap.wrap(game.item_name, width=28, break_long_words=False, break_on_hyphens=False)
    return "\n".join(("MINIGAME LOCKED", "Requires AP item", *item_lines))


def selected_minigames(options: Any) -> tuple[Minigame, ...]:
    if isinstance(options, Mapping):
        enabled = options.get("minigames", False)
        selection = options.get("minigame_selection", MINIGAME_KEYS)
    else:
        enabled = getattr(options, "minigames", False)
        selection = getattr(options, "minigame_selection", MINIGAME_KEYS)
    enabled = getattr(enabled, "value", enabled)
    selection = getattr(selection, "value", selection)
    if not enabled:
        return ()
    if not isinstance(selection, (list, tuple, set, frozenset)) or not set(selection) <= MINIGAME_KEYS:
        raise ValueError("Invalid NSMBDS minigame selection.")
    return tuple(game for game in MINIGAMES if game.key in selection)


def enabled_mask(options: Any) -> int:
    selected = {game.key for game in selected_minigames(options)}
    return sum(1 << index for index, game in enumerate(MINIGAMES) if game.key in selected)


def seed_fingerprint(seed_name: str, player: int, *, passes_required: bool = True) -> bytes:
    domain = "nsmbds-minigames-v1" if passes_required else "nsmbds-minigames-open"
    return hashlib.sha256(f"{domain}\0{seed_name}\0{player}".encode()).digest()[:16]


def _option(options: Any, name: str, default: Any = None) -> Any:
    value = options.get(name, default) if isinstance(options, Mapping) else getattr(options, name, default)
    return getattr(value, "value", value)


def requires_minigame_passes(options: Any) -> bool:
    return bool(_option(options, "minigame_passes", True))


def validate_minigame_protocol(options: Any) -> None:
    version = _option(options, "minigame_protocol_version")
    if version is None and _option(options, "minigame_checks") is not None:
        version = MINIGAME_PROTOCOL_VERSION
    if type(version) is not int or version != MINIGAME_PROTOCOL_VERSION:
        raise ValueError("Unsupported Minigame protocol. Generate a new seed with the current APWorld.")


def selected_checks(options: Any) -> tuple[str, ...]:
    checks = _option(options, "minigame_checks", CHECK_TYPES)
    if not isinstance(checks, (list, tuple, set, frozenset)) or not set(checks) <= set(CHECK_TYPES):
        raise ValueError("Minigame Checks must contain only entry, performance and/or collection.")
    if not checks:
        raise ValueError("Select at least one Minigame Check (entry, performance, collection), or disable Minigames.")
    return tuple(key for key in CHECK_TYPES if key in checks)


def _profile(options: Any, option: str, profiles: tuple[str, ...], default: str) -> str:
    value = _option(options, option, default)
    if type(value) is int and 0 <= value < len(profiles):
        value = profiles[value]
    if not isinstance(value, str) or value not in profiles:
        raise ValueError(f"{option} must be one of: {', '.join(profiles)}.")
    return value


def _difficulty_settings(options: Any) -> tuple[str, tuple[str, ...], Mapping[str, str]]:
    difficulty = _profile(options, "minigame_difficulty", DIFFICULTY_MODES, "normal")
    raw_pool = _option(options, "minigame_difficulty_pool", DIFFICULTIES)
    if (
        not isinstance(raw_pool, (list, tuple, set, frozenset))
        or any(not isinstance(value, str) or value not in DIFFICULTIES for value in raw_pool)
    ):
        raise ValueError("Minigame Difficulty Pool must contain only easy, normal and/or hard.")
    pool = tuple(value for value in DIFFICULTIES if value in raw_pool)
    if difficulty == "randomized" and not pool:
        raise ValueError("Select at least one difficulty in Minigame Difficulty Pool for randomized mode.")
    overrides = _option(options, "minigame_difficulty_overrides", {})
    if not isinstance(overrides, Mapping) or not set(overrides) <= MINIGAME_KEYS:
        raise ValueError("Minigame Difficulty Overrides contains an unknown game key.")
    if any(not isinstance(v, str) or v not in DIFFICULTIES for v in overrides.values()):
        raise ValueError("Minigame Difficulty Overrides values must be easy, normal or hard.")
    return difficulty, pool, overrides


def generate_minigame_difficulties(options: Any, seed_name: str, player: int) -> dict[str, str]:
    """Choose each game's profile independently, without consuming the world's RNG.

    Canonical pool order and a separate RNG per game keep existing choices
    stable when games, check types or unrelated options change.
    """
    difficulty, pool, overrides = _difficulty_settings(options)
    result = {}
    for game in selected_minigames(options):
        profile = overrides.get(game.key, difficulty)
        if profile == "randomized":
            profile = Random(f"nsmbds-minigame-difficulty-v1\0{seed_name}\0{player}\0{game.key}").choice(pool)
        result[game.key] = profile
    return result


def freeze_task_targets(
    options: Any, difficulties: Mapping[str, str] | None = None
) -> dict[str, dict[str, int]]:
    selected_checks(options)
    difficulty, _pool, overrides = _difficulty_settings(options)
    length = _profile(options, "minigame_collection_length", COLLECTION_LENGTHS, "short")
    games = selected_minigames(options)
    if difficulties is None:
        difficulties = _option(options, "minigame_difficulties")
    if difficulties is None:
        if difficulty == "randomized":
            raise ValueError("Randomized Minigame Difficulty requires frozen per-game difficulties from the seed.")
        difficulties = {game.key: overrides.get(game.key, difficulty) for game in games}
    if (
        not isinstance(difficulties, Mapping)
        or set(difficulties) != {game.key for game in games}
        or any(not isinstance(value, str) or value not in DIFFICULTIES for value in difficulties.values())
    ):
        raise ValueError("Invalid frozen minigame difficulties: each selected game needs easy, normal or hard.")
    return {
        game.key: {
            "entry": game.entry_target,
            "performance": game.performance_targets[difficulties[game.key]],
            "collection": game.collection_targets[length],
        }
        for game in games
    }


@dataclass(frozen=True)
class MinigameCheck:
    key: str
    name: str
    target: int
    cumulative: bool = False
    timed: bool = False

    def earned(self, best: int, total: int = 0) -> bool:
        value = total if self.cumulative else best
        maximum = MAX_COLLECTION_RESULT if self.cumulative else MAX_MINIGAME_RESULT
        return (
            type(value) is int
            and 0 < value <= maximum
            and (value <= self.target if self.timed else value >= self.target)
        )


def checks_for_game(game: Minigame, options: Any) -> tuple[MinigameCheck, ...]:
    """Read the checks and frozen targets for this seed."""
    keys = selected_checks(options)
    profile = _option(options, "minigame_task_targets")
    if profile is None:
        profile = freeze_task_targets(options)
    values = profile.get(game.key) if isinstance(profile, Mapping) else None
    if (
        not isinstance(values, Mapping)
        or set(values) != set(CHECK_TYPES)
        or any(
            type(v) is not int or not 0 < v <= (MAX_COLLECTION_RESULT if k == "collection" else MAX_MINIGAME_RESULT)
            for k, v in values.items()
        )
    ):
        raise ValueError(f"Invalid task targets for {game.name}.")
    return tuple(
        MinigameCheck(
            key,
            CHECK_LABELS[CHECK_TYPES.index(key)],
            values[key],
            cumulative=key == "collection",
            timed=game.timed and key != "collection",
        )
        for key in keys
    )


def check_location_name(game: Minigame, check: MinigameCheck) -> str:
    return f"Minigame - {game.name} - {check.name}"
