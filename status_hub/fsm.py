import math
import uuid
import json
from pathlib import Path

BASIC = (
    ("FEED", "dobot"),
    ("TO_CAMERA", "conveyor"),
    ("CLASSIFY", "jetson"),
    ("SORT", "conveyor"),
    ("DOCK", "turtlebot3"),
    ("PICK", "so101"),
    ("DELIVER", "turtlebot3"),
    ("PLACE", "so101"),
    ("RETURN", "turtlebot3"),
)
ADVANCED = (("DOCK", "turtlebot3"), ("REDETECT", "jetson")) + BASIC[5:]
COLORS = ("red","blue","green","yellow")
SELECT = (("FEED","dobot"),("TO_END","conveyor"),("CLASSIFY","jetson"))
LAYOUT = json.loads(Path(__file__).with_name("layout.json").read_text(encoding="utf-8"))
ROUTES = LAYOUT["routes"]
if set(ROUTES) != {"red", "blue"} or set(ROUTES.values()) != {"A", "B"}:
    raise ValueError("invalid_layout_routes")


def valid_target(value):
    return isinstance(value, str) and value.isprintable() and 0 < len(value.strip()) <= len(value) <= 64


class Process:
    def __init__(self, timeout=30, require_station=False):
        self.timeout = timeout
        self.require_station = require_station
        self.objects = []
        self.phase = "IDLE"
        self.job_id = self.step_id = self.device = self.reason = None
        self.context = {}
        self.basic_passed = False
        self.retained = False

    @property
    def active(self):
        return self.device is not None

    def view(self):
        return dict(phase=self.phase, job_id=self.job_id, step_id=self.step_id,
                    device=self.device, reason=self.reason, context=self.context.copy())

    def begin(self, request, rows, now):
        if self.retained:
            raise ValueError("remove_retained_block_first")
        if self.phase not in ("IDLE", "COMPLETE"):
            raise ValueError("reset_or_finish_first")
        if any(r["connection"] != "online" or r["state"] not in ("idle", "ready") for r in rows):
            raise ValueError("devices_not_ready")
        mode = request.get("mode", "basic")
        context = {"mode": mode}
        if mode == "select":
            color=request.get("color")
            limit=request.get("max_blocks",10)
            destination=request.get("destination")
            if color not in COLORS or type(limit) is not int or not 1 <= limit <= 50:
                raise ValueError("invalid_selection")
            if destination not in (None,"A","B") or request.get("approved") is not True:
                raise ValueError("invalid_destination_or_approval")
            context.update(requested_color=color, rejected=0, max_blocks=limit,
                           destination=destination, belt_speed="slow")
        elif mode == "advanced":
            if not self.basic_passed or request.get("approved") is not True:
                raise ValueError("basic_pass_and_approval_required")
            target, destination = request.get("target"), request.get("destination")
            if not valid_target(target) or destination not in ("A", "B"):
                raise ValueError("invalid_plan")
            context.update(target=target, destination=destination)
        elif mode != "basic":
            raise ValueError("invalid_mode")
        self.steps = {"basic":BASIC,"advanced":ADVANCED,"select":SELECT}[mode]
        self.job_id = uuid.uuid4().hex
        self.objects = []
        self.context = context
        self.index = -1
        self.advance(now)

    def advance(self, now):
        self.index += 1
        if self.index == len(self.steps):
            if self.steps is BASIC:
                self.basic_passed = True
            self.phase = "COMPLETE"
            self.device = self.step_id = None
            return
        self.phase, self.device = self.steps[self.index]
        self.step_id = uuid.uuid4().hex
        self.deadline = now + self.timeout

    def fault(self, reason):
        if self.objects and self.objects[-1]["state"] not in ("ejected","placed","removed"):
            self.objects[-1]["state"]="check_required"
        self.reason = self.phase + "/" + reason
        self.phase = "FAULT"
        self.device = self.step_id = None

    def check(self, rows, now):
        if not self.active:
            return
        if now >= self.deadline:
            self.fault("timeout")
            return
        for row in rows:
            if row["connection"] != "online" or row["state"] in ("error", "stopped"):
                self.fault(row["device"] + "/" + (row["state"] or row["connection"]))
                return
            if row["device"] == "so101" and self.phase in ("DELIVER", "PLACE"):
                allowed = ("holding", "busy") if self.phase == "PLACE" else ("holding",)
                if row["state"] not in allowed or row["job_id"] != self.job_id:
                    self.fault("hold_lost")
                    return

    def complete(self, msg, now):
        if not self.active or (msg.get("device"), msg.get("job_id"), msg.get("step_id")) != (
                self.device, self.job_id, self.step_id):
            raise ValueError("unexpected_completion")
        if now >= self.deadline:
            self.fault("timeout")
            return
        result = msg.get("result", {})
        if not isinstance(result, dict):
            raise ValueError("invalid_result")
        if result.get("success") is not True:
            self.fault("action_failed")
            return
        if self.context["mode"]=="select":
            if self.phase=="FEED":
                if result.get("fed") is not True:
                    return self.fault("feed_unconfirmed")
                object_id=f"{self.job_id}-{len(self.objects)+1:03d}"
                self.context["object_id"]=object_id
                self.objects.append(dict(object_id=object_id,color=None,state="fed"))
            if self.phase=="TO_END" and (result.get("arrived") is not True or result.get("belt_stopped") is not True):
                return self.fault("end_unconfirmed")
            if self.phase=="TO_END":
                self.objects[-1]["state"]="at_end"
            if self.phase=="CLASSIFY":
                color=result.get("color")
                if result.get("confirmed") is not True or color not in COLORS:
                    return self.fault("unknown_color")
                self.context["color"]=color
                self.objects[-1].update(color=color,state="classified")
                task="KEEP" if color==self.context["requested_color"] else "EJECT"
                self.steps=SELECT+((task,"conveyor"),)
                return self.advance(now)
            if self.phase=="EJECT":
                if result.get("cleared") is not True or result.get("motor_home") is not True:
                    return self.fault("eject_unconfirmed")
                self.objects[-1]["state"]="ejected"
                self.context["rejected"]+=1
                if self.context["rejected"]>=self.context["max_blocks"]:
                    return self.fault("target_not_found")
                self.context.pop("color")
                self.context.pop("object_id")
                self.steps,self.index=SELECT,-1
            if self.phase=="KEEP":
                if result.get("retained") is not True or result.get("belt_stopped") is not True:
                    return self.fault("keep_unconfirmed")
                self.objects[-1]["state"]="retained"
                if self.context["destination"]:
                    self.steps+=BASIC[4:]
                else:
                    self.retained=True
                    self.context["retained"]=True
        if self.phase == "PICK" and result.get("holding") is not True:
            self.fault("grip_unconfirmed")
            return
        if self.phase == "PLACE" and result.get("released") is not True:
            self.fault("release_unconfirmed")
            return
        if self.phase == "CLASSIFY":
            color = result.get("color")
            if not isinstance(color, str) or color not in ROUTES or result.get("confirmed") is not True:
                self.fault("unknown_color")
                return
            self.context.update(color=color, destination=ROUTES[color])
        elif self.phase == "REDETECT":
            xyz = result.get("xyz")
            if (result.get("target") != self.context["target"] or result.get("detected") is not True
                    or not valid_target(result.get("frame")) or not isinstance(xyz, list)
                    or len(xyz) != 3 or not all(type(n) in (int, float) and abs(n) < 1e308
                                                and math.isfinite(n) for n in xyz)):
                self.fault("target_unconfirmed")
                return
            self.context.update(xyz=xyz, frame=result["frame"])
        elif self.phase in ("TO_CAMERA", "SORT") and result.get("arrived") is not True:
            self.fault("arrival_unconfirmed")
            return
        elif self.phase in ("DOCK", "DELIVER", "RETURN") and (
                result.get("arrived") is not True or result.get("stationary") is not True):
            self.fault("position_unconfirmed")
            return
        if self.phase in ("DOCK","DELIVER","RETURN") and (self.require_station or "station" in result):
            expected=self.context["destination"] if self.phase=="DELIVER" else "HOME"
            if result.get("station")!=expected:
                return self.fault("station_mismatch")
        if self.objects and self.phase in ("PICK","DELIVER","PLACE"):
            self.objects[-1]["state"]={"PICK":"holding","DELIVER":"at_destination","PLACE":"placed"}[self.phase]
        self.advance(now)
