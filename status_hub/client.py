import argparse
import os
import json
import socket
import unicodedata
import uuid


class Client:
    def __init__(self, host, port=8765):
        self.sock = socket.create_connection((host, port), timeout=3)
        self.reader = self.sock.makefile("rb")
        if os.environ.get("FACTORY_FIELD_KEY"):
            try:
                if self.request(op="field_hello").get("protocol")!="factory-field-2":
                    raise ValueError("wrong_field_server")
            except Exception:
                self.__exit__(None,None,None)
                raise

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.reader.close()
        self.sock.close()

    def request(self, **msg):
        if os.environ.get("FACTORY_FIELD_KEY"):
            msg["field_key"]=os.environ["FACTORY_FIELD_KEY"]
            msg["profile"]=os.environ.get("FACTORY_FIELD_PROFILE")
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
        return reply["devices"] if msg["op"] in ("get", "report") else reply

    def finish(self, step, **result):
        return self.request(op="finish", device=step["device"], step_id=step["step_id"],
                            job_id=step["job_id"], result=result)["fsm"]

    def table(self, *devices):
        return self.request(op="table", message=list(devices))

    def report(self, device, state, job_id=None):
        return self.request(op="report", device=device, state=state, job_id=job_id)

    def get(self, device=None):
        return self.request(op="get", **({} if device is None else {"device": device}))


def format_table(rows):
    def width(text):
        return sum(0 if unicodedata.combining(c) else
                   2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)

    keys = ("device", "connection", "state", "job_id", "age_ms")
    lines = [["장비", "연결", "상태", "작업 ID", "갱신 후(ms)"]]
    lines.extend([str(row[k]) if row[k] is not None else "-" for k in keys] for row in rows)
    widths = [max(map(width, col)) for col in zip(*lines)]
    rendered = [" | ".join(v + " " * (w - width(v)) for v, w in zip(line, widths))
                for line in lines]
    rendered.insert(1, "-+-".join("-" * w for w in widths))
    return "\n".join(rendered)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("host")
    parser.add_argument("devices", nargs="*")
    parser.add_argument("--json", action="store_true", help="print the full JSON table response")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with Client(args.host, args.port) as client:
        reply = client.table(*args.devices)
        print(json.dumps(reply, indent=2, ensure_ascii=False) if args.json
              else format_table(reply["message"]))
        if not args.json and "fsm" in reply:
            print("FSM", json.dumps(reply["fsm"], ensure_ascii=False))
