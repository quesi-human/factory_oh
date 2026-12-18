import argparse
import asyncio
import json
import threading
import time
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from agent import execute
from cell import DeviceTwin, HOME
from client import Client
from drive_link import DriveLink
from drive_sim import Drive
from fsm import Process
from server import Registry, start
from team_dispatch import dispatch, from_file
from vision import classify, sample

HOST = "127.0.0.1"
BASIC = "FEED TO_CAMERA CLASSIFY SORT DOCK PICK DELIVER PLACE RETURN COMPLETE".split()
SELECT = "FEED TO_END CLASSIFY EJECT FEED TO_END CLASSIFY KEEP DOCK PICK DELIVER PLACE RETURN".split()
FAULTS = {"mixed":"CLASSIFY/unknown_color", "empty":"CLASSIFY/unknown_color",
          "timeout":"TO_CAMERA/timeout", "disconnect":"DELIVER/turtlebot3/offline",
          "lost_hold":"DELIVER/hold_lost", "no_grip":"PICK/grip_unconfirmed",
          "no_arrival":"DELIVER/position_unconfirmed"}


def check(ok, detail):
    if not ok:
        raise RuntimeError(str(detail))


def basic(port, case, log):
    with ExitStack() as stack:
        def connect():
            return stack.enter_context(Client(HOST,port))

        hub = connect()
        devices = {row["device"]:connect() for row in hub.table()["message"]}
        check(len(devices)==5, "missing device")
        for name,client in devices.items():
            client.report(name,"ready")
        twin = DeviceTwin()
        current = hub.request(op="start",mode="basic")["fsm"]
        log["job"] = current["job_id"]
        for _ in range(12):
            phase = current["phase"]
            log["phases"].append(phase)
            if phase in ("COMPLETE","FAULT"):
                break
            device = current["device"]
            client = devices[device]
            client.report(device,"busy",current["job_id"])
            if phase=="TO_CAMERA" and case=="timeout":
                time.sleep(.5)
            elif phase=="DELIVER" and case=="disconnect":
                client.__exit__(None,None,None)
            elif phase=="DELIVER" and case=="lost_hold":
                devices["so101"].report("so101","ready")
            else:
                if phase=="CLASSIFY":
                    result = classify(sample(case if case in ("blue","mixed","empty") else "red"))
                else:
                    result = twin.act(current)
                if phase=="PICK" and case=="no_grip":
                    result["holding"]=False
                if phase=="DELIVER" and case=="no_arrival":
                    result["arrived"]=False
                current=client.finish(current,success=True,**result)
                continue
            for _ in range(50):
                current=hub.table()["fsm"]
                if current["phase"]=="FAULT":
                    break
                time.sleep(.01)
            check(current["phase"]=="FAULT",current)
        expected=FAULTS.get(case)
        log.update(reason=current["reason"],destination=current["context"].get("destination"))
        if expected:
            stop=BASIC.index(expected.split("/")[0])
            check(log["phases"]==BASIC[:stop+1]+["FAULT"],log["phases"])
            check(current["reason"]==expected,current)
            try:
                hub.request(op="start",mode="basic")
            except ValueError as exc:
                check(str(exc)=="reset_or_finish_first",exc)
            else:
                raise RuntimeError("restart accepted during fault")
            reset=hub.request(op="reset",job_id=log["job"])["fsm"]
            check(reset["phase"]=="IDLE",reset)
            log["restart_locked"]=True
        else:
            check(log["phases"]==BASIC,log["phases"])
            check(log["destination"]=={"red":"A","blue":"B"}[case],current)
            check(twin.position==HOME and twin.arm.phase=="IDLE","incomplete return")


async def basic_server(case,log):
    server=await start(HOST,0,Registry(process=Process(timeout=.35 if case=="timeout" else 30)))
    async with server:
        await asyncio.to_thread(basic,server.sockets[0].getsockname()[1],case,log)


