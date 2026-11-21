"""Native minigame synchronization, durable task progress and legacy medals."""

from __future__ import annotations

import logging
import struct
from uuid import uuid4

from ...data.minigames import (
    LEGACY_CONTROL_SIZE,
    MAX_COLLECTION_RESULT,
    MAX_MINIGAME_RESULT,
    MINIGAME_CONTROL,
    MINIGAME_CONTROL_SIZE,
    MINIGAME_MAGIC,
    MINIGAMES,
    check_location_name,
    checks_for_game,
    earned_tiers,
    enabled_mask,
    medal_count,
    protocol_version,
    requires_minigame_passes,
    selected_minigames,
    targets_for_game,
    uses_tasks,
)
from ...items import ITEM_TABLE
from ...locations import LOCATION_TABLE

logger = logging.getLogger("NSMBDS.Minigames")
DOMAIN = "Main RAM"
MAX_RESULT = MAX_MINIGAME_RESULT


def quality(index: int, raw: int) -> int:
    if type(raw) is not int or not 0 < raw <= MAX_RESULT:
        return 0
    return MAX_RESULT + 1 - raw if MINIGAMES[index].timed else raw


def raw_result(index: int, value: int) -> int:
    if type(value) is not int or not 0 < value <= MAX_RESULT:
        return 0
    return MAX_RESULT + 1 - value if MINIGAMES[index].timed else value


def format_result(game, value: int) -> str:
    return f"{value / 60:.2f} s" if game.timed and value else f"{value:,}"


