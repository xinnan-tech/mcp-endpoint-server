"""A failed robot registration must not trigger cleanup with a missing UUID."""
import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

from fastapi import WebSocketDisconnect

# Avoid initializing global application configuration and log files.
with patch.dict("sys.modules", {"src.utils.config": Mock(), "src.utils.logger": Mock()}):
    import src.server as server


class RobotRegistrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.ws = AsyncMock()
        self.manager = AsyncMock()
        for name, value in (
            ("validate_token_and_get_agent_id", AsyncMock(return_value="agent")),
            ("connection_manager", self.manager),
        ):
            replacement = patch.object(server, name, value)
            replacement.start()
            self.addCleanup(replacement.stop)

    async def test_failed_registration_does_not_unregister(self):
        self.manager.register_robot_connection.side_effect = RuntimeError("failed")
        await server.websocket_robot_endpoint(self.ws)
        self.manager.unregister_robot_connection.assert_not_awaited()

    async def test_cancelled_registration_propagates_cancellation(self):
        self.manager.register_robot_connection.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await server.websocket_robot_endpoint(self.ws)
        self.manager.unregister_robot_connection.assert_not_awaited()

    async def test_disconnect_cleans_up_registered_connection_once(self):
        self.manager.register_robot_connection.return_value = "robot-id"
        self.ws.receive_text.side_effect = WebSocketDisconnect()
        await server.websocket_robot_endpoint(self.ws)
        self.manager.unregister_robot_connection.assert_awaited_once_with("robot-id")
