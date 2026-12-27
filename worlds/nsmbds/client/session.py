"""Server login for the dedicated NSMBDS client, independent of BizHawk."""

import asyncio

from CommonClient import CommonContext
from worlds._bizhawk.context import AuthStatus, BizHawkClientContext

from . import NSMBDSClient, NSMBDS_ITEMS_HANDLING


class NSMBDSServerContext(BizHawkClientContext):
    game = NSMBDSClient.server_game
    items_handling = NSMBDS_ITEMS_HANDLING

    def __init__(self, server_address: str | None, password: str | None, handler: NSMBDSClient):
        super().__init__(server_address, password)
        self._network_handler = handler

    async def server_auth(self, password_requested: bool = False) -> None:
        # Core handles RoomInfo and password retries on the server task. Skip
        # the generic BizHawk watcher's attempt to authenticate on ROM detection.
        if self.server_task is not None and asyncio.current_task() is not self.server_task:
            return
        server = self.server
        if server is None or server.socket.closed or not any(self.server_version):
            return
        if self.auth_status in (AuthStatus.NEED_INFO, AuthStatus.AUTHENTICATED):
            return
        if self.auth_status == AuthStatus.PENDING and (not password_requested or self.password):
            return

        self.password_requested = password_requested
        self.auth_status = AuthStatus.NEED_INFO
        try:
            await self.get_username()
            if self.server is not server or server.socket.closed:
                return
            await CommonContext.server_auth(self, password_requested)
            if self.server is server and not server.socket.closed:
                self.auth_status = AuthStatus.PENDING
                await self.send_connect()
        finally:
            if self.server is server and self.auth_status == AuthStatus.NEED_INFO:
                self.auth_status = AuthStatus.NOT_AUTHENTICATED

    def on_package(self, cmd, args):
        if cmd == "RoomInfo":
            self.server_seed_name = args.get("seed_name")
        super().on_package(cmd, args)
        if self.client_handler is None:
            # Keep slot state and item history on the same registered handler
            # that Core will select after it verifies the ROM.
            self._network_handler.on_package(self, cmd, args)

    async def connection_closed(self):
        self.auth_status = AuthStatus.NOT_AUTHENTICATED
        self.server_seed_name = None
        self.slot_data = None
        await super().connection_closed()
