"""Isolated loopback integration test with five independent polling clients."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import threading
import time

from client import Client
from fsm import Process
from mock_device import DEVICES, run_device
from plan import approve
from server import Registry, start


def exercise(port, label, emit):
    stop = threading.Event()
    history = []
    with ThreadPoolExecutor(max_workers=5) as pool, Client("127.0.0.1", port) as hub:
        workers = [pool.submit(run_device, d, port, label, stop) for d in DEVICES]
        try:
            for mode in ("basic", "advanced"):
                deadline = time.monotonic() + 15
                while not all(r["state"] == "ready" for r in hub.table()["message"]):
                    for worker in workers:
                        if worker.done():
                            worker.result()
                    if time.monotonic() > deadline:
                        raise TimeoutError("devices_not_ready")
                    time.sleep(.05)
                if mode == "basic":
                    hub.request(op="start", mode=mode)
                else:
                    text = "파란 공을 작업대 2로 옮겨" if label == "blue" else "빨간 블록을 작업대 1로 옮겨"
                    approve(hub, text, ask=lambda _: "승인")  # isolated simulation only
                while True:
                    reply = hub.table()
                    fsm = reply["fsm"]
                    arm = next(row for row in reply["message"] if row["device"] == "so101")
                    if not history or history[-1]["phase"] != fsm["phase"]:
                        history.append(fsm)
                        emit(mode, fsm["phase"], fsm["context"].get("destination"), arm["state"], fsm["reason"])
                    if fsm["phase"] == "FAULT":
                        return history
                    if fsm["phase"] == "COMPLETE":
                        break
                    if time.monotonic() > deadline:
                        raise TimeoutError("cycle_incomplete")
                    time.sleep(.02)
        finally:
            stop.set()
        for worker in workers:
            worker.result()
    return history


async def run(label="blue", emit=print):
    registry = Registry(process=Process())
    async with await start("127.0.0.1", 0, registry) as server:
        return await asyncio.to_thread(exercise, server.sockets[0].getsockname()[1], label, emit)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", choices=["red", "blue", "mixed", "empty"], default="blue")
    args = parser.parse_args()
    result = asyncio.run(run(args.sample))
    if result[-1]["phase"] != "COMPLETE":
        raise SystemExit(1)
