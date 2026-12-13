"""Simulated devices only. Never connect this demo to a live equipment server."""
import argparse
from contextlib import ExitStack
import time

from client import Client

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    states = {"dobot": "busy", "conveyor": "ready", "turtlebot3": "idle", "so101": "ready"}
    with ExitStack() as stack:
        clients = {d: stack.enter_context(Client("127.0.0.1", args.port)) for d in states}
        try:
            while True:
                for device, client in clients.items():
                    client.report(device, states[device], "demo-1")
                for device, client in clients.items():
                    print(device, {d: r["last_report"] for d, r in client.get().items() if d != device}, flush=True)
                time.sleep(2)
        except KeyboardInterrupt:
            pass
