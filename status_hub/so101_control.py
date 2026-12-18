import time
from math import isfinite

from arm_buffer import ArmBuffer
from client import Client


def five(values):
    v = tuple(map(float, values))
    if len(v) != 5 or not all(map(isfinite, v)):
        raise ValueError("invalid_joints")
    return v


class Controller:
    def __init__(self, policies, cfg):
        self.models = policies
        self.arm = ArmBuffer()
        self.low, self.high, self.delta = (ArmBuffer.vector(cfg[k]) for k in ("low","high","delta"))
        self.hold, self.drop, self.home, self.tol = (five(cfg[k]) for k in ("hold","drop","home","tolerance"))
        self.minimum, self.maximum, self.opened = map(float,cfg["grip"])
        self.alpha = float(cfg["alpha"])
        self.confirm = cfg["confirm"]
        if not (0 < self.alpha <= 1 and type(self.confirm) is int and self.confirm >= 2
                and self.low[5] < self.minimum < self.maximum < self.opened <= self.high[5]
                and min(self.delta+self.tol)>0 and all(a<b for a,b in zip(self.low,self.high))):
            raise ValueError("invalid_limits")
        for pose in (self.hold,self.drop,self.home):
            self.check(pose+(self.minimum,))
        if any(all(abs(x-y)<=2*t for x,y,t in zip(a,b,self.tol))
               for a,b in ((self.hold,self.drop),(self.home,self.drop),(self.home,self.hold))):
            raise ValueError("ambiguous_poses")
        self.previous = None
        self.latched = False

    def check(self, pose):
        p = ArmBuffer.vector(pose)
        if not all(a<=x<=b for a,x,b in zip(self.low,p,self.high)):
            raise ValueError("outside_limits")
        return p

    def near(self, pose, target):
        return all(abs(x-y)<=t for x,y,t in zip(pose,target,self.tol))

    def begin(self, step, pose):
        job = step["job_id"]
        p = self.check(pose)
        if step["phase"] == "PICK":
            if not self.near(p,self.home):
                raise ValueError("not_home")
            self.arm.start(job)
            self.previous = p
            self.latched = self.seen_open = False
            self.empty = 0
        elif step["phase"] == "PLACE":
            self.monitor(p)
            self.arm.place(job,True)
        else:
            raise ValueError("unexpected_phase")
        self.count = self.contacts = 0
        self.releasing = self.released = False
        self.models[self.arm.phase].reset()

    def gripping(self, p):
        return self.minimum<=p[5]<=self.maximum and self.previous[5]<self.minimum

    def monitor(self, pose):
        p = self.check(pose)
        if self.arm.phase != "HOLD" or not self.near(p,self.arm.pose) or not self.gripping(p):
            raise ValueError("hold_lost")
        return self.arm.tick()

    def update(self, pose, images):
        p = self.check(pose)
        phase = self.arm.phase
        model = self.models[phase]
        if phase == "PICK":
            self.seen_open |= p[5]>=self.opened
            missed = self.seen_open and p[5]<self.minimum and self.previous[5]<self.minimum
            self.empty = self.empty+1 if missed else 0
            if self.empty>=self.confirm:
                raise ValueError("empty_grasp")
            if self.latched and not self.gripping(p):
                raise ValueError("grip_lost")
            self.contacts = self.contacts+1 if self.seen_open and self.gripping(p) else 0
            if self.contacts >= self.confirm and not self.latched:
                self.latched = True
                self.closed = self.previous[5]
            self.count = self.count+1 if self.latched and self.near(p,self.hold) else 0
            if self.count >= self.confirm:
                model.reset()
                self.previous = p[:5]+(self.closed,)
                self.arm.hold(self.arm.job,self.previous,True,True)
                return self.previous, {"holding":True}
        else:
            if not self.releasing and not self.gripping(p):
                raise ValueError("grip_lost")
            if self.releasing and not self.released:
                if not self.near(p,self.drop):
                    raise ValueError("left_drop_zone")
                self.count = self.count+1 if p[5]>=self.opened else 0
                if self.count >= self.confirm:
                    self.released = True
                    self.count = 0
            if self.released:
                self.count = self.count+1 if self.near(p,self.home) else 0
                if self.count >= self.confirm:
                    model.reset()
                    self.arm.released()
                    return None, {"released":True}

        target = self.check(model.predict(p,images))
        if phase == "PLACE" and not self.releasing and self.near(p,self.drop) and target[5]>=self.opened:
            self.releasing = True
            self.release_pose = p[:5]
        if phase=="PICK" and self.contacts and not self.latched:
            target = target[:5]+(min(target[5],self.previous[5]),)
        if self.latched and not self.releasing:
            target = target[:5]+(self.closed,)
        if self.releasing and not self.released:
            target = self.release_pose+(max(target[5],self.opened),)
        if self.released:
            target = target[:5]+(max(target[5],self.opened),)
        cmd = []
        for i,(prev,x,limit) in enumerate(zip(self.previous,target,self.delta)):
            change = (x-prev)*(self.alpha if i<5 else 1)
            v = prev+max(-limit,min(limit,change))
            if i<5:
                v = max(p[i]-limit,min(p[i]+limit,v))
            cmd.append(v)
        self.previous = self.check(cmd)
        return self.previous, None