def team(case,log):
    plan=from_file(Path(__file__).with_name("team_delivery.json"))
    if case=="denied":
        class NoAccess:
            def __getattr__(self,name):
                raise RuntimeError("unexpected TCP request: "+name)
        check(execute(dispatch(plan),NoAccess(),lambda _: "취소")==[],"approval bypass")
        log["phases"].append("DENIED")
        return
    dest="A" if case=="normal" else "B"
    plan["steps"][1]["arguments"]["destination"]=dest
    link=DriveLink()
    drive=Drive()
    window=SimpleNamespace(drive=drive,begin_trip=drive.start)
    worker=threading.Thread(target=link.run,args=(dispatch(plan),),daemon=True)
    worker.start()
    changed=False
    blocked_at=None
    log.update(destination=dest,objects=[])
    end=time.monotonic()+25
    try:
        while time.monotonic()<end:
            while not link.events.empty():
                kind,data=link.events.get()
                if kind=="error":
                    raise RuntimeError(data)
                if kind=="vision":
                    check(data["confirmed"],data)
                    item=data["objects"][0]
                    log["objects"].append([item["id"],item["color"]])
                elif kind=="phase":
                    if data["phase"] not in ("IDLE","COMPLETE"):
                        log["phases"].append(data["phase"])
                    link.accept(data,window)
                elif kind=="finished":
                    check(len(data)==1 and data[0]["phase"]=="COMPLETE",data)
                    log["phases"].append("COMPLETE")
                    log.update(job=data[0]["job_id"],distance_mm=drive.distance,events=drive.events)
                    check(log["phases"]==SELECT+["COMPLETE"],log["phases"])
                    check(log["objects"]==[[1,"blue"],[2,"red"]],log["objects"])
                    check(data[0]["context"]["destination"]==dest,data)
                    check(drive.xy==HOME and drive.phase=="COMPLETE","not home")
                    check(drive.distance=={"normal":4600,"detour":3400,"resume":2000}[case],drive.distance)
                    if case=="resume":
                        check(log.get("stopped_mm")==200,"no verified stop")
                    return
            for _ in range(10):
                link.advance(drive)
                if drive.distance==200 and not changed and case!="normal":
                    changed=True
                    drive.change("wall" if case=="resume" else "detour")
                    if case=="resume":
                        blocked_at=time.monotonic()
            if blocked_at is not None:
                check(drive.paused and drive.distance==200 and link.step["phase"]=="DELIVER",
                      "continued while blocked")
                if time.monotonic()-blocked_at>.7:
                    log["stopped_mm"]=drive.distance
                    drive.change("clear")
                    check(drive.paused,"automatic restart")
                    drive.resume()
                    blocked_at=None
            time.sleep(.01)
        raise TimeoutError("team simulation deadline")
    finally:
        link.cancel.set()
        worker.join(4)
        check(not worker.is_alive(),"worker did not stop")


def run(profile,repeat):
    cases=["red","blue",*FAULTS] if profile=="basic" else ["normal","detour","resume","denied"]
    report=dict(profile=profile,simulation_only=True,host=HOST,repeat=repeat,
                started=datetime.now().astimezone().isoformat(timespec="seconds"),runs=[])
    for i in range(repeat):
        for case in cases:
            log=dict(case=case,trial=i+1,phases=[],passed=False)
            start_time=time.monotonic()
            try:
                if profile=="basic":
                    asyncio.run(basic_server(case,log))
                else:
                    team(case,log)
                log["passed"]=True
            except Exception as exc:
                log["error"]=f"{type(exc).__name__}: {exc}"
            log["wall_s"]=round(time.monotonic()-start_time,3)
            report["runs"].append(log)
            print(i+1,case,log.get("error","PASS"),flush=True)
    report["passed"]=sum(row["passed"] for row in report["runs"])
    report["total"]=len(report["runs"])
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("profile",choices=["basic","team"])
    parser.add_argument("--repeat",type=int,default=1)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    if not 1<=args.repeat<=100 or args.out.exists():
        parser.error("Use 1..100 repetitions and a new output filename")
    args.out.parent.mkdir(parents=True,exist_ok=True)
    report=run(args.profile,args.repeat)
    with args.out.open("x",encoding="utf8") as stream:
        json.dump(report,stream,ensure_ascii=False,indent=2)
        stream.write("\n")
    print(report["passed"],"/",report["total"])
    raise SystemExit(int(report["passed"]!=report["total"]))
