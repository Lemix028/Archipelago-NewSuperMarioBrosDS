"""Look up physical level entrances through the local client command log."""

from __future__ import annotations

import re
from argparse import Namespace
from typing import Any, Callable

from BaseClasses import CollectionState, MultiWorld
from rule_builder.rules import And, Or, Rule

from ...data.level_randomization import ALL_STORY_LEVELS
from ...data.star_coin_gates import STAR_COIN_GATES
from ...items import item_id_to_name
from ..ui.tracker.state import build_level_directory, filter_level_directory


def _missing_rule(rule: Rule.Resolved, state: CollectionState) -> str:
    if isinstance(rule, And.Resolved):
        return " and ".join(_missing_rule(child, state) for child in rule.children if not child(state))
    if isinstance(rule, Or.Resolved):
        return "(" + " or ".join(_missing_rule(child, state) for child in rule.children) + ")"
    return rule.explain_str(state)


def _describe_access(ctx: Any, map_slot: str, check_name: str | None) -> list[str]:
    """Use the seed's APWorld rules and the player's received items to explain access."""
    from ... import NSMBDSWorld

    slot_data = ctx.slot_data
    multiworld = MultiWorld(1)
    multiworld.game[1] = NSMBDSWorld.game
    multiworld.player_name = {1: getattr(ctx, "auth", None) or "Player"}
    multiworld.set_seed(0)
    multiworld.set_options(Namespace(**{
        name: {1: option.from_any(option.default)}
        for name, option in NSMBDSWorld.options_dataclass.type_hints.items()
    }))
    multiworld.re_gen_passthrough = {NSMBDSWorld.game: slot_data}
    multiworld.state = state = CollectionState(multiworld)
    world = multiworld.worlds[1]
    world.generate_early()
    world.create_regions()
    world.set_rules()

    for received in getattr(ctx, "items_received", ()):
        name = item_id_to_name.get(received.item)
        if name is not None:
            state.collect(world.create_item(name), prevent_sweep=True)
    state.sweep_for_advancements()

    map_world = map_slot.split("-", 1)[0]
    gate = next((gate for gate in STAR_COIN_GATES if gate.target_stage_name == map_slot), None)
    entrance_names = [f"Menu -> {map_world}"]
    if gate:
        entrance_names.append(f"{map_world} -> {gate.region_name}")
    entrance_names.append(f"{gate.region_name if gate else map_world} -> {map_slot}")
    rules = [multiworld.get_entrance(name, 1).access_rule for name in entrance_names]
    missing = [_missing_rule(rule, state) for rule in rules if not rule(state)]
    lines = ["Entrance requirements: " + "; ".join(missing) if missing else "Entrance is in logic."]

    if check_name:
        rule = multiworld.get_location(check_name, 1).access_rule
        if not rule(state):
            lines.append("Check requirements: " + _missing_rule(rule, state))
    return lines


def _normalize(value: str) -> str:
    return "".join(value.casefold().replace("world", "w").split())


def level_command(ctx: Any, output: Callable[[str], None], query: str = "") -> bool:
    """Show a course/check entrance, all entrances, or one physical map world."""
    query = query.strip()
    if not query:
        output("Usage: /level <level or check name|all|world 1-8>")
        output("Examples: /level W3-3 | /level World 3-3 Star Coin 3 | /level world 3")
        return True
    if not getattr(ctx, "slot_data", None):
        output("Connect to a seed before looking up its level mapping.")
        return False
    try:
        entries = build_level_directory(ctx)
    except (TypeError, ValueError) as exc:
        output(f"Could not load level mapping: {exc}")
        return False

    world_match = re.fullmatch(r"(?:world|w)\s*([1-8])", query, flags=re.IGNORECASE)
    search = _normalize(query)
    is_list = query.casefold() == "all" or world_match is not None
    if is_list:
        world_number = int(world_match[1]) if world_match else 0
        matches = filter_level_directory(entries, "", world_number)
        slot_order = {slot: index for index, slot in enumerate(ALL_STORY_LEVELS)}
        matches = tuple(sorted(matches, key=lambda entry: slot_order[entry.map_slot]))
    else:
        matches = filter_level_directory(entries, query)
        # A named original course must yield its entrance, even if another
        # course occupies the map node with that same name.
        exact_courses = tuple(entry for entry in matches if _normalize(entry.content_name) == search)
        if exact_courses:
            matches = exact_courses

    if not matches:
        output(f"No matching level or active check: {query}. Use /level all to list entrances.")
        return False

    for entry in matches:
        exact_check = next((name for name in entry.check_names if _normalize(name) == search), None)
        if exact_check:
            output(f"{exact_check} -> Enter {entry.map_slot} (loaded course: {entry.content_name})")
        else:
            output(f"{entry.content_name} -> Enter {entry.map_slot} "
                   f"({entry.progress.checked}/{entry.progress.total} checks)")
        if not is_list and len(matches) == 1:
            try:
                details = _describe_access(ctx, entry.map_slot, exact_check)
            except (KeyError, TypeError, ValueError):
                output("Access details are unavailable for this seed.")
            else:
                for line in details:
                    output(line)
    return True