def serve(io, controller, host, port, stop=None, emit=print):
    arm = controller.arm
    with Client(host,port) as hub:
        hub.sock.settimeout(1)
        state, job, last = "ready", None, None
        heartbeat = 0
        try:
            if not controller.near(controller.check(io.read()),controller.home):
                raise ValueError("not_home")
            io.images()
            hub.report("so101",state)
            while stop is None or not stop.is_set():
                start = time.monotonic()
                step = hub.request(op="status")["fsm"]
                phase = step["phase"]
                if phase == "FAULT":
                    raise RuntimeError(step["reason"])
                if arm.job and arm.job != step["job_id"]:
                    raise RuntimeError("job_changed")
                if step["device"] == "so101":
                    pose = io.read()
                    if step["step_id"] != last:
                        job,last = step["job_id"],step["step_id"]
                        controller.begin(step,pose)
                        emit(phase,job)
                        state = "busy"
                        hub.report("so101",state,job)
                        heartbeat = start
                    cmd,result = controller.update(pose,io.images())
                    if time.monotonic()-start > 0.5:
                        raise TimeoutError("stale_inference")
                    fresh = hub.request(op="status")["fsm"]
                    if (fresh["job_id"],fresh["step_id"],fresh["phase"]) != (job,last,phase):
                        raise RuntimeError("stale_step")
                    if time.monotonic()-start > 0.5:
                        raise TimeoutError("stale_command")
                    if cmd is not None:
                        io.write(cmd)
                    if result:
                        after = hub.finish(step,success=True,**result)
                        if after["phase"]=="FAULT":
                            raise RuntimeError(after["reason"])
                        state = "holding" if arm.phase=="HOLD" else "done"
                        emit(arm.phase, job)
                        heartbeat = start
                elif arm.phase == "HOLD":
                    if phase != "DELIVER":
                        raise RuntimeError("unexpected_transport")
                    io.write(controller.monitor(io.read()))
                elif arm.phase != "IDLE":
                    raise RuntimeError("lost_step")
                elif phase in ("IDLE","COMPLETE") and state!="ready":
                    state,job,heartbeat = "ready",None,0
                if start-heartbeat >= 0.4:
                    if phase in ("IDLE","COMPLETE"):
                        if not controller.near(controller.check(io.read()),controller.home):
                            raise ValueError("not_home")
                        io.images()
                    hub.report("so101",state,job)
                    heartbeat = start
                time.sleep(max(0,1/30-(time.monotonic()-start)))
        except Exception:
            arm.phase = "FAULT"
            try:
                hub.report("so101","error",job)
            except (OSError,ValueError):
                pass
            raise
