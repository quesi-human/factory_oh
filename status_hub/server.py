import argparse
import asyncio
import json
import time
from fsm import Process

DEVICES = ("so101", "dobot", "conveyor", "turtlebot3")
STATES = ("idle", "ready", "busy", "done", "error", "stopped", "holding")
LIMIT = 4096


class Registry:
    def __init__(self, ttl=6, process=None):
        self.ttl = ttl
        self.records = {}
        self.process = process
        self.devices = DEVICES + ("jetson",) if process else DEVICES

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
        if not isinstance(selection, list) or any(d not in self.devices for d in selection):
            raise ValueError("invalid_selection")
        now = time.monotonic()
        rows = []
        for device in self.devices:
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
                if self.process and self.process.active:
                    self.process.fault(device + "/offline")

    def tick(self):
        if self.process and self.process.active:
            self.process.check(self.table([]), time.monotonic())

    def dispatch(self, session, msg):
        self.tick()
        op = msg.get("op")
        if op == "table":
            reply = {"message": self.table(msg.get("message", []))}
            if self.process and self.process.objects:
                reply["objects"]=[item.copy() for item in self.process.objects]
        elif op in ("get", "report"):
            reply = {"devices": self.handle(session, msg)}
            self.tick()
        elif self.process and op in ("start", "finish", "abort", "reset", "status","clear_end"):
            reply = {}
            p = self.process
            if op == "start":
                p.begin(msg, self.table([]), time.monotonic())
            elif op == "clear_end":
                if (not p.retained or self.records.get("conveyor",(None,))[0] is not session
                        or msg.get("job_id")!=p.job_id or msg.get("empty") is not True):
                    raise ValueError("empty_end_unconfirmed")
                p.retained=False
                p.context["retained"]=False
                p.objects[-1]["state"]="removed"
            elif op == "finish":
                device = msg.get("device")
                if device not in self.devices or self.records.get(device, (None,))[0] is not session:
                    raise ValueError("not_device_owner")
                if self.records[device][2] != {"state": "busy", "job_id": p.job_id}:
                    raise ValueError("busy_report_required")
                phase = p.phase
                p.complete(msg, time.monotonic())
                if p.phase != "FAULT":
                    state = "holding" if phase == "PICK" else "done"
                    self.records[device] = (session, time.monotonic(), {"state": state, "job_id": p.job_id})
            elif op in ("abort", "reset"):
                if msg.get("job_id") != p.job_id:
                    raise ValueError("wrong_job")
                if op == "abort" and p.active:
                    p.fault("aborted")
                elif op == "reset" and p.phase == "FAULT":
                    self.process = Process(p.timeout,require_station=p.require_station)
                else:
                    raise ValueError("invalid_transition")
        else:
            raise ValueError("invalid_op")
        if self.process:
            reply["fsm"] = self.process.view()
        return reply

    def handle(self, session, msg):
        now = time.monotonic()
        op = msg.get("op")
        device = msg.get("device")
        if op == "get" and "device" not in msg:
            return {d: self.snapshot(d, now) for d in self.devices}
        if device not in self.devices:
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
        if self.process and self.process.active and msg["state"] == "busy":
            if job != self.process.job_id or device != self.process.device:
                raise ValueError("unexpected_busy")
        if msg["state"] == "holding" and device != "so101":
            raise ValueError("invalid_state")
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
                break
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
                        response = {"ok": True, **registry.dispatch(session, msg)}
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
    parser.add_argument("--fsm", action="store_true")
    args = parser.parse_args()
    registry = Registry(process=Process() if args.fsm else None)
    server = await start(args.host, args.port, registry)
    async with server:
        print("Listening:", [s.getsockname() for s in server.sockets], flush=True)
        while True:
            await asyncio.sleep(0.2)
            registry.tick()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
