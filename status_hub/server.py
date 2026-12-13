"""TCP status registry. Run on a trusted, isolated robot LAN."""
import argparse
import asyncio
import json
import time

DEVICES = ("so101", "dobot", "conveyor", "turtlebot3")
STATES = ("idle", "ready", "busy", "done", "error", "stopped")
LIMIT = 4096


class Registry:
    def __init__(self, ttl=6):
        self.ttl = ttl
        self.records = {}

    def snapshot(self, device, now):
        record = self.records.get(device)
        if not record:
            return {"connection": "offline", "last_report": None, "age_ms": None}
        owner, timestamp, report = record
        age = now - timestamp
        connection = "offline" if owner is None else (
            "stale" if age >= self.ttl else "online")
        return {"connection": connection, "last_report": report, "age_ms": int(age * 1000)}

    def table(self, selection):
        if not isinstance(selection, list) or any(d not in DEVICES for d in selection):
            raise ValueError("invalid_selection")
        now = time.monotonic()
        rows = []
        for device in DEVICES:
            if selection and device not in selection:
                continue
            record = self.snapshot(device, now)
            report = record["last_report"] if record["connection"] == "online" else {}
            rows.append({"device": device, "connection": record["connection"],
                         "state": report.get("state"), "job_id": report.get("job_id"),
                         "age_ms": record["age_ms"]})
        return rows

    def disconnect(self, session):
        for device, (owner, timestamp, report) in self.records.items():
            if owner is session:
                self.records[device] = (None, timestamp, report)

    def handle(self, session, msg):
        # Called without await on one event loop, so updates and reads are atomic.
        now = time.monotonic()
        op = msg.get("op")
        device = msg.get("device")
        if op == "get" and "device" not in msg:
            return {d: self.snapshot(d, now) for d in DEVICES}
        if device not in DEVICES:
            raise ValueError("invalid_device")
        if op == "get":
            return {device: self.snapshot(device, now)}
        if op != "report":
            raise ValueError("invalid_op")
        if msg.get("state") not in STATES:
            raise ValueError("invalid_state")
        job = msg.get("job_id")
        if job is not None and not valid_id(job):
            raise ValueError("invalid_job_id")
        if any(r[0] is session and d != device for d, r in self.records.items()):
            raise ValueError("device_mismatch")
        previous = self.records.get(device)
        if previous and previous[0] is not session and self.snapshot(device, now)["connection"] == "online":
            raise ValueError("device_in_use")
        self.records[device] = (session, now, {"state": msg["state"], "job_id": job})
        return {device: self.snapshot(device, now)}


def valid_id(value):
    return isinstance(value, str) and 0 < len(value) <= 64 and value.isprintable() and bool(value.strip())


async def serve_client(reader, writer, registry):
    session = object()
    try:
        while True:
            try:
                line = await asyncio.wait_for(reader.readline(), timeout=60)
            except ValueError:
                break  # Oversized frame. Close without processing any prefix.
            if not line or not line.endswith(b"\n"):
                break
            request_id = None
            try:
                msg = json.loads(line.decode("utf-8"))
                if not isinstance(msg, dict) or not valid_id(msg.get("request_id")):
                    response = {"ok": False, "error": "invalid_request_id"}
                else:
                    request_id = msg["request_id"]
                    try:
                        if msg.get("op") == "table":
                            response = {"ok": True, "message": registry.table(msg.get("message", []))}
                        else:
                            response = {"ok": True, "devices": registry.handle(session, msg)}
                    except ValueError as exc:
                        response = {"ok": False, "error": str(exc)}
            except (ValueError, RecursionError):
                response = {"ok": False, "error": "invalid_json"}
            response["request_id"] = request_id
            writer.write((json.dumps(response) + "\n").encode())
            await asyncio.wait_for(writer.drain(), timeout=5)
    except (ConnectionError, asyncio.TimeoutError):
        pass
    finally:
        registry.disconnect(session)
        writer.close()


async def start(host, port, registry):
    return await asyncio.start_server(
        lambda r, w: serve_client(r, w, registry), host, port, limit=LIMIT)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = await start(args.host, args.port, Registry())
    async with server:
        print("Listening:", [s.getsockname() for s in server.sockets], flush=True)
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
