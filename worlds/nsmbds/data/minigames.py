"""Stable single-player catalog, task profiles and native protocol (USA/A2DE).

v1 uses 128 control bytes. v2 retains that header and bests, with totals at
128..199, an attempt allocator at 200, active run/visit IDs at 204/212,
claimed run at 208, and the last claimed card visit/win ordinal at 216/220.
88 is the live visit's win count; 92 preserves its claimed win count.
104..111 identifies the server save session owning the RAM counters.
The client restores totals and claims, never the active IDs in a savestate.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from random import Random
from typing import Any

MINIGAME_PROTOCOL_VERSION = 2
MINIGAME_MAGIC = b"APMG"
MINIGAME_CONTROL = 0x00000EC0
MINIGAME_CONTROL_SIZE = 224
LEGACY_CONTROL_SIZE = 128
MAX_COLLECTION_RESULT = 1_000_000_000
CHECK_TYPES = ("entry", "performance", "collection")
CHECK_LABELS = ("Entry", "Performance", "Collection")
MINIGAME_LOCATION_OFFSET = 0x20000
MINIGAME_ITEM_OFFSET = 0x90
MEDALS = ("Bronze", "Silver", "Gold")
MINIGAME_CATEGORIES = ("Action", "Puzzle", "Table", "Variety")
MAX_MINIGAME_RESULT = 1_000_000


@dataclass(frozen=True)
class Minigame:
    key: str
    name: str
    category: str
    thresholds: tuple[int, int, int]
    metric: str
    scene_id: int = 0
    timed: bool = False
    table: bool = False

    @property
    def item_name(self) -> str:
        return f"{self.name} Minigame Pass"

    @property
    def region_name(self) -> str:
        return f"Minigame - {self.name}"

    def location_name(self, tier: int | str) -> str:
        label = CHECK_LABELS[CHECK_TYPES.index(tier)] if isinstance(tier, str) else MEDALS[tier]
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


MINIGAMES = (
    Minigame("lakitu_launch", "Lakitu Launch", "Action", (3, 8, 15), "Star Points", 0x157),
    Minigame("wanted", "Wanted!", "Puzzle", (3, 8, 15), "characters found", 0x155),
    Minigame("memory_match", "Memory Match", "Table", (1, 2, 3), "tables cleared in one visit", 0x154, table=True),
    Minigame("trampoline_time", "Trampoline Time", "Variety", (2, 5, 10), "Marios rescued", 0x160),
    Minigame(
        "snowball_slalom",
        "Snowball Slalom",
        "Action",
        (1200, 1140, 1080),
        "finish time (60 Hz frames)",
        0x15B,
        timed=True,
    ),
    Minigame("danger_bob_omb", "Danger, Bob-omb! Danger!", "Action", (300, 600, 1200), "survival points", 0x165),
    Minigame("whack_a_monty", "Whack-a-Monty", "Action", (10, 20, 35), "Monty points", 0x164),
    Minigame(
        "balloon_racing",
        "Balloon Racing",
        "Action",
        (1200, 1140, 1080),
        "finish time (60 Hz frames)",
        0x163,
        timed=True,
    ),
    Minigame("which_wiggler", "Which Wiggler?", "Puzzle", (1, 3, 5), "patterns matched", 0x161),
    Minigame("hide_and_boo_seek", "Hide and Boo Seek", "Puzzle", (1, 2, 4), "rounds cleared", 0x162),
    Minigame("puzzle_panel", "Puzzle Panel", "Puzzle", (1, 2, 3), "puzzles solved", 0x15E),
    Minigame("coincentration", "Coincentration", "Puzzle", (3, 8, 12), "coins uncovered", 0x15C),
    Minigame("picture_poker", "Picture Poker", "Table", (1, 2, 3), "hands won in one visit", 0x15D, table=True),
    Minigame("pair_a_gone", "Pair-a-Gone", "Table", (1, 2, 3), "tables cleared in one visit", 0x15F, table=True),
    Minigame("marios_slides", "Mario's Slides", "Variety", (1, 3, 5), "Stars collected", 0x159),
    Minigame("sort_or_splode", "Sort or 'Splode", "Variety", (5, 15, 30), "Bob-ombs sorted", 0x158),
    Minigame("bounce_and_trounce", "Bounce and Trounce", "Variety", (3, 6, 10), "Fly Guys defeated", 0x15A),
    Minigame("bob_omb_squad", "Bob-omb Squad", "Variety", (1000, 3000, 5000), "points", 0x156),
)
SAVE_INDEX_TO_GAME = (4, 0, 5, 6, 7, 1, 8, 9, 10, 11, 2, 12, 13, 14, 15, 16, 17, 3)
MINIGAME_KEYS = frozenset(game.key for game in MINIGAMES)
MINIGAME_LOCATION_NAMES = frozenset(
    game.location_name(tier) for game in MINIGAMES for tier in (*range(3), *CHECK_TYPES)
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


def medal_count(options: Mapping[str, Any]) -> int:
    count = options.get("minigame_medal_tiers", 3)
    if type(count) is not int or not 1 <= count <= 3:
        raise ValueError("Invalid NSMBDS minigame medal count.")
    return count


def targets_for_game(game: Minigame, options: Mapping[str, Any]) -> tuple[int, int, int]:
    """New seeds freeze their targets; older slots retain the default profile."""
    profile = options.get("minigame_targets")
    if profile is None:
        return game.thresholds
    values = profile.get(game.key) if isinstance(profile, Mapping) else None
    if (
        not isinstance(values, (list, tuple))
        or len(values) != 3
        or any(type(value) is not int or not 0 < value <= MAX_MINIGAME_RESULT for value in values)
    ):
        raise ValueError(f"Invalid medal targets for {game.name}.")
    if not (values[0] > values[1] > values[2] if game.timed else values[0] < values[1] < values[2]):
        raise ValueError(f"Medal targets are not ordered for {game.name}.")
    return tuple(values)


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


def earned_tiers(
    game: Minigame, best: int, count: int = 3, targets: tuple[int, int, int] | None = None
) -> tuple[int, ...]:
    if type(best) is not int or not 0 < best <= MAX_MINIGAME_RESULT:
        return ()
    return tuple(
        tier
        for tier, target in enumerate((targets or game.thresholds)[:count])
        if (best <= target if game.timed else best >= target)
    )


# Catalog order is part of the ROM protocol. Profiles may evolve for new seeds;
# generated slot data freezes the actual targets used by each seed.
ENTRY_TARGETS = (3, 1, 1, 2, MAX_MINIGAME_RESULT, 300, 20, MAX_MINIGAME_RESULT, 2, 2, 2, 3, 1, 1, 1, 10, 3, 1000)
# Every game has distinct targets: a quick success, a practiced run, then a
# challenge. Card targets stay modest because wins can involve chance/retries.
# Race targets are 60 Hz frames; lower times mean higher difficulty.
PERFORMANCE_TARGETS = {
    "easy": (5, 5, 1, 3, 1170, 450, 30, 1170, 3, 3, 2, 5, 1, 1, 2, 15, 4, 2000),
    "normal": (10, 12, 2, 6, 1080, 900, 50, 1020, 7, 4, 3, 10, 3, 2, 5, 30, 10, 8000),
    "hard": (25, 30, 4, 15, 960, 1800, 70, 840, 12, 5, 5, 20, 5, 4, 10, 50, 25, 20000),
}
DIFFICULTIES = tuple(PERFORMANCE_TARGETS)
DIFFICULTY_MODES = (*DIFFICULTIES, "randomized")
COLLECTION_TARGETS = {
    "short": (20, 20, 3, 15, 3, 2400, 100, 3, 15, 8, 8, 20, 3, 3, 10, 60, 20, 12000),
    "normal": (40, 40, 5, 30, 5, 3000, 150, 5, 20, 12, 10, 40, 5, 5, 20, 80, 40, 16000),
    "long": (80, 80, 8, 60, 8, 6000, 200, 8, 40, 24, 20, 80, 8, 8, 40, 160, 80, 32000),
}


def _option(options: Any, name: str, default: Any = None) -> Any:
    value = options.get(name, default) if isinstance(options, Mapping) else getattr(options, name, default)
    return getattr(value, "value", value)


def requires_minigame_passes(options: Any) -> bool:
    return bool(_option(options, "minigame_passes", True))


def uses_tasks(options: Any) -> bool:
    version = _option(options, "minigame_protocol_version")
    return version != 1 if version is not None else _option(options, "minigame_checks") is not None


def protocol_version(options: Any) -> int:
    version = _option(options, "minigame_protocol_version", 2 if uses_tasks(options) else 1)
    if type(version) is not int or version not in (1, 2):
        raise ValueError("Unsupported NSMBDS minigame protocol version. Update the client.")
    return version


def control_size(options: Any) -> int:
    return MINIGAME_CONTROL_SIZE if protocol_version(options) == 2 else LEGACY_CONTROL_SIZE


def selected_checks(options: Any) -> tuple[str, ...]:
    checks = _option(options, "minigame_checks", CHECK_TYPES)
    if not isinstance(checks, (list, tuple, set, frozenset)) or not set(checks) <= set(CHECK_TYPES):
        raise ValueError("Minigame Checks must contain only entry, performance and/or collection.")
    if not checks:
        raise ValueError("Select at least one Minigame Check (entry, performance, collection), or disable Minigames.")
    return tuple(key for key in CHECK_TYPES if key in checks)


def _profile(options: Any, option: str, profiles: Mapping[str, Any] | tuple[str, ...], default: str) -> str:
    value = _option(options, option, default)
    if type(value) is int and 0 <= value < len(profiles):
        value = tuple(profiles)[value]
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
    if any(not isinstance(v, str) or v not in PERFORMANCE_TARGETS for v in overrides.values()):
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
    length = _profile(options, "minigame_collection_length", COLLECTION_TARGETS, "short")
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
            "entry": ENTRY_TARGETS[index],
            "performance": PERFORMANCE_TARGETS[difficulties[game.key]][index],
            "collection": COLLECTION_TARGETS[length][index],
        }
        for index, game in enumerate(MINIGAMES)
        if game in games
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
    """Read frozen seed targets, with a separate path for existing medal seeds."""
    if not uses_tasks(options):
        return tuple(
            MinigameCheck(MEDALS[tier], MEDALS[tier], target, timed=game.timed)
            for tier, target in enumerate(targets_for_game(game, options)[: medal_count(options)])
        )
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
