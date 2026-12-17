import argparse
import time

from client import Client
from cell import DeviceTwin, BLOCK

DEVICES = ("so101", "dobot", "turtlebot3", "conveyor", "jetson")


def camera_result(step, label, fixed=None, top=None):
    import vision
    if step["context"]["mode"]=="select" and fixed is None:
        import random
        from fsm import COLORS
        sequence=label.split(",")
        index=step["context"]["rejected"]
        label=random.choice(COLORS) if label=="random" else sequence[index%len(sequence)]
    if fixed is None:
        fixed = vision.sample(label)
    if step["phase"] == "CLASSIFY":
        return vision.classify(fixed)
    if top is None:
        top = vision.sample(label)
    result = vision.match_views(fixed, top, step["context"]["target"])
    if result["detected"]:
        result.update(frame="mock_only", xyz=[1, 2, 3])
    return result


def run_device(device, port, label="red", stop=None, fixed=None, top=None, delay=0.25, obstacles=(),camera=None):
    twin = DeviceTwin(obstacles)
    if device == "jetson":
        import vision
    with Client("127.0.0.1", port) as hub:
        hub.report(device, "ready")
        state, job, last = "ready", None, None
        heartbeat = time.monotonic()
        while stop is None or not stop.is_set():
            step = hub.request(op="status")["fsm"]
            phase = step["phase"]
            if phase == "FAULT":
                state = "stopped"
            elif phase in ("IDLE", "COMPLETE"):
                state, job = "ready", None
            elif step["device"] == device and step["step_id"] != last:
                job, last = step["job_id"], step["step_id"]
                hub.report(device, "busy", job)
                if device=="jetson" and camera and phase=="CLASSIFY":
                    result=camera(step,label)
                else:
                    result = camera_result(step, label, fixed, top) if device == "jetson" else twin.act(step)
                time.sleep(delay)
                if hub.request(op="status")["fsm"]["step_id"] != last:
                    continue
                after = hub.finish(step, success=True, **result)
                state = "holding" if phase == "PICK" else "done"
                if after["phase"] == "FAULT":
                    state = "stopped"
                heartbeat = time.monotonic()
            if time.monotonic() - heartbeat >= 0.5:
                if state=="holding" and twin.arm.tick() is None:
                    state="error"
                hub.report(device, state, job)
                heartbeat = time.monotonic()
            time.sleep(0.03)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("device", choices=DEVICES)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--sample", default="red")
    parser.add_argument("--fixed", help="Fixed camera still image")
    parser.add_argument("--top", help="Top camera still image")
    parser.add_argument("--detour", action="store_true")
    args = parser.parse_args()
    if args.fixed or args.top:
        from vision import frames
        if args.device != "jetson" or not (args.fixed and args.top):
            parser.error("Jetson requires both --fixed and --top for paired images")
        run_device(args.device, args.port, fixed=next(frames(args.fixed)), top=next(frames(args.top)))
    else:
        run_device(args.device, args.port, args.sample, obstacles=(BLOCK,) if args.detour else ())
