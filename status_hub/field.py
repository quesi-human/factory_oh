import argparse
import asyncio
import hmac
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from client import Client
from fsm import Process
from server import Registry, start

ROOT=Path(__file__).resolve().parent
ROLES={"pi":["conveyor","jetson"],"jetson":["so101"],"turtlebot":["turtlebot3"],"dobot":["dobot"],"windows":[]}


class FieldRegistry(Registry):
    def __init__(self,config):
        super().__init__(process=Process())
        self.config=config

    def dispatch(self,session,msg):
        key=msg.get("field_key")
        if (not isinstance(key,str) or not key.isascii() or not hmac.compare_digest(key,self.config["key"])
                or msg.get("profile")!=self.config["profile"]):
            raise ValueError("field_key_or_profile_mismatch")
        if msg.get("op")=="field_hello":
            return {"protocol":"factory-field-1"}
        if msg.get("op")=="start":
            if msg.get("mode")!="select" or msg.get("destination") not in ("A","B"):
                raise ValueError("select_delivery_only")
        return super().dispatch(session,msg)


async def server(cfg):
    registry=FieldRegistry(cfg)
    async with await start(cfg["pi"],cfg["port"],registry):
        print("TCP",cfg["pi"],cfg["port"],cfg["profile"],flush=True)
        while True:
            registry.tick()
            await asyncio.sleep(.1)


def connect(cfg):
    hub=Client(cfg["pi"],cfg["port"])
    hub.sock.settimeout(1)
    return hub


def wait_idle(cfg,stop=None):
    delay=.5
    while stop is None or not stop.is_set():
        try:
            with connect(cfg) as hub:
                phase=hub.table()["fsm"]["phase"]
                if phase in ("IDLE","COMPLETE"):
                    return True
                print("Waiting for idle:",phase,flush=True)
        except OSError as exc:
            print("Waiting for Pi:",exc,flush=True)
        time.sleep(delay)
        delay=min(5,delay*2)
    return False


class Bench:
    def __init__(self):
        from cell import DeviceTwin
        self.twin=DeviceTwin()

    def ready(self):
        return True

    def begin(self,step):
        self.step=step
        self.due=time.monotonic()+(.8 if step["phase"] in ("DELIVER","RETURN") else .2)

    def poll(self):
        if time.monotonic()<self.due:
            return None
        if self.step["phase"]=="CLASSIFY":
            ctx=self.step["context"]
            return dict(confirmed=True,color="blue" if not ctx["rejected"] else ctx["requested_color"])
        return self.twin.act(self.step)

    def stop(self):
        pass


def device(cfg,name,driver,stop=None):
    last=None
    while stop is None or not stop.is_set():
        active=False
        try:
            with connect(cfg) as hub:
                heartbeat=0
                state=None
                while stop is None or not stop.is_set():
                    step=hub.request(op="status")["fsm"]
                    phase,job=step["phase"],step["job_id"]
                    if phase=="FAULT":
                        raise RuntimeError(step["reason"])
                    if phase in ("IDLE","COMPLETE"):
                        active=False
                        if state!="ready":
                            if not driver.ready():
                                time.sleep(.1)
                                continue
                            state="ready"
                            heartbeat=0
                    else:
                        if state is None:
                            raise RuntimeError("joining_active_job")
                        active=True
                    if step["device"]==name and last!=step["step_id"]:
                        last=step["step_id"]
                        hub.report(name,"busy",job)
                        fresh=hub.request(op="status")["fsm"]
                        if fresh["step_id"]!=last or fresh["job_id"]!=job:
                            raise RuntimeError("stale_step")
                        driver.begin(step)
                        heartbeat=time.monotonic()
                        while True:
                            if stop is not None and stop.is_set():
                                return
                            fresh=hub.request(op="status")["fsm"]
                            if fresh["step_id"]!=last or fresh["job_id"]!=job:
                                raise RuntimeError("step_changed")
                            result=driver.poll()
                            if result is not None:
                                if not isinstance(result,dict) or "success" in result:
                                    raise ValueError("invalid_driver_result")
                                after=hub.finish(step,success=True,**result)
                                if after["phase"]=="FAULT":
                                    raise RuntimeError(after["reason"])
                                state="holding" if phase=="PICK" else "done"
                                heartbeat=time.monotonic()
                                print(name,phase,job,flush=True)
                                break
                            if time.monotonic()-heartbeat>.4:
                                hub.report(name,"busy",job)
                                heartbeat=time.monotonic()
                            time.sleep(.04)
                    if time.monotonic()-heartbeat>.4:
                        hub.report(name,state,None if state=="ready" else job)
                        heartbeat=time.monotonic()
                    time.sleep(.05)
        except OSError:
            if active:
                raise
            time.sleep(.5)
        finally:
            driver.stop()