class MinigameMixin:
    def _task_progress_values(self):
        return {
            **{f"best_{i}": quality(i, v) for i, v in enumerate(self.minigame_bests)},
            **{f"total_{i}": v for i, v in enumerate(self.minigame_totals)},
            **self._minigame_claims,
        }

    def _merge_task_progress(self, metric, value):
        if type(value) is not int or value < 0:
            return
        current = self._task_progress_values()
        if metric not in current or value <= current[metric]:
            return
        if metric.startswith("best_") and value <= MAX_RESULT:
            i = int(metric[5:])
            self.minigame_bests[i] = raw_result(i, value)
        elif metric.startswith("total_") and value <= MAX_COLLECTION_RESULT:
            self.minigame_totals[int(metric[6:])] = value
        elif (
            metric in self._minigame_claims
            and value <= ((1 << 96) - 1 if metric == "card" else 0xFFFFFFFF)
            and (metric != "card" or (value >> 64 > 0 and 0 < (value & 0xFFFFFFFF) <= MAX_RESULT))
        ):
            self._minigame_claims[metric] = value
        else:
            return
        self._minigame_journal_dirty = True

    def _configure_minigame_tasks(self, ctx):
        # Historical storage namespaces stay stable when the UI is renamed.
        data = ctx.slot_data or {}
        token = data.get("minigame_seed", "")
        token = token if isinstance(token, str) else ""
        identity = (token, getattr(ctx, "team", 0), ctx.slot)
        if identity != self._minigame_identity or not self._minigame_is_tasks:
            self._initialize_minigames()
            self._minigame_is_tasks = True
            self._minigame_identity = identity
        # A new server save can reuse the exact same deterministic seed. Wait
        # for its persistent session ID before loading any local fallback.
        self._minigame_session_key = (
            f"nsmbds_arcade_v2_{token}_{identity[1]}_{identity[2]}_session" if len(token) == 32 else None
        )
        self._minigame_session_requested = False
        self._minigame_session_confirmed = False
        self._minigame_session_error = False
        self._minigame_storage_keys = (
            {
                f"nsmbds_arcade_v2_{token}_{identity[1]}_{identity[2]}_{metric}": metric
                for metric in self._task_progress_values()
            }
            if len(token) == 32
            else {}
        )
        self._minigame_storage_pending = set(self._minigame_storage_keys)
        self._minigame_storage_ready = False
        self._minigame_storage_requested = False
        self._minigame_storage_sent.clear()

    def _handle_minigame_task_storage(self, cmd, args):
        values = args.get("keys", {}) if cmd == "Retrieved" else {args.get("key"): args.get("value")}
        if not isinstance(values, dict):
            return
        if self._minigame_session_key in values:
            value = values[self._minigame_session_key]
            try:
                if not isinstance(value, str) or len(value) != 32 or len(bytes.fromhex(value)) != 16:
                    raise ValueError("Invalid session ID")
            except ValueError:
                self._minigame_session_error = True
                return
            if not self._minigame_session_confirmed:
                if value != self._minigame_session_id:
                    self.minigame_bests = [0] * len(MINIGAMES)
                    self.minigame_totals = [0] * len(MINIGAMES)
                    self._minigame_claims = {"allocator": 0, "score": 0, "card": 0}
                    self._minigame_journal_dirty = False
                    self._minigame_session_id = value
                    try:
                        import Utils

                        saved = Utils.persistent_load().get("nsmbds", {}).get(self._minigame_journal_key(), {})
                        if isinstance(saved, dict):
                            for metric, amount in saved.items():
                                self._merge_task_progress(metric, amount)
                    except (OSError, ValueError, TypeError):
                        logger.exception("Could not restore minigame progress.")
                self._minigame_session_confirmed = True
        if not self._minigame_session_confirmed:
            return
        for key, value in values.items():
            metric = self._minigame_storage_keys.get(key)
            if metric is not None:
                self._merge_task_progress(metric, value)
                # Get replies include absent keys as null. A SetReply alone is
                # not an authoritative recovery snapshot after reconnecting.
                if cmd == "Retrieved":
                    self._minigame_storage_pending.discard(key)
        self._minigame_storage_ready = not self._minigame_storage_pending

    def _minigame_session_marker(self):
        return bytes.fromhex(self._minigame_session_id)[:8]

    async def _poll_minigame_tasks(self, ctx, *, server_connected):
        from worlds._bizhawk import guarded_write, read

        data = ctx.slot_data or {}
        enabled = bool(data.get("minigames"))
        requests = [(0x85990, 4, DOMAIN)]
        if enabled:
            requests.append((MINIGAME_CONTROL, MINIGAME_CONTROL_SIZE, DOMAIN))
        result = await read(ctx.bizhawk_ctx, requests)
        if len(result) != len(requests) or len(result[0]) != 4:
            raise ValueError("Incomplete game mode read.")
        active = int.from_bytes(result[0], "little") == 1
        if active != self._minigame_was_active:
            self._last_lives = self._last_timer = None
            self._last_insured_death_sequence = self._last_return_to_map_death_sequence = None
            self._in_level_grace_polls = 0
        self._minigame_was_active = active
        if not enabled:
            self.minigame_status = "Disabled"
            return active
        try:
            mask = enabled_mask(data)
            version = protocol_version(data)
            goals = {i: checks_for_game(game, data) for i, game in enumerate(MINIGAMES) if mask & (1 << i)}
            expected_seed = bytes.fromhex(data.get("minigame_seed", ""))
            if not mask or version != 2 or len(expected_seed) != 16:
                raise ValueError("Missing games, protocol or seed fingerprint.")
        except (ValueError, TypeError) as exc:
            self.minigame_status = "Invalid Minigame seed configuration"
            if self._should_log_watcher_issue("minigame-config"):
                logger.error("Invalid minigame seed configuration: %s", exc)
            return active
        block = bytes(result[1])
        if (
            len(block) != MINIGAME_CONTROL_SIZE
            or block[:4] != MINIGAME_MAGIC
            or struct.unpack_from("<II", block, 4) != (2, mask)
            or block[112:128] != expected_seed
        ):
            self.minigame_status = "ROM/seed mismatch - regenerate patch and cold boot"
            if self._should_log_watcher_issue("minigame-protocol"):
                logger.error("Minigame ROM protocol or seed mismatch. Regenerate the seed patch and cold boot.")
            return active

        history_ready = server_connected and not self._awaiting_item_history
        if not self._minigame_session_confirmed:
            if history_ready and self._minigame_session_key and not self._minigame_session_requested:
                # Set with no operations atomically creates the default once,
                # then returns the existing ID on reconnects/client restarts.
                await ctx.send_msgs([{
                    "cmd": "Set", "key": self._minigame_session_key, "default": uuid4().hex,
                    "want_reply": True, "operations": [],
                }])
                self._minigame_session_requested = True
            self.minigame_status = (
                "Invalid saved minigame session" if self._minigame_session_error
                else "Syncing saved progress" if history_ready else "Waiting for item history"
            )
            return active
        session_matches = block[104:112] == self._minigame_session_marker()

        # Capture monotonically before restoring anything. Never add a polled
        # total to a cached total: both represent the same native event stream.
        native = struct.unpack_from("<18I", block, 16)
        totals = struct.unpack_from("<18I", block, 128)
        allocator, run, score_claim, visit, card_visit, card_event = struct.unpack_from("<6I", block, 200)
        card_wins = struct.unpack_from("<I", block, 92)[0]
        card_claim = (card_visit << 64) | (card_event << 32) | card_wins
        fresh = (
            session_matches and self._minigame_storage_ready
            and allocator >= self._minigame_claims["allocator"]
            and score_claim >= self._minigame_claims["score"]
            and card_claim >= self._minigame_claims["card"]
        )
        for i in goals:
            if session_matches:
                self._merge_task_progress(f"best_{i}", quality(i, native[i]))
            if fresh:
                self._merge_task_progress(f"total_{i}", totals[i])
        if session_matches and self._minigame_storage_ready:
            # A disconnected replay may build a larger counter from old event
            # IDs. Ignore that branch until counters/claims have been restored.
            self._merge_task_progress("allocator", max(allocator, run, score_claim, visit, card_visit))
            self._merge_task_progress("score", score_claim)
            self._merge_task_progress("card", card_claim)
            self._merge_task_progress(
                "allocator", max(self._minigame_claims["score"], self._minigame_claims["card"] >> 64)
            )

        self.minigame_unlocked = struct.unpack_from("<I", block, 12)[0] & mask
        if history_ready and self._minigame_storage_keys and not self._minigame_storage_requested:
            keys = list(self._minigame_storage_keys)
            await ctx.send_msgs([{"cmd": "SetNotify", "keys": keys}, {"cmd": "Get", "keys": keys}])
            self._minigame_storage_requested = True
        if self._minigame_journal_dirty:
            try:
                self._persist_minigame_bests()
            except (OSError, ValueError, TypeError):
                self.minigame_status = "Saving results failed - checks paused"
                raise
            self._minigame_journal_dirty = False
        if not self._minigame_storage_ready:
            self.minigame_status = "Syncing saved progress" if history_ready else "Waiting for item history"
            return active

        writes = []
        guards = [(MINIGAME_CONTROL, list(block[:12]), DOMAIN), (MINIGAME_CONTROL + 112, list(block[112:224]), DOMAIN)]
        guards.append((MINIGAME_CONTROL + 104, list(block[104:112]), DOMAIN))

        def restore(offset, value):
            raw = struct.pack("<I", value)
            if raw != block[offset : offset + 4]:
                writes.append((MINIGAME_CONTROL + offset, list(raw), DOMAIN))
                guards.append((MINIGAME_CONTROL + offset, list(block[offset : offset + 4]), DOMAIN))

        for i in goals:
            restore(16 + i * 4, self.minigame_bests[i])
            restore(128 + i * 4, self.minigame_totals[i])
        run_id = self._minigame_claims["allocator"]
        if not session_matches:
            run_id = min(0xFFFFFFFF, run_id + 1)
        restore(200, run_id)
        restore(208, self._minigame_claims["score"])
        restore(216, self._minigame_claims["card"] >> 64)
        restore(220, (self._minigame_claims["card"] >> 32) & 0xFFFFFFFF)
        restore(92, self._minigame_claims["card"] & 0xFFFFFFFF)
        if not session_matches:
            # RAM and savestates from an older fresh-server run must not seed
            # this room's counters. Preserve the current server's saved totals.
            guards.append((MINIGAME_CONTROL, list(block), DOMAIN))
            restore(88, 0)
            restore(204, run_id)
            restore(212, run_id)
            writes.append((MINIGAME_CONTROL + 104, list(self._minigame_session_marker()), DOMAIN))
        if requires_minigame_passes(data):
            received = {item.item for item in ctx.items_received} if history_ready else set()
            unlock = sum(1 << i for i in goals if ITEM_TABLE[MINIGAMES[i].item_name][0] in received)
        else:
            unlock = mask
        if history_ready:
            restore(12, unlock)
        if writes and not await guarded_write(ctx.bizhawk_ctx, writes, guards):
            self.minigame_status = "Sync pending"
            return active
        if not session_matches:
            self._merge_task_progress("allocator", run_id)
            try:
                self._persist_minigame_bests()
            except (OSError, ValueError, TypeError):
                self.minigame_status = "Saving results failed - checks paused"
                raise
            self._minigame_journal_dirty = False
        if history_ready:
            self.minigame_unlocked = unlock
        self.minigame_status = "Playing" if active else "Ready"
        if not history_ready:
            return active
        progress = self._task_progress_values()
        updates = [
            {
                "cmd": "Set",
                "key": key,
                "default": 0,
                "want_reply": True,
                "operations": [{"operation": "max", "value": progress[metric]}],
            }
            for key, metric in self._minigame_storage_keys.items()
            if progress[metric] > self._minigame_storage_sent.get(key, 0)
        ]
        if updates:
            await ctx.send_msgs(updates)
            for update in updates:
                self._minigame_storage_sent[update["key"]] = update["operations"][0]["value"]
        checks = []
        for i, game_goals in goals.items():
            if not unlock & (1 << i):
                continue
            for goal in game_goals:
                name = check_location_name(MINIGAMES[i], goal)
                loc = LOCATION_TABLE[name]
                if (
                    goal.earned(self.minigame_bests[i], self.minigame_totals[i])
                    and loc not in self._sent_locations
                    and loc not in getattr(ctx, "checked_locations", ())
                    and self._is_location_active(ctx, name, loc)
                ):
                    checks.append(loc)
        if checks and await self._send_location_checks(ctx, checks):
            self._sent_locations.update(checks)
            self._observed_locations.update(checks)
            logger.info("Minigames: %d new check(s).", len(checks))
        return active

    def _initialize_minigames(self):
        self.minigame_bests = [0] * len(MINIGAMES)
        self.minigame_unlocked = 0
        self.minigame_status = "Disabled"
        self._minigame_identity = None
        self._minigame_storage_keys = {}
        self._minigame_storage_requested = False
        self._minigame_storage_sent = {}
        self._minigame_was_active = False
        self._minigame_journal_dirty = False
        self.minigame_totals = [0] * len(MINIGAMES)
        self._minigame_claims = {"allocator": 0, "score": 0, "card": 0}
        self._minigame_is_tasks = False
        self._minigame_storage_pending = set()
        self._minigame_storage_ready = False
        self._minigame_session_key = None
        self._minigame_session_id = None
        self._minigame_session_requested = False
        self._minigame_session_confirmed = False
        self._minigame_session_error = False

    def _configure_minigames(self, ctx):
        data = ctx.slot_data or {}
        if uses_tasks(data):
            self._configure_minigame_tasks(ctx)
            return
        token = data.get("minigame_seed", "")
        token = token if isinstance(token, str) else ""
        identity = (token, getattr(ctx, "team", 0), ctx.slot)
        if identity != self._minigame_identity:
            self._initialize_minigames()
            self._minigame_identity = identity
            if data.get("minigames") and len(token) == 32:
                try:
                    import Utils

                    saved = Utils.persistent_load().get("nsmbds", {}).get(self._minigame_journal_key(), [])
                    if isinstance(saved, list) and len(saved) == len(MINIGAMES):
                        self.minigame_bests = [value if quality(i, value) else 0 for i, value in enumerate(saved)]
                except (OSError, ValueError, TypeError):
                    logger.exception("Could not restore Minigame results.")
        try:
            games = selected_minigames(data)
        except ValueError:
            games = ()  # The ROM poll reports invalid seed configuration.
        self._minigame_storage_keys = (
            {
                f"nsmbds_arcade_v1_{token}_{identity[1]}_{identity[2]}_{i}": i
                for i, game in enumerate(MINIGAMES)
                if game in games
            }
            if len(token) == 32
            else {}
        )
        self._minigame_storage_requested = False
        self._minigame_storage_sent.clear()

    def _minigame_journal_key(self):
        key = ("arcade_v2_" if self._minigame_is_tasks else "arcade_v1_") + "_".join(map(str, self._minigame_identity))
        return f"{key}_{self._minigame_session_id}" if self._minigame_is_tasks else key

    def _persist_minigame_bests(self):
        import Utils

        if self._minigame_is_tasks and not self._minigame_session_confirmed:
            raise ValueError("Cannot save minigame progress before confirming the server session.")
        saved = self._task_progress_values() if self._minigame_is_tasks else list(self.minigame_bests)
        Utils.persistent_store("nsmbds", self._minigame_journal_key(), saved, force_store=True)

    def _handle_minigame_storage(self, cmd, args):
        if self._minigame_is_tasks:
            self._handle_minigame_task_storage(cmd, args)
            return
        values = args.get("keys", {}) if cmd == "Retrieved" else {args.get("key"): args.get("value")}
        changed = False
        for key, value in values.items():
            i = self._minigame_storage_keys.get(key)
            if i is not None and type(value) is int and 0 < value <= MAX_RESULT:
                if value > quality(i, self.minigame_bests[i]):
                    self.minigame_bests[i] = raw_result(i, value)
                    changed = True
        if changed:
            self._minigame_journal_dirty = True

    async def _poll_minigames(self, ctx, *, server_connected):
        if uses_tasks(ctx.slot_data or {}):
            return await self._poll_minigame_tasks(ctx, server_connected=server_connected)
        return await self._poll_minigames_legacy(ctx, server_connected=server_connected)

    async def _poll_minigames_legacy(self, ctx, *, server_connected):
        from worlds._bizhawk import guarded_write, read

        data = ctx.slot_data or {}
        enabled = bool(data.get("minigames"))
        requests = [(0x85990, 4, DOMAIN)]
        if enabled:
            requests.append((MINIGAME_CONTROL, LEGACY_CONTROL_SIZE, DOMAIN))
        result = await read(ctx.bizhawk_ctx, requests)
        if len(result) != len(requests) or len(result[0]) != 4:
            raise ValueError("Incomplete game mode read.")
        mode = int.from_bytes(result[0], "little")
        active = mode == 1
        if active != self._minigame_was_active:
            # No Story death/timer baselines survive an overlay-mode switch.
            self._last_lives = self._last_timer = None
            self._last_insured_death_sequence = None
            self._last_return_to_map_death_sequence = None
            self._in_level_grace_polls = 0
        self._minigame_was_active = active
        if not enabled:
            self.minigame_status = "Disabled"
            return active
        block = bytes(result[1])
        try:
            expected_seed = bytes.fromhex(data.get("minigame_seed", ""))
        except (TypeError, ValueError):
            expected_seed = b""
        try:
            mask = enabled_mask(data)
            count = medal_count(data)
            targets = {i: targets_for_game(game, data) for i, game in enumerate(MINIGAMES) if mask & (1 << i)}
            if not mask:
                raise ValueError("No selected Minigame games.")
        except ValueError as exc:
            self.minigame_status = "Invalid Minigame seed configuration"
            if self._should_log_watcher_issue("minigame-config"):
                logger.error("Invalid Minigame seed configuration: %s", exc)
            return active
        valid = (
            len(block) == LEGACY_CONTROL_SIZE
            and block[:4] == MINIGAME_MAGIC
            and struct.unpack_from("<II", block, 4) == (1, mask)
            and len(expected_seed) == 16
            and block[112:128] == expected_seed
        )
        if not valid:
            self.minigame_status = "ROM/seed mismatch - regenerate patch and cold boot"
            if self._should_log_watcher_issue("minigame-protocol"):
                logger.error("Minigame ROM protocol or seed mismatch. Regenerate the seed patch and cold boot.")
            return active
        self.minigame_status = (
            "Waiting for item history" if self._awaiting_item_history else "Playing" if active else "Ready"
        )
        # Full server history owns passes; consumed-item cursors own consumables.
        received_unlock = 0
        if server_connected and not self._awaiting_item_history:
            received = {item.item for item in ctx.items_received}
            unlock = sum(
                1 << i
                for i, game in enumerate(MINIGAMES)
                if mask & (1 << i) and ITEM_TABLE[game.item_name][0] in received
            )
            received_unlock = unlock
            if unlock != struct.unpack_from("<I", block, 12)[0]:
                written = await guarded_write(
                    ctx.bizhawk_ctx,
                    [(MINIGAME_CONTROL + 12, list(struct.pack("<I", unlock)), DOMAIN)],
                    [
                        (MINIGAME_CONTROL, list(block[:12]), DOMAIN),
                        (MINIGAME_CONTROL + 112, list(expected_seed), DOMAIN),
                    ],
                )
                if not written:
                    unlock = struct.unpack_from("<I", block, 12)[0] & mask
            self.minigame_unlocked = unlock
        else:
            self.minigame_unlocked = struct.unpack_from("<I", block, 12)[0] & mask
        native = struct.unpack_from("<18I", block, 16)
        changed = False
        restore = []
        guards = [(MINIGAME_CONTROL, list(block[:12]), DOMAIN), (MINIGAME_CONTROL + 112, list(expected_seed), DOMAIN)]
        for i in range(len(MINIGAMES)):
            if not mask & (1 << i):
                continue
            if quality(i, native[i]) > quality(i, self.minigame_bests[i]):
                self.minigame_bests[i] = native[i]
                changed = True
            elif quality(i, self.minigame_bests[i]) > quality(i, native[i]):
                # Compare the observed word too: do not clobber a concurrent result.
                offset = MINIGAME_CONTROL + 16 + i * 4
                restore.append((offset, list(struct.pack("<I", self.minigame_bests[i])), DOMAIN))
                guards.append((offset, list(struct.pack("<I", native[i])), DOMAIN))
        if changed:
            self._minigame_journal_dirty = True
        if self._minigame_journal_dirty:
            # Retain dirty state through disk errors, even when the next RAM
            # snapshot has the same result. Never bypass a failed journal.
            try:
                self._persist_minigame_bests()
            except (OSError, ValueError, TypeError):
                self.minigame_status = "Saving results failed - checks paused"
                raise
            self._minigame_journal_dirty = False
        if restore:
            await guarded_write(ctx.bizhawk_ctx, restore, guards)
        if not server_connected or self._awaiting_item_history:
            return active
        if self._minigame_storage_keys and not self._minigame_storage_requested:
            keys = list(self._minigame_storage_keys)
            await ctx.send_msgs([{"cmd": "SetNotify", "keys": keys}, {"cmd": "Get", "keys": keys}])
            self._minigame_storage_requested = True
        updates = []
        for key, i in self._minigame_storage_keys.items():
            value = quality(i, self.minigame_bests[i])
            if value > self._minigame_storage_sent.get(key, 0):
                updates.append(
                    {
                        "cmd": "Set",
                        "key": key,
                        "default": 0,
                        "want_reply": True,
                        "operations": [{"operation": "max", "value": value}],
                    }
                )
        if updates:
            await ctx.send_msgs(updates)
            for update in updates:
                self._minigame_storage_sent[update["key"]] = update["operations"][0]["value"]
        checks = []
        for i, game in enumerate(MINIGAMES):
            if received_unlock & (1 << i):
                for tier in earned_tiers(game, self.minigame_bests[i], count, targets[i]):
                    loc = LOCATION_TABLE[game.location_name(tier)]
                    if (
                        loc not in self._sent_locations
                        and loc not in getattr(ctx, "checked_locations", ())
                        and self._is_location_active(ctx, game.location_name(tier), loc)
                    ):
                        checks.append(loc)
        if checks and await self._send_location_checks(ctx, checks):
            self._sent_locations.update(checks)
            self._observed_locations.update(checks)
            logger.info("Minigame medals: %d new check(s).", len(checks))
        return active
