import asyncio
from contextlib import ExitStack
import json
import unittest
from unittest.mock import patch

from client import Client, format_table
from server import DEVICES, Registry, start


class HubTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.registry = Registry()
        self.server = await start("127.0.0.1", 0, self.registry)
        self.port = self.server.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.server.close()
        await self.server.wait_closed()

    async def test_four_clients(self):
        def exercise():
            with ExitStack() as stack:
                clients = {d: stack.enter_context(Client("127.0.0.1", self.port)) for d in DEVICES}
                for d, c in clients.items():
                    c.report(d, "ready", "작업1")
                for c in clients.values():
                    result = c.get()
                    self.assertEqual(set(result), set(DEVICES))
                    for r in result.values():
                        self.assertEqual(r["connection"], "online")
                        self.assertEqual(r["last_report"], {"state": "ready", "job_id": "작업1"})
                clients["so101"].report("so101", "error", "작업1")
                self.assertEqual(clients["dobot"].get("so101")["so101"]["last_report"]["state"], "error")
                with self.assertRaisesRegex(ValueError, "device_mismatch"):
                    clients["dobot"].report("so101", "ready")
                with Client("127.0.0.1", self.port) as other:
                    with self.assertRaisesRegex(ValueError, "device_in_use"):
                        other.report("dobot", "idle")
                    with self.assertRaisesRegex(ValueError, "invalid_state"):
                        other.report("dobot", "bad")
                    with self.assertRaisesRegex(ValueError, "invalid_device"):
                        other.get("unknown")
        await asyncio.to_thread(exercise)

    async def test_table(self):
        def exercise():
            with Client("127.0.0.1", self.port) as c:
                c.report("dobot", "busy", "작업1")
                rows = c.table()["message"]
                self.assertEqual([r["device"] for r in rows], list(DEVICES))
                self.assertEqual(rows[1]["job_id"], "작업1")
                self.assertIsNone(rows[0]["state"])
                self.assertIn("작업1", format_table(rows))
                self.assertEqual(len(c.table("dobot", "so101")["message"]), 2)
                with self.assertRaisesRegex(ValueError, "invalid_selection"):
                    c.table("other")
        await asyncio.to_thread(exercise)

    async def test_framing_and_disconnect(self):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        writer.write(b'bad\n{"op":"rep')
        await writer.drain()
        self.assertEqual(json.loads(await reader.readline())["error"], "invalid_json")
        writer.write(b'ort","device":"dobot","state":"busy","request_id":"a"}\n'
                     b'{"op":"get","request_id":"b"}\n')
        self.assertEqual(json.loads(await reader.readline())["request_id"], "a")
        self.assertEqual(json.loads(await reader.readline())["request_id"], "b")
        writer.close()
        await writer.wait_closed()
        for _ in range(50):
            if self.registry.handle(object(), {"op": "get"})["dobot"]["connection"] == "offline":
                break
            await asyncio.sleep(.01)
        else:
            self.fail("disconnect not detected")
        self.registry.handle(object(), {"op": "report", "device": "dobot", "state": "ready"})

    async def test_timeout_and_takeover(self):
        old, new = object(), object()
        report = {"op": "report", "device": "conveyor", "state": "done"}
        with patch("server.time", autospec=True) as clock:
            clock.monotonic.return_value = 100
            self.registry.handle(old, report)
            clock.monotonic.return_value = 106
            self.assertIsNone(self.registry.table(["conveyor"])[0]["state"])
            self.assertEqual(self.registry.handle(old, {"op": "get"})["conveyor"]["connection"], "stale")
            self.registry.handle(new, dict(report, state="idle"))
            self.registry.disconnect(old)
            self.assertEqual(self.registry.handle(new, {"op": "get"})["conveyor"]["connection"], "online")