def bench(cfg):
    from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
    from threading import Event
    stop=Event()
    with ThreadPoolExecutor() as pool:
        tasks=[pool.submit(device,cfg,name,Bench(),stop) for name in ROLES[cfg["role"]]]
        try:
            while not wait(tasks,timeout=.3,return_when=FIRST_COMPLETED).done:
                pass
        finally:
            stop.set()
        for task in tasks:
            task.result()


def configure(cfg):
    if cfg["profile"] not in ("bench","field") or cfg["role"] not in ROLES:
        raise ValueError("invalid profile or role")
    if len(cfg["key"])<32 or not cfg["key"].isascii():
        raise ValueError("invalid deployment key")
    os.environ.update(FACTORY_FIELD_KEY=cfg["key"],FACTORY_FIELD_PROFILE=cfg["profile"])


def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["server","check","run","dashboard","gpu","vlm","benchmark","reset"])
    p.add_argument("--enable-motion",action="store_true")
    p.add_argument("--manual-feed",action="store_true")
    p.add_argument("--job")
    p.add_argument("--config",type=Path,default=ROOT/"site.json")
    args=p.parse_args()
    cfg=json.loads(args.config.read_text(encoding="utf-8-sig"))
    configure(cfg)
    role,mode=cfg["role"],args.mode
    print(role,cfg["profile"],cfg["pi"],cfg["port"],flush=True)
    if mode=="check":
        with connect(cfg) as hub:
            print(json.dumps(hub.table(),ensure_ascii=False,indent=2))
        return
    if role=="pi" and mode=="server":
        asyncio.run(server(cfg))
        return
    if role=="pi" and mode=="reset" and args.job:
        with connect(cfg) as hub:
            step=hub.table()["fsm"]
            if step["phase"]!="FAULT" or step["job_id"]!=args.job:
                raise ValueError("verify fault and job ID")
            print(hub.request(op="reset",job_id=args.job))
        return
    if role=="windows" and mode=="dashboard":
        from field_panel import launch
        launch(cfg,args.enable_motion)
        return
    if role=="jetson" and mode in ("gpu","vlm","benchmark"):
        from field_gpu import launch
        launch(cfg,mode)
        return
    if mode!="run" or role=="windows":
        p.error("unsupported role or mode")
    if cfg["profile"]=="bench":
        bench(cfg)
        return
    if not args.enable_motion:
        p.error("field requires --enable-motion after calibration")
    wait_idle(cfg)
    if role=="pi":
        subprocess.run([sys.executable,"-B",str(ROOT/"end_sorter.py"),str(ROOT/"end_sorter.json"),
                        "--host",cfg["pi"],"--port",str(cfg["port"]),"--enable-motion"],check=True)
    elif role=="jetson":
        from field_gpu import launch
        launch(cfg,"live")
    else:
        if role=="turtlebot":
            from field_nav import Driver
        elif args.manual_feed:
            from manual_feed import Driver
        else:
            from dobot_driver import Driver
        device(cfg,ROLES[role][0],Driver(ROOT))


if __name__=="__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
