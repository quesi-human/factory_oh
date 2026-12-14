"""Run an isolated TCP simulation, never connected to a deployed server."""
import asyncio
from contextlib import ExitStack
from client import Client
from server import Registry, start
from fsm import Process


def simulate(port, emit=print):
    with ExitStack() as stack:
        def connect():
            return stack.enter_context(Client("127.0.0.1", port))

        control = connect()
        devices = {r["device"]: connect() for r in control.table()["message"]}
        history = []
        for plan in ({"mode": "basic"}, {"mode": "advanced", "approved": True,
                                         "target": "box-1", "destination": "B"}):
            for name, client in devices.items():
                client.report(name, "ready")
            step = control.request(op="start", **plan)["fsm"]
            emit(plan["mode"], step["job_id"])
            for _ in range(12):
                name, phase = step["device"], step["phase"]
                emit(phase, name, step["context"])
                history.append(phase)
                if phase == "COMPLETE":
                    break
                if phase == "FAULT":
                    raise RuntimeError(step["reason"])
                client = devices[name]
                current = client.table()["fsm"]
                if current != step:
                    raise RuntimeError("step changed")
                client.report(name, "busy", step["job_id"])
                result = {
                    "PICK": {"holding": True}, "PLACE": {"released": True},
                    "TO_CAMERA": {"arrived": True}, "SORT": {"arrived": True},
                    "CLASSIFY": {"color": "red", "confirmed": True},
                    "REDETECT": {"target": "box-1", "detected": True,
                                 "frame": "mock_camera", "xyz": [1, 2, 3]},
                }.get(phase, {})
                if phase in ("DOCK", "DELIVER", "RETURN"):
                    result = {"arrived": True, "stationary": True}
                step = client.finish(step, success=True, **result)
            else:
                raise RuntimeError("cycle incomplete")
        return history


async def run(emit=print):
    registry = Registry(process=Process())
    server = await start("127.0.0.1", 0, registry)
    async with server:
        return await asyncio.to_thread(simulate, server.sockets[0].getsockname()[1], emit)


if __name__ == "__main__":
    asyncio.run(run())
