"""Regression coverage for registry access during WebSocket forwarding."""
import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

from fastapi import WebSocketDisconnect
from websockets.exceptions import ConnectionClosed

# Keep the application logger from creating files at import time.
with patch.dict("sys.modules", {"src.utils.logger": Mock()}):
    from src.core.connection_manager import ConnectionManager


class ForwardingTests(unittest.IsolatedAsyncioTestCase):
    async def test_closed_connections_are_removed_in_both_directions(self):
        for exc_type in (ConnectionClosed, WebSocketDisconnect):
            with self.subTest(error=exc_type):
                manager = ConnectionManager()
                ws = AsyncMock()
                ws.send_text.side_effect = (
                    ConnectionClosed(None, None)
                    if exc_type is ConnectionClosed
                    else WebSocketDisconnect(1006)
                )
                server = await manager.register_mcp_server_connection("agent", ws)
                robot = await manager.register_robot_connection("agent", ws)
                self.assertFalse(await asyncio.wait_for(
                    manager.forward_to_mcp_server("agent", server, {}), timeout=1
                ))
                self.assertNotIn("agent", manager.mcp_server_connections)
                self.assertFalse(await asyncio.wait_for(
                    manager.forward_to_robot_by_uuid(robot, {}), timeout=1
                ))
                self.assertNotIn(robot, manager.robot_connections)
                self.assertEqual(ws.send_text.await_count, 2)

    async def test_slow_send_does_not_block_other_connections(self):
        for target in ("server", "robot"):
            with self.subTest(target=target):
                manager = ConnectionManager()
                started, release = asyncio.Event(), asyncio.Event()

                async def slow_send(message):
                    started.set()
                    await release.wait()

                ws = AsyncMock()
                ws.send_text.side_effect = slow_send
                if target == "server":
                    key = await manager.register_mcp_server_connection("agent", ws)
                    forward = manager.forward_to_mcp_server("agent", key, "hello")
                else:
                    key = await manager.register_robot_connection("agent", ws)
                    forward = manager.forward_to_robot_by_uuid(key, "hello")

                task = asyncio.create_task(forward)
                try:
                    await asyncio.wait_for(started.wait(), timeout=1)
                    other = await asyncio.wait_for(
                        manager.register_robot_connection("other", AsyncMock()), timeout=1
                    )
                    await asyncio.wait_for(manager.unregister_robot_connection(other), timeout=1)
                    self.assertFalse(task.done())
                finally:
                    release.set()
                    await asyncio.wait_for(task, timeout=1)
                self.assertTrue(task.result())
                ws.send_text.assert_awaited_once_with("hello")
