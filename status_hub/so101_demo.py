import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from threading import Event

from client import Client
from fsm import Process
from server import Registry, start
from so101_control import Controller, serve


def settings():
    return dict(low=[-20]*5+[0],high=[20]*5+[50],delta=[2]*5+[10],
                hold=[6]*5,drop=[-6]*5,home=[0]*5,tolerance=[.4]*5,
                grip=[8,16,24],alpha=.75,confirm=3)


class Sample:
    def __init__(self, phase):
        self.phase = phase
        self.reset()

    def reset(self):
        self.index = 0

    def predict(self, pose, images):
        self.index += 1
        if self.phase=="PICK":
            if self.index<=4:
                return (0,)*5+(30,)
            return ((0 if self.index<11 else 6),)*5+(0,)
        if self.index<16:
            return (-6,)*5+(30,)
        return (0,)*5+(30,)


class Twin:
    def __init__(self):
        self.pose = (0,)*6
        self.writes = []

    def read(self):
        return self.pose

    def images(self):
        return {}

    def write(self, pose):
        self.writes.append(pose)
        self.pose = pose[:5]+(max(12,pose[5]),)


def exercise(port,emit,lose):
    io = Twin()
    control = Controller({s:Sample(s) for s in ("PICK","PLACE")},settings())
    stop = Event()
    with ThreadPoolExecutor(1) as pool, ExitStack() as stack:
        def connect():
            return stack.enter_context(Client("127.0.0.1",port))

        owner = connect()
        others = {}
        for name in ("jetson","turtlebot3","dobot","conveyor"):
            others[name] = connect()
            others[name].report(name,"ready")
        task = pool.submit(serve,io,control,"127.0.0.1",port,stop,emit)
        try:
            deadline = time.monotonic()+5
            while owner.table("so101")["message"][0]["state"]!="ready":
                if task.done():
                    task.result()
                if time.monotonic()>deadline:
                    raise TimeoutError("startup")
                time.sleep(.01)
            step = owner.request(op="start",mode="select",color="blue",approved=True,destination="A")["fsm"]
            while step["phase"] not in ("COMPLETE","FAULT"):
                if time.monotonic()>deadline:
                    raise TimeoutError("demo")
                device = step["device"]
                if device=="so101":
                    time.sleep(.02)
                else:
                    client = others[device]
                    client.report(device,"busy",step["job_id"])
                    if step["phase"]=="DELIVER":
                        if lose:
                            io.pose = io.pose[:5]+(0,)
                            time.sleep(.2)
                            break
                        time.sleep(.5)
                        if owner.table("so101")["message"][0]["state"]!="holding":
                            raise RuntimeError("hold_missing")
                    client.finish(step,success=True,arrived=True,stationary=True,fed=True,
                                  belt_stopped=True,confirmed=True,color="blue",retained=True)
                step = owner.request(op="status")["fsm"]
            stop.set()
            try:
                task.result(timeout=2)
            except ValueError as exc:
                if not lose or str(exc)!="hold_lost":
                    raise
            step = owner.request(op="status")["fsm"]
            emit(step["phase"],step["reason"])
            return step
        finally:
            stop.set()


async def demo(emit=print,lose=False):
    async with await start("127.0.0.1",0,Registry(process=Process())) as server:
        return await asyncio.to_thread(exercise,server.sockets[0].getsockname()[1],emit,lose)


if __name__=="__main__":
    if asyncio.run(demo())["phase"]!="COMPLETE":
        raise SystemExit(1)
