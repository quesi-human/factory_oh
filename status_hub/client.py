"""One persistent TCP connection per device. Use one caller per Client."""
import argparse
import json
import socket
import uuid


class Client:
    def __init__(self, host, port=8765):
        self.sock = socket.create_connection((host, port), timeout=3)
        self.reader = self.sock.makefile("rb")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.reader.close()
        self.sock.close()

    def request(self, **msg):
        msg["request_id"] = uuid.uuid4().hex
        self.sock.sendall((json.dumps(msg) + "\n").encode())
        line = self.reader.readline(32768)
        if not line.endswith(b"\n"):
            raise ConnectionError("Incomplete server response")
        reply = json.loads(line)
        if reply["request_id"] != msg["request_id"]:
            raise ConnectionError("Response ID mismatch")
        if not reply["ok"]:
            raise ValueError(reply["error"])
        return reply["devices"]

    def report(self, device, state, job_id=None):
        return self.request(op="report", device=device, state=state, job_id=job_id)

    def get(self, device=None):
        return self.request(op="get", **({} if device is None else {"device": device}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("host")
    parser.add_argument("device", nargs="?")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with Client(args.host, args.port) as client:
        print(json.dumps(client.get(args.device), indent=2, ensure_ascii=False))
