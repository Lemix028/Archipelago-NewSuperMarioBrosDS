"""Spoiler-free Minigame presentation, independent of Kivy and ROM writes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ....data.minigames import (
    CHECK_TYPES,
    MINIGAME_GUIDES,
    MINIGAMES,
    SAVE_INDEX_TO_GAME,
    check_location_name,
    checks_for_game,
    requires_minigame_passes,
    selected_minigames,
    uses_tasks,
)
from ....items import ITEM_TABLE
from ....locations import LOCATION_TABLE
from ...features.minigames import format_result, quality


@dataclass(frozen=True)
class MinigameCheckState:
    name: str
    target: int
    goal: str
    state: str
    location_id: int


@dataclass(frozen=True)
class MinigameView:
    index: int
    key: str
    name: str
    category: str
    menu_position: int
    menu_size: int
    menu_hint: str
    recognition: str
    instructions: str
    tip: str
    controls: str
    pass_name: str
    pass_received: bool
    access: str
    access_detail: str
    best: str
    best_label: str
    measurement: str
    next_goal: str
    medals: tuple[MinigameCheckState, ...]
    collection: str = ""

    @property
    def checked(self) -> int:
        return sum(medal.state == "checked" for medal in self.medals)

    @property
    def total(self) -> int:
        return sum(medal.state != "inactive" for medal in self.medals)

    @property
    def complete(self) -> bool:
        return self.total > 0 and self.checked == self.total


@dataclass(frozen=True)
class MinigameSnapshot:
    enabled: bool
    status: str
    detail: str
    tone: str
    games: tuple[MinigameView, ...] = ()
    history_pending: bool = False

    @property
    def checked(self) -> int:
        return sum(game.checked for game in self.games)

    @property
    def total(self) -> int:
        return sum(game.total for game in self.games)

    @property
    def passes(self) -> int:
        return sum(game.pass_received for game in self.games)

    @property
    def unfinished_unlocked(self) -> int:
        return sum(game.access == "Unlocked" and not game.complete for game in self.games)


_UNITS = (
    "Star Points",
    "characters",
    "tables",
    "Marios",
    "",
    "survival points",
    "points",
    "",
    "rounds",
    "rounds",
    "puzzles",
    "coins",
    "hands",
    "tables",
    "Stars",
    "Bob-ombs",
    "Fly Guys",
    "points",
)
_SINGULAR_UNITS = {
    "Star Points": "Star Point",
    "characters": "character",
    "tables": "table",
    "Marios": "Mario",
    "survival points": "survival point",
    "points": "point",
    "rounds": "round",
    "puzzles": "puzzle",
    "coins": "coin",
    "hands": "hand",
    "Stars": "Star",
    "Bob-ombs": "Bob-omb",
    "Fly Guys": "Fly Guy",
}


def _unit(index: int, value: int) -> str:
    return _SINGULAR_UNITS.get(_UNITS[index], _UNITS[index]) if value == 1 else _UNITS[index]


def _connection(ctx: Any, handler: Any) -> tuple[str, str, str]:
    server = getattr(getattr(ctx, "server", None), "socket", None)
    if server is None or getattr(server, "closed", True):
        return "Offline", "Reconnect to the room to send earned checks.", "warning"
    connection = getattr(getattr(ctx, "bizhawk_ctx", None), "connection_status", None)
    if getattr(connection, "name", "") != "CONNECTED":
        return "Connect BizHawk", "Open the matching seed ROM with the NSMBDS connector to sync Minigame.", "warning"
    status = getattr(handler, "minigame_status", "")
    if "mismatch" in status.casefold():
        return (
            "ROM / seed mismatch",
            "Regenerate the matching seed patch and cold boot the ROM. Old savestates cannot update it.",
            "error",
        )
    if "failed" in status.casefold() or "invalid" in status.casefold():
        return "Checks paused", f"{status}. See the client log for the recovery details.", "error"
    if getattr(handler, "_awaiting_item_history", False):
        return (
            "Syncing items",
            "Waiting for the server's complete item history before syncing games and checks.",
            "warning",
        )
    if status in ("Syncing saved progress", "Sync pending"):
        return "Syncing progress", "Recovering saved results before unlocking games and sending checks.", "warning"
    if status == "Playing":
        return (
            "Minigames active",
            "Single Player mode - results and checks sync automatically.",
            "ready",
        )
    if status == "Ready":
        return "Ready", "", "ready"
    return (
        "Syncing ROM",
        "Waiting for the matching ROM's Minigame state. Checks are sent automatically once synchronized.",
        "warning",
    )


def build_minigame_snapshot(ctx: Any) -> MinigameSnapshot:
    data = getattr(ctx, "slot_data", None)
    server = getattr(getattr(ctx, "server", None), "socket", None)
    if data is None or server is None or getattr(server, "closed", True):
        return MinigameSnapshot(False, "", "Connect to a seed to load progress.", "muted")
    if not data.get("minigames"):
        return MinigameSnapshot(
            False,
            "Minigames not enabled",
            "This seed has no Minigame checks. Enable minigames in the YAML and generate a new seed to include them.",
            "muted",
        )
    try:
        selected = selected_minigames(data)
        tasks = uses_tasks(data)
        enabled_goals = {game.key: checks_for_game(game, data) for game in selected}
        all_goals = {
            game.key: checks_for_game(game, {**data, "minigame_checks": CHECK_TYPES})
            if tasks
            else checks_for_game(game, {**data, "minigame_medal_tiers": 3})
            for game in selected
        }
        if not selected:
            raise ValueError("No single-player games were selected.")
    except ValueError as exc:
        return MinigameSnapshot(True, "Invalid Minigame configuration", str(exc), "error")

    handler = getattr(ctx, "client_handler", None)
    status, detail, tone = _connection(ctx, handler)
    if tasks and tone == "ready":
        difficulty = data.get("minigame_difficulty", "normal")
        if difficulty == "randomized":
            pool = data.get("minigame_difficulty_pool", ("easy", "normal", "hard"))
            difficulty += " (" + ", ".join(level for level in ("easy", "normal", "hard") if level in pool) + ")"
        length = data.get("minigame_collection_length", "short")
        overrides = data.get("minigame_difficulty_overrides", {})
        detail = f"Performance: {difficulty} - Collection: {length}"
        if overrides:
            detail += f" - {len(overrides)} difficulty override(s)"
    history_pending = bool(getattr(handler, "_awaiting_item_history", False))
    received = {item.item for item in getattr(ctx, "items_received", ())}
    checked = set(getattr(ctx, "checked_locations", ()))
    submitted = set(getattr(handler, "_sent_locations", ()))
    active = checked | set(getattr(ctx, "missing_locations", ()))
    known_active = bool(active) or bool(getattr(handler, "_active_location_set_known", False))
    if known_active:
        active |= set(getattr(handler, "_active_locations", ()))
    bests = getattr(handler, "minigame_bests", ())
    totals = getattr(handler, "minigame_totals", ())
    if tasks and (
        not getattr(handler, "_minigame_session_confirmed", True)
        or not getattr(handler, "_minigame_storage_ready", True)
    ):
        bests, totals = (), ()
    native_unlocks = getattr(handler, "minigame_unlocked", 0)
    passes_required = not tasks or requires_minigame_passes(data)
    games = []
    for index in SAVE_INDEX_TO_GAME:
        game = MINIGAMES[index]
        if game not in selected:
            continue
        guide = MINIGAME_GUIDES[game.key]
        best = bests[index] if index < len(bests) and quality(index, bests[index]) else 0
        has_pass = ITEM_TABLE[game.item_name][0] in received and not history_pending
        has_access = not passes_required or has_pass
        total = totals[index] if index < len(totals) and type(totals[index]) is int else 0
        medals = []
        for check in all_goals[game.key]:
            target = check.target
            location_id = LOCATION_TABLE[check_location_name(game, check)]
            if check not in enabled_goals[game.key] or (known_active and location_id not in active):
                state = "inactive"
            elif location_id in checked:
                state = "checked"
            elif location_id in submitted:
                state = "submitted"
            elif has_access and check.earned(best, total):
                state = "earned"
            else:
                state = "open" if has_access else "locked"
            goal = f"{'≤' if game.timed else '≥'} {format_result(game, target)}"
            if check.cumulative:
                unit = "finishes" if game.timed else _unit(index, target)
                goal = f"{total:,} / {target:,} {unit} total"
            elif tasks and game.timed and check.key == "entry":
                goal = "Finish a race"
            elif not game.timed:
                goal += f" {_unit(index, target)}"
            medals.append(MinigameCheckState(check.name, target, goal, state, location_id))

        if not passes_required:
            access, access_detail = "Unlocked", "Minigame Passes disabled"
        elif history_pending:
            access, access_detail = "Checking Pass", "Waiting for the server's item history."
        elif has_pass:
            access = "Unlocked"
            access_detail = "Pass received" if native_unlocks & (1 << index) else "Pass received - waiting for ROM sync"
        else:
            access, access_detail = "Locked", f"Requires {game.item_name}"
        if not has_access:
            next_goal = "Receive this game's Pass to play and send checks."
        else:
            pending = next((medal for medal in medals if medal.state in ("earned", "submitted")), None)
            next_medal = next((medal for medal in medals if medal.state == "open"), None)
            if pending:
                next_goal = f"{pending.name} earned - awaiting server confirmation"
            elif next_medal:
                next_goal = f"Next: {next_medal.name} - {next_medal.goal}"
            else:
                next_goal = (
                    "All checks confirmed" if any(m.state == "checked" for m in medals) else "No checks in this seed"
                )
        measurement = (
            "Completed race - lower is better"
            if game.timed
            else "Within one visit - retries count"
            if game.table
            else "Within one run - higher is better"
        )
        if tasks:
            difficulty = data.get("minigame_difficulties", {}).get(
                game.key, data.get("minigame_difficulty_overrides", {}).get(
                    game.key, data.get("minigame_difficulty", "normal")
                )
            )
            if "performance" in {c.key for c in enabled_goals[game.key]}:
                measurement += f". Performance profile: {difficulty}"
            if any(c.cumulative for c in enabled_goals[game.key]):
                measurement += (
                    ". Collection: true wins across visits"
                    if game.table
                    else ". Collection: valid finishes across races"
                    if game.timed
                    else ". Collection: peaks of completed attempts; reach the result screen to bank progress"
                )
        games.append(
            MinigameView(
                index,
                game.key,
                game.name,
                game.category,
                game.menu_position,
                game.menu_size,
                game.menu_hint,
                guide.recognition,
                guide.instructions,
                guide.tip,
                guide.controls,
                game.item_name,
                has_pass,
                access,
                access_detail,
                (format_result(game, best) + (f" {_unit(index, best)}" if not game.timed else ""))
                if best
                else "No result yet",
                "Best visit" if game.table else "Best run",
                measurement,
                next_goal,
                tuple(medals),
                (
                    f"Total: {total:,} {'finishes' if game.timed else _unit(index, total)}"
                    if tasks and any(c.cumulative for c in enabled_goals[game.key])
                    else ""
                ),
            )
        )
    return MinigameSnapshot(True, status, detail, tone, tuple(games), history_pending)
