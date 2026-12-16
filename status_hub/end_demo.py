import argparse
import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from threading import Event

import numpy as np

from client import Client
from end_camera import Inspection, calibrate
from end_sorter import Sorter, serve
from fsm import COLORS, Process
from server import Registry, start

PALETTE = dict(red=(10,15,220),green=(15,210,10),blue=(220,20,10),yellow=(10,220,220),
               gray=(150,150,150))


def frame(label=None,away=False):
    image = np.full((480,640,3),28,np.uint8)
    if not away:
        image[190:240,80:130] = 225
    if label:
        image[185:295,265:375] = PALETTE[label]
    return image


def settings():
    cfg = json.loads(Path(__file__).with_name("end_sorter.example.json").read_text(encoding="utf8"))
    cfg.update(bands=calibrate({k:frame(k) for k in COLORS},[300,220,30,30]),
               travel_timeout=1,stroke_timeout=.5,stroke_min=.015)
    return cfg


class Bench:
    def __init__(self,sequence):
        self.sequence = iter(sequence)
        self.away = False
        self.moving = False
        self.label = None
        self.commands = []

    def read(self):
        time.sleep(.004)
        return frame(self.label,self.away)

    def run(self):
        self.moving = True
        self.label = next(self.sequence)
        self.commands.append("RUN")

    def stop(self):
        self.moving = False

    def move(self,out):
        if self.moving:
            raise RuntimeError("belt_moving")
        self.commands.append("PUSH" if out else "HOME")
        self.away = out
        if out:
            self.label = None

    def detach(self):
        pass


def exercise(port,target,sequence,emit):
    cfg = settings()
    bench = Bench(sequence)
    sorter = Sorter(bench,Inspection(frame(),cfg),bench,cfg)
    stop = Event()
    with ThreadPoolExecutor(1) as pool,ExitStack() as stack:
        def connect():
            return stack.enter_context(Client("127.0.0.1",port))
        owner = connect()
        machines = {name:connect() for name in ("dobot","turtlebot3","so101")}
        for name,client in machines.items():
            client.report(name,"ready")
        worker = pool.submit(serve,sorter,"127.0.0.1",port,stop,emit)
        try:
            deadline = time.monotonic()+5
            while not all(r["state"]=="ready" for r in owner.table()["message"]):
                if worker.done():
                    worker.result()
                if time.monotonic()>deadline:
                    raise TimeoutError("startup")
                time.sleep(.01)
            step = owner.request(op="start",mode="select",color=target,approved=True,max_blocks=len(sequence))["fsm"]
            heartbeat = time.monotonic()
            deadline = heartbeat+5+len(sequence)*2
            while step["phase"] not in ("FAULT","COMPLETE"):
                if time.monotonic()>deadline:
                    raise TimeoutError("demo")
                if time.monotonic()-heartbeat>1:
                    for name,client in machines.items():
                        client.report(name,"ready")
                    heartbeat = time.monotonic()
                if step["phase"]=="FEED":
                    d = machines["dobot"]
                    d.report("dobot","busy",step["job_id"])
                    d.finish(step,success=True,fed=True)
                time.sleep(.01)
                step = owner.request(op="status")["fsm"]
            if step["phase"]=="COMPLETE":
                bench.label = None
                while owner.request(op="status")["fsm"]["context"]["retained"]:
                    if time.monotonic()>deadline:
                        raise TimeoutError("clear_end")
                    time.sleep(.02)
            stop.set()
            try:
                worker.result(timeout=2)
            except RuntimeError as exc:
                if step["reason"]!=str(exc):
                    raise
            emit(step["phase"],step["reason"],bench.commands)
            return step,bench
        finally:
            stop.set()


async def demo(target,sequence,emit=print):
    async with await start("127.0.0.1",0,Registry(process=Process())) as server:
        return await asyncio.to_thread(exercise,server.sockets[0].getsockname()[1],target,sequence,emit)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target",choices=COLORS)
    parser.add_argument("sequence",nargs="+",choices=PALETTE)
    args = parser.parse_args()
    state,_ = asyncio.run(demo(args.target,args.sequence))
    if state["phase"]!="COMPLETE":
        raise SystemExit(1)
