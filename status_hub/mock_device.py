"""Loopback-only simulator. Never use on a live controller."""
import argparse
import time

from client import Client
from fsm import LAYOUT

DEVICES = ("so101", "dobot", "turtlebot3", "conveyor", "jetson")


def camera_result(step, label, fixed=None, top=None):
    import vision
    if fixed is None:
        fixed = vision.sample(label)
    if step["phase"] == "CLASSIFY":
        return vision.classify(fixed)
    if top is None:
        top = vision.sample(label)
    result = vision.match_views(fixed, top, step["context"]["target"])
    if result["detected"]:
        # Synthetic coordinates for protocol tests only, NOT camera calibration.
        result.update(frame="mock_only", xyz=[1, 2, 3])
    return result


def action(step, label, fixed, top):
    phase = step["phase"]
    if phase in ("CLASSIFY", "REDETECT"):
        return camera_result(step, label, fixed, top)
    if phase in ("TO_CAMERA", "SORT"):
        return dict(arrived=True)
    if phase in ("DOCK", "DELIVER", "RETURN"):
        if phase == "DELIVER":
            station = LAYOUT["stations"][step["context"]["destination"]]
        else:
            station = LAYOUT["home" if phase == "RETURN" else "handoff"]
        return dict(arrived=True, stationary=True, station=station)
    if phase == "PICK":
        return dict(holding=True)
    if phase == "PLACE":
        return dict(released=True)
    if phase == "FEED":
        return {}
    raise ValueError("unknown_phase")


def run_device(device, port, label="red", stop=None, fixed=None, top=None, delay=0.25):
    if device == "jetson":
        import vision  # load before advertising readiness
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
                result = action(step, label, fixed, top)
                time.sleep(delay)
                if hub.request(op="status")["fsm"]["step_id"] != last:
                    continue
                after = hub.finish(step, success=True, **result)
                state = "holding" if phase == "PICK" else "done"
                if after["phase"] == "FAULT":
                    state = "stopped"
                heartbeat = time.monotonic()
            if time.monotonic() - heartbeat >= 0.5:
                hub.report(device, state, job)
                heartbeat = time.monotonic()
            time.sleep(0.03)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("device", choices=DEVICES)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--sample", choices=["red", "blue", "mixed", "empty"], default="red")
    parser.add_argument("--fixed", help="Fixed camera still image")
    parser.add_argument("--top", help="Top camera still image")
    args = parser.parse_args()
    if args.fixed or args.top:
        from vision import frames
        if args.device != "jetson" or not (args.fixed and args.top):
            parser.error("Jetson requires both --fixed and --top for paired images")
        run_device(args.device, args.port, fixed=next(frames(args.fixed)), top=next(frames(args.top)))
    else:
        run_device(args.device, args.port, args.sample)
