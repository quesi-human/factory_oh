import argparse
import json
import time
from contextlib import ExitStack
from pathlib import Path
from threading import Timer

from client import Client
from end_camera import Camera, Inspection
from fsm import COLORS
from vision import frames


class Outputs:
    def __init__(self,cfg,stack):
        from gpiozero import DigitalOutputDevice, Servo
        home,push = cfg["home_ms"],cfg["push_ms"]
        if not (0<home<20 and 0<push<20 and home!=push and cfg["belt_pin"]!=cfg["servo_pin"]
                and type(cfg["active_high"]) is bool):
            raise ValueError("invalid_outputs")
        self.belt = stack.enter_context(DigitalOutputDevice(cfg["belt_pin"],
                                        active_high=cfg["active_high"],initial_value=False))
        self.servo = stack.enter_context(Servo(cfg["servo_pin"],initial_value=None,
                                         min_pulse_width=min(home,push)/1000,
                                         max_pulse_width=max(home,push)/1000))
        self.origin = -1 if home<push else 1

    def run(self):
        self.belt.on()

    def stop(self):
        self.belt.off()

    def move(self,out):
        self.servo.value = -self.origin if out else self.origin

    def detach(self):
        self.servo.detach()


class Sorter:
    def __init__(self,camera,inspection,outputs,cfg):
        self.camera,self.eye,self.io = camera,inspection,outputs
        self.travel,self.stroke = cfg["travel_timeout"],cfg["stroke_timeout"]
        self.dwell = cfg["stroke_min"]
        if not (0<self.travel<25 and 0<self.dwell<self.stroke<10):
            raise ValueError("invalid_timing")
        self.job = self.color = None

    def ready(self):
        self.io.stop()
        for _ in range(5):
            frame = self.camera.read()
            if not self.eye.empty(frame) or not self.eye.home(frame):
                raise ValueError("empty_home_required")

    def wait(self,predicate,timeout,guard,minimum=0,required=3):
        start = time.monotonic()
        count = 0
        while time.monotonic()-start<timeout:
            guard()
            image = self.camera.read()
            elapsed = time.monotonic()-start
            if elapsed>=timeout:
                break
            count = count+1 if predicate(image) else 0
            if elapsed>=minimum and count>=required:
                return
        raise TimeoutError("feedback_timeout")

    def transport(self,guard):
        self.ready()
        guard()
        def arrival(image):
            if not self.eye.home(image):
                raise ValueError("marker_lost")
            return self.eye.arrived(image)

        timer = Timer(self.travel,self.io.stop)
        timer.start()
        try:
            self.io.run()
            self.wait(arrival,self.travel,guard,required=1)
        finally:
            self.io.stop()
            timer.cancel()
            timer.join()
        self.wait(lambda f:self.eye.home(f) and self.eye.present(f),2,guard)
        return dict(arrived=True,belt_stopped=True)

    def classify(self,guard):
        def fresh():
            for _ in range(5):
                guard()
                yield self.camera.read()
        return self.eye.stable(fresh())

    def eject(self,guard):
        guard()
        timer = Timer(2*self.stroke,self.io.detach)
        timer.start()
        try:
            self.io.move(True)
            self.wait(lambda f:self.eye.difference(f,self.eye.marker)>=self.eye.cfg["marker_away"],
                      self.stroke,guard,self.dwell)
            guard()
            self.io.move(False)
            self.wait(lambda f:self.eye.home(f) and self.eye.empty(f),self.stroke,guard,self.dwell,5)
        finally:
            self.io.detach()
            timer.cancel()
            timer.join()
        return dict(cleared=True,motor_home=True)

    def act(self,step,guard):
        phase,job,ctx = step["phase"],step["job_id"],step["context"]
        if ctx["mode"]!="select" or ctx["requested_color"] not in COLORS:
            raise ValueError("select_only")
        if phase=="TO_END" and self.job is None:
            self.job = job
            return self.transport(guard)
        if job!=self.job:
            raise ValueError("wrong_job")
        if phase=="CLASSIFY":
            self.color = self.classify(guard)
            return dict(confirmed=self.color is not None,color=self.color)
        if phase not in ("KEEP","EJECT") or not self.color or self.color!=ctx["color"]:
            raise ValueError("invalid_sort")
        if (phase=="KEEP")!=(self.color==ctx["requested_color"]) or self.classify(guard)!=self.color:
            raise ValueError("color_changed")
        result = self.eject(guard) if phase=="EJECT" else dict(retained=True,belt_stopped=True)
        self.job = self.color = None
        return result


def serve(sorter,host,port,stop=None,emit=print):
    with Client(host,port) as belt, Client(host,port) as camera:
        links = {"conveyor":belt,"jetson":camera}
        states = {d:("ready",None) for d in links}
        for link in links.values():
            link.sock.settimeout(.5)
        sorter.ready()
        heartbeat = 0
        last = None
        clear_count = 0
        inspected = time.monotonic()

        def refresh():
            nonlocal heartbeat
            if time.monotonic()-heartbeat>=.5:
                for name,link in links.items():
                    link.report(name,*states[name])
                heartbeat = time.monotonic()

        try:
            while stop is None or not stop.is_set():
                refresh()
                step = belt.request(op="status")["fsm"]
                phase,device,job = step["phase"],step["device"],step["job_id"]
                if phase=="FAULT":
                    raise RuntimeError(step["reason"])
                if phase in ("IDLE","COMPLETE"):
                    if phase=="COMPLETE" and step["context"].get("retained"):
                        frame = sorter.camera.read()
                        clear_count = clear_count+1 if sorter.eye.empty(frame) and sorter.eye.home(frame) else 0
                        if clear_count>=5:
                            belt.request(op="clear_end",job_id=job,empty=True)
                            clear_count = 0
                    elif time.monotonic()-inspected>=.4:
                        frame=sorter.camera.read()
                        if not sorter.eye.empty(frame) or not sorter.eye.home(frame):
                            raise RuntimeError("empty_home_required")
                        inspected=time.monotonic()
                    for name in links:
                        if states[name][0]!="ready":
                            states[name] = ("ready",None)
                            heartbeat = 0
                elif device in links and step["step_id"]!=last:
                    last = step["step_id"]
                    link = links[device]
                    states[device] = ("busy",job)
                    link.report(device,"busy",job)

                    def guard():
                        refresh()
                        new = belt.request(op="status")["fsm"]
                        if (new["job_id"],new["step_id"],new["phase"])!=(job,last,phase):
                            raise RuntimeError("step_changed")

                    result = sorter.act(step,guard)
                    guard()
                    after = link.finish(step,success=True,**result)
                    states[device] = ("done",job)
                    emit(phase,result)
                    if after["phase"]=="FAULT":
                        raise RuntimeError(after["reason"])
                time.sleep(.02)
        finally:
            sorter.io.stop()
            sorter.io.detach()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("config",type=Path)
    p.add_argument("--host",default="127.0.0.1")
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--enable-motion",action="store_true")
    args = p.parse_args()
    cfg = json.loads(args.config.read_text(encoding="utf-8-sig"))
    if not args.enable_motion or any(v is None for v in cfg.values()):
        p.error("complete calibration and GPIO settings, then specify --enable-motion")
    eye = Inspection(next(frames(args.config.parent/cfg["reference"])),cfg)
    with ExitStack() as stack:
        camera = Camera(cfg["camera"],*cfg["size"])
        stack.callback(camera.close)
        outputs = Outputs(cfg,stack)
        serve(Sorter(camera,eye,outputs,cfg),args.host,args.port)


if __name__=="__main__":
    main()
