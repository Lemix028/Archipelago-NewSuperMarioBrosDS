"""Bridge failures end a watcher pass without losing pending gameplay work."""

import asyncio
import json
import struct
import sys
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from CommonClient import process_server_cmd
from NetUtils import NetworkItem, NetworkSlot, SlotType
from worlds._bizhawk import ConnectionStatus, ConnectorError, NotConnectedError, RequestFailedError
from worlds._bizhawk.context import AuthStatus
from worlds.nsmbds.client import NSMBDSClient
from worlds.nsmbds.client.session import NSMBDSServerContext
from worlds.nsmbds.client.transport import NSMBDSBizHawkContext
from worlds.nsmbds.data import ram_addresses as ram
from worlds.nsmbds.items import ITEM_TABLE
from worlds.nsmbds.locations import LOCATION_TABLE


class TestServerWithoutBizHawk(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.handler = NSMBDSClient()
        self.ctx = NSMBDSServerContext("ws://127.0.0.1:38281", None, self.handler)
        self.ctx.prepare_data_package = AsyncMock()
        self.ctx.send_msgs = AsyncMock()
        self.open_connection()
        self.addCleanup(self.ctx.keep_alive_task.cancel)

    def open_connection(self):
        self.ctx.server = SimpleNamespace(socket=SimpleNamespace(closed=False, close=AsyncMock()))

    async def room_info(self, password=False):
        self.ctx.server_task = asyncio.current_task()
        await process_server_cmd(self.ctx, {
            "cmd": "RoomInfo", "seed_name": "early-connect-test", "version": (0, 6, 8),
            "tags": [], "games": [self.ctx.game], "password": password,
            "hint_cost": 10, "location_check_points": 1,
        })

    async def test_login_and_item_history_before_emulator(self):
        self.ctx.console_input = AsyncMock(side_effect=["lem", "room-password"])
        await self.room_info(password=True)
        self.assertEqual(self.ctx.console_input.await_count, 2)
        connect = self.ctx.send_msgs.await_args_list[0].args[0][0]
        self.assertEqual(connect["cmd"], "Connect")
        self.assertEqual(connect["name"], "lem")
        self.assertEqual(connect["password"], "room-password")
        self.assertEqual(connect["game"], self.ctx.game)
        self.assertEqual(connect["items_handling"], 0b111)
        self.assertTrue(connect["slot_data"])
        self.assertEqual(self.ctx.auth_status, AuthStatus.PENDING)
        self.assertEqual(self.ctx.bizhawk_ctx.connection_status, ConnectionStatus.NOT_CONNECTED)
        self.assertIsNone(self.ctx.client_handler)

        slot_data = {"star_coin_gate_gap": 4}
        with patch("Utils.persistent_load", return_value={}), patch("Utils.persistent_store"):
            await process_server_cmd(self.ctx, {
                "cmd": "Connected", "team": 0, "slot": 1, "slot_data": slot_data,
                "slot_info": {"1": NetworkSlot("lem", self.ctx.game, SlotType.player)},
                "players": [(0, 1, "lem", "lem")],
                "missing_locations": [LOCATION_TABLE["World 1-1 Goal"]], "checked_locations": [],
            })
            starting_key = NetworkItem(ITEM_TABLE["Grassland Tower Key"][0], -2, 0, 1)
            await process_server_cmd(self.ctx, {"cmd": "ReceivedItems", "index": 0, "items": [starting_key]})
            later_item = NetworkItem(ITEM_TABLE["Fire Flower"][0], 234, 2, 0)
            await process_server_cmd(self.ctx, {"cmd": "ReceivedItems", "index": 1, "items": [later_item]})

        self.assertEqual(self.ctx.auth_status, AuthStatus.AUTHENTICATED)
        self.assertIs(self.ctx.slot_data, slot_data)
        self.assertEqual(self.ctx.items_received, [starting_key, later_item])
        self.assertEqual(self.handler._items_received_index, 1)
        self.assertEqual(self.handler._session_identity, ("early-connect-test", 0, 1))
        self.assertEqual(self.handler._star_coin_gate_gap, 4)
        self.assertFalse(self.handler._awaiting_item_history)
        self.assertIsNone(self.ctx.client_handler)

        with patch("worlds._bizhawk.read", AsyncMock(return_value=[ram.ROM_GAME_CODE])):
            self.assertTrue(await self.handler.validate_rom(self.ctx))
        self.assertEqual(self.ctx.items_received, [starting_key, later_item])
        self.assertEqual(self.handler._items_received_index, 1)

    async def test_reconnect_resets_auth_without_emulator(self):
        self.ctx.auth_status = AuthStatus.AUTHENTICATED
        self.ctx.username = "lem"
        self.ctx.slot_data = {"star_coin_gate_gap": 4}
        await self.ctx.connection_closed()
        self.assertEqual(self.ctx.auth_status, AuthStatus.NOT_AUTHENTICATED)
        self.assertIsNone(self.ctx.slot_data)

        self.open_connection()
        await self.room_info()
        self.assertEqual(self.ctx.auth, "lem")
        self.assertEqual(self.ctx.auth_status, AuthStatus.PENDING)

    async def test_watcher_cannot_send_duplicate_login(self):
        self.ctx.auth = "lem"
        self.ctx.server_task = asyncio.current_task()
        await asyncio.create_task(self.ctx.server_auth())
        self.ctx.send_msgs.assert_not_awaited()
        await self.room_info()
        await self.ctx.server_auth()
        connect_packets = [
            message for call in self.ctx.send_msgs.await_args_list for message in call.args[0]
            if message["cmd"] == "Connect"
        ]
        self.assertEqual(len(connect_packets), 1)


class TestWatcherConnection(IsolatedAsyncioTestCase):
    async def test_rotated_castle_block_respects_existing_seed_checks(self):
        for block, upright, rotated, legacy in (
            (4, (19, -44), (12, -41), 0xE543EE),
            (13, (92, -11), (163, -38), 0xE543EF),
            (15, (120, -9), (135, -40), 0xE543F0),
        ):
            original = LOCATION_TABLE[f"World 8-Bowser's Castle Blocksanity Block {block}"]
            for has_legacy_check in (False, True):
                for rotated_first in (False, True):
                    with self.subTest(block=block, has_legacy_check=has_legacy_check, rotated_first=rotated_first):
                        client = NSMBDSClient()
                        ctx = SimpleNamespace(
                            bizhawk_ctx=NSMBDSBizHawkContext(),
                            server=SimpleNamespace(socket=SimpleNamespace(open=True, closed=False)),
                            slot_data={"blocksanity": True},
                            send_msgs=AsyncMock(),
                        )
                        client._active_location_set_known = True
                        client._active_locations = {original, legacy} if has_legacy_check else {original}
                        hits = (rotated, upright) if rotated_first else (upright, rotated)

                        acknowledge = AsyncMock(return_value=True)
                        with patch("worlds._bizhawk.guarded_write", acknowledge):
                            for sequence, (x, y) in enumerate(hits, start=1):
                                mailbox = [
                                    bytes([sequence]), bytes([ram.AP_EVENT_TYPE_BLOCK_BUMP]),
                                    *(struct.pack("<i", value) for value in (7, 22, 173, x, y)),
                                    bytes([sequence - 1]), bytes([sequence]),
                                ]
                                pending_checks = []
                                with patch("worlds._bizhawk.read", AsyncMock(return_value=mailbox)):
                                    await client._detect_and_send_block_check(ctx, pending_checks)
                                await client._submit_pending_mailbox_checks(ctx, pending_checks)

                        expected = [original, legacy] if has_legacy_check else [original]
                        if rotated_first:
                            expected.reverse()
                        self.assertEqual(
                            [call.args[0] for call in ctx.send_msgs.await_args_list],
                            [[{"cmd": "LocationChecks", "locations": [location]}] for location in expected],
                        )
                        self.assertEqual(acknowledge.await_count, 2)

    def watcher_fixture(self):
        client = NSMBDSClient()
        ctx = SimpleNamespace(
            bizhawk_ctx=NSMBDSBizHawkContext(),
            server=SimpleNamespace(socket=SimpleNamespace(open=True, closed=False)),
            slot=1, slot_data={"red_coin_checks": True},
            send_msgs=AsyncMock(), observe_bridge=Mock(),
        )
        # Keep the real watcher scheduler, Red Coin read, submission and ACK.
        # Other features are isolated so a socket reset has one clear trigger.
        for name in (
            "_sync_emulator_feed", "_sync_star_coin_tracking",
            "_sync_native_block_configuration", "_read_level_data",
            "_apply_pending_items", "_sync_death_link", "_detect_and_send_block_check",
            "_detect_and_send_locations", "_handle_death_link", "_apply_pending_timer_drains",
            "_apply_pending_starman_buffs", "_apply_pending_filler_bonuses",
            "_apply_pending_speed_traps", "_publish_next_ap_notification",
            "_flush_emulator_feed", "_detect_and_store_gate_purchases",
            "_reconcile_overworld_state", "_send_goal_if_complete",
            "_sync_gate_purchase_storage", "_initialize_bonus_mailbox",
            "_sync_poptracker_world", "_sync_powerup_licenses",
        ):
            setattr(client, name, AsyncMock())
        client._sync_native_block_configuration.return_value = True
        client._poll_minigames = AsyncMock(return_value=False)
        data = bytearray(ram.LOCATION_DATA_SNAPSHOT_SIZE)
        for offset in ram.LEVEL_DATA_WORLD_HEADER_OFFSETS:
            data[offset] = ram.LEVEL_DATA_WORLD_HEADER_VALUE
        client._read_level_data.return_value = bytes(data)
        client._active_location_set_known = True
        client._active_locations = {LOCATION_TABLE["World 1-1 Red Coin Challenge"]}
        return client, ctx

    async def test_goal_detection_uses_the_current_validated_snapshot(self):
        client, ctx = self.watcher_fixture()
        client._detect_and_send_red_coin_challenge = AsyncMock()
        await client.game_watcher(ctx)
        client._send_goal_if_complete.assert_awaited_once_with(
            ctx, client._read_level_data.return_value
        )

    async def test_windows_socket_reset_stops_pass_and_red_coin_retries(self):
        client, ctx = self.watcher_fixture()
        reader = SimpleNamespace(readline=AsyncMock(side_effect=ConnectionResetError(64, "Connection lost")))
        writer = SimpleNamespace(write=Mock(), drain=AsyncMock(), close=Mock())
        ctx.bizhawk_ctx.streams = (reader, writer)
        ctx.bizhawk_ctx.connection_status = ConnectionStatus.CONNECTED

        with self.assertLogs("NSMBDS", level="INFO") as logs:
            await client.game_watcher(ctx)
        writer.close.assert_called_once()
        self.assertIsNone(ctx.bizhawk_ctx.streams)
        self.assertEqual(ctx.bizhawk_ctx.connection_status, ConnectionStatus.NOT_CONNECTED)
        client._detect_and_send_block_check.assert_not_awaited()
        # DeathLink observes life loss before item delivery and Red Coin reads.
        client._handle_death_link.assert_awaited_once_with(ctx)
        client._apply_pending_timer_drains.assert_not_awaited()
        ctx.send_msgs.assert_not_awaited()
        ctx.observe_bridge.assert_called_once()
        self.assertEqual(len(logs.records), 1)
        self.assertIn("BizHawk connection lost", logs.output[0])
        self.assertIsNone(logs.records[0].exc_info)
        self.assertFalse(client._sent_locations)

        mailbox = [
            bytes([12]), bytes([ram.AP_EVENT_TYPE_RED_COIN_COMPLETE]),
            struct.pack("<I", 0), struct.pack("<I", 1), struct.pack("<I", 0),
            struct.pack("<i", 50), bytes([1]), bytes([11]), bytes([12]),
        ]
        with patch("worlds._bizhawk.read", AsyncMock(return_value=mailbox)), \
                patch("worlds._bizhawk.guarded_write", AsyncMock(return_value=True)) as acknowledge:
            await client.game_watcher(ctx)
        location_id = LOCATION_TABLE["World 1-1 Red Coin Challenge"]
        ctx.send_msgs.assert_awaited_once_with([{"cmd": "LocationChecks", "locations": [location_id]}])
        self.assertIn(location_id, client._sent_locations)
        self.assertEqual(acknowledge.await_args.args[1], [
            (ram.ADDR_AP_RED_COIN_EVENT_ACK_SEQUENCE, [12], ram.MEMORY_DOMAIN),
        ])
        client._detect_and_send_block_check.assert_awaited_once()
        self.assertEqual(client._handle_death_link.await_count, 2)

    async def test_connection_timeout_is_not_reported_as_gameplay_stall(self):
        client = NSMBDSClient()
        ctx = SimpleNamespace(observe_bridge=Mock())

        async def run(_ctx):
            await client._run_watcher_operation(
                "Red Coin detection", AsyncMock(side_effect=RequestFailedError("Connection timed out"))()
            )

        client._run_game_watcher = run
        with patch("worlds.nsmbds.client.perf_counter", side_effect=[0, 0, 5, 5, 5]), \
                self.assertLogs("NSMBDS", level="INFO") as logs:
            await client.game_watcher(ctx)
        self.assertEqual(len(logs.records), 1)
        self.assertIn("Connection timed out", logs.output[0])
        self.assertFalse(client._watcher_slow_log_times)

    async def test_generic_connector_reports_required_lua_script_and_can_recover(self):
        client, ctx = self.watcher_fixture()
        # Exercise the real feed request, transport and Core error grouping.
        del client._sync_emulator_feed
        client._detect_and_send_red_coin_challenge = AsyncMock()
        reader = SimpleNamespace(readline=AsyncMock(return_value=json.dumps([
            {"type": "ERROR", "err": "Unknown command: NSMBDS_FEED_CONFIG"},
        ]).encode() + b"\n"))
        writer = SimpleNamespace(write=Mock(), drain=AsyncMock(), close=Mock())
        ctx.bizhawk_ctx.streams = (reader, writer)
        ctx.bizhawk_ctx.connection_status = ConnectionStatus.CONNECTED

        with patch("worlds.nsmbds.client.features.emulator_feed.emulator_feed_config",
                   return_value=SimpleNamespace(enabled=True, width=300, position="bottom_left", fade_seconds=5)), \
                self.assertLogs("NSMBDS", level="ERROR") as logs:
            await client.game_watcher(ctx)
            await client.game_watcher(ctx)
        self.assertEqual(len(logs.records), 1)
        self.assertIsNone(logs.records[0].exc_info)
        for text in ("Wrong or outdated", "NSMBDS_FEED_CONFIG", "nsmbds_bizhawk_bootstrap.lua"):
            self.assertIn(text, logs.output[0])
        ctx.observe_bridge.assert_called_with("ERROR", "NSMBDS_FEED_CONFIG", "_IncompatibleLuaScriptError")
        client._poll_minigames.assert_not_awaited()
        client._apply_pending_items.assert_not_awaited()
        self.assertIsNone(client._emulator_feed_config_sent)

        # The next watcher pass resumes after the user replaces the Lua script.
        client._sync_emulator_feed = AsyncMock()
        await client.game_watcher(ctx)
        client._poll_minigames.assert_awaited_once()
        client._apply_pending_items.assert_awaited_once()

    async def test_other_unsupported_nsmbds_commands_stop_the_watcher(self):
        errors = [ConnectorError("Unknown command: NSMBDS_STAR_COIN_TRACKING")]
        if sys.version_info >= (3, 11):
            errors.append(ExceptionGroup("Connector errors", [
                ExceptionGroup("Nested errors", [ConnectorError("Unknown command: NSMBDS_ITEM_WRITE")]),
            ]))
        for error in errors:
            with self.subTest(error=error):
                client, ctx = self.watcher_fixture()
                client._sync_emulator_feed.side_effect = error
                with self.assertLogs("NSMBDS", level="ERROR") as logs:
                    await client.game_watcher(ctx)
                self.assertIn("nsmbds_bizhawk_bootstrap.lua", logs.output[0])
                self.assertIsNone(logs.records[0].exc_info)
                client._poll_minigames.assert_not_awaited()

    async def test_other_connector_errors_keep_their_tracebacks(self):
        errors = [ConnectorError("Unknown command: READ"), ConnectorError("Lua runtime failed")]
        if sys.version_info >= (3, 11):
            errors.append(ExceptionGroup("Connector errors", [
                ConnectorError("Unknown command: NSMBDS_ITEM_WRITE"), ConnectorError("Lua runtime failed"),
            ]))
        for error in errors:
            with self.subTest(error=error):
                client = NSMBDSClient()
                with self.assertLogs("NSMBDS", level="ERROR") as logs:
                    await client._run_watcher_operation("item application", AsyncMock(side_effect=error)())
                self.assertIn("item application failed", logs.output[0])
                self.assertIsNotNone(logs.records[0].exc_info)

    async def test_read_helpers_propagate_connection_failures(self):
        client = NSMBDSClient()
        ctx = SimpleNamespace(bizhawk_ctx=NSMBDSBizHawkContext())
        for error in (NotConnectedError, RequestFailedError):
            for read_state in (client._read_level_data, client._read_lives_and_timer):
                with self.subTest(error=error.__name__, reader=read_state.__name__), \
                        patch("worlds._bizhawk.read", AsyncMock(side_effect=error("Connection lost"))):
                    with self.assertRaises(error):
                        await read_state(ctx)

    async def test_disconnect_does_not_create_later_maintenance_coroutines(self):
        for failed, skipped in (
            ("_handle_death_link", "_apply_pending_timer_drains"),
            ("_detect_and_store_gate_purchases", "_reconcile_overworld_state"),
        ):
            with self.subTest(operation=failed):
                client, ctx = self.watcher_fixture()
                client._detect_and_send_red_coin_challenge = AsyncMock()
                getattr(client, failed).side_effect = NotConnectedError("Connection lost")
                with self.assertLogs("NSMBDS", level="INFO"):
                    await client.game_watcher(ctx)
                getattr(client, skipped).assert_not_called()

    async def test_unexpected_feature_errors_still_have_tracebacks(self):
        client = NSMBDSClient()
        with self.assertLogs("NSMBDS", level="ERROR") as logs:
            result = await client._run_watcher_operation(
                "Red Coin detection", AsyncMock(side_effect=ValueError("Invalid event"))()
            )
        self.assertIsNone(result)
        self.assertIsNotNone(logs.records[0].exc_info)
        self.assertIn("Invalid event", logs.output[0])

    async def test_item_disconnect_preserves_cursor_and_transaction(self):
        client = NSMBDSClient()
        item_id = ITEM_TABLE["Coin Bundle"][0]
        ctx = SimpleNamespace(items_received=[SimpleNamespace(item=item_id)] * 2)
        client._missing_powerup_license = Mock(return_value=None)
        client._persist_item_cursor = Mock(return_value=True)
        client._queue_item_receipt = Mock()
        pending = {"owner": "network", "item_id": item_id}

        async def apply(_ctx, _item_id):
            if client._items_received_index == 0:
                return True
            client._pending_item_transaction = pending
            raise RequestFailedError("Connection closed before ACK")

        client._apply_item = AsyncMock(side_effect=apply)
        with self.assertRaises(RequestFailedError):
            await client._apply_pending_items(ctx)
        self.assertEqual(client._items_received_index, 1)
        self.assertIs(client._pending_item_transaction, pending)
        self.assertFalse(client._deferred_item_ids)
        client._persist_item_cursor.assert_called_once()
        client._queue_item_receipt.assert_called_once_with(item_id)

        client._apply_item = AsyncMock(return_value=True)
        await client._apply_pending_items(ctx)
        self.assertEqual(client._items_received_index, 2)
        self.assertIsNone(client._pending_item_transaction)

    async def test_deferred_disconnect_preserves_queue_and_selection(self):
        client = NSMBDSClient()
        item_id = ITEM_TABLE["Mushroom"][0]
        pending = {"owner": "deferred", "item_id": item_id}
        client._deferred_item_ids = [item_id, item_id]
        client._next_powerup_id = item_id
        client._next_powerup_mode = "manual"
        client._pending_item_transaction = pending
        client._persist_item_cursor = Mock(return_value=True)
        client._apply_item = AsyncMock(side_effect=NotConnectedError("Connection lost"))
        with self.assertRaises(NotConnectedError):
            await client._retry_one_deferred_item(SimpleNamespace())
        self.assertEqual(client._deferred_item_ids, [item_id, item_id])
        self.assertEqual(client._next_powerup_id, item_id)
        self.assertIs(client._pending_item_transaction, pending)
        client._persist_item_cursor.assert_called_once()
