import asyncio
import threading
import time
from queue import SimpleQueue

from agent import validate
from agent_demo import simulate
from cell import HOME, GOALS
from client import Client


class DriveLink:
    def __init__(self,monitor=None,camera=None):
        self.monitor=monitor
        self.camera=camera
        self.events = SimpleQueue()
        self.cancel = threading.Event()
        self.ack = SimpleQueue()
        self.step = None
        self.sent = None

    def run(self, plan):
        try:
            from pair_tracker import MockPair
            steps = validate(plan)
            if not steps or any(s["skill"] not in ("status","select","sort","deliver") for s in steps):
                raise ValueError("unsupported plan")
            if any(s["skill"]=="deliver" for s in steps):
                raise ValueError("일반 배송은 기본 공정 검증이 필요합니다. 색상 선별 배송을 요청하세요.")
            sequence = "blue,red,green,yellow" if any(s["skill"]=="select" for s in steps) else "blue"
            results = asyncio.run(simulate(plan,lambda _: "승인",sequence,self.device,self.cancel,
                                           self.camera or MockPair(self.events.put)))
            self.events.put(("finished",results))
        except Exception as exc:
            self.events.put(("error",str(exc)))

    def device(self,port,stop):
        name = "turtlebot3"
        with Client("127.0.0.1",port) as hub:
            last = None
            heartbeat = 0
            refresh = 0
            state = "ready"
            while not stop.is_set():
                if self.monitor and time.monotonic() >= refresh:
                    info=hub.table()
                    self.monitor(info["message"])
                    step=info["fsm"]
                    refresh=time.monotonic()+.09
                else:
                    step = hub.request(op="status")["fsm"]
                key = (step["job_id"],step["step_id"],step["phase"])
                if self.cancel.is_set():
                    stop.wait(1)
                    return
                if key != last:
                    last = key
                    state = "busy" if step["device"]==name else "ready"
                    heartbeat = 0
                    self.events.put(("phase",step))
                if time.monotonic() >= heartbeat:
                    hub.report(name,state,step["job_id"] if state=="busy" else None)
                    heartbeat = time.monotonic()+.45
                while not self.ack.empty():
                    token,station,distance = self.ack.get()
                    if token==key and state=="busy" and not self.cancel.is_set():
                        hub.finish(step,success=True,arrived=True,stationary=True,
                                   station=station,distance_mm=distance)
                        state = "done"
                stop.wait(.025)

    def accept(self,step,window):
        self.step = step
        if step["phase"]=="DELIVER":
            window.begin_trip(step["context"]["destination"])
        if step["phase"]=="RETURN":
            self.outbound = window.drive.distance
        if step["phase"]=="FAULT":
            window.drive.pause()

    def advance(self,d):
        if self.cancel.is_set() or not self.step:
            return
        step = self.step
        phase = step["phase"]
        token = (step["job_id"],step["step_id"],phase)
        if token==self.sent or d.paused or step["device"]!="turtlebot3":
            return
        if phase=="DELIVER":
            if d.phase=="DELIVER":
                d.tick()
            station = step["context"]["destination"]
            arrived = d.phase=="DROP" and d.xy==GOALS[station]
        elif phase=="RETURN":
            d.tick()
            station = "HOME"
            arrived = d.phase=="COMPLETE" and d.xy==HOME
        elif phase=="DOCK":
            station = "HOME"
            arrived = d.xy==HOME and d.phase in ("IDLE","COMPLETE")
        else:
            return
        if arrived and not d.v and not d.w:
            self.sent = token
            distance = d.distance-self.outbound if phase=="RETURN" else d.distance
            self.ack.put((token,station,distance if phase!="DOCK" else 0))
