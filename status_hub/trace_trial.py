import asyncio
from contextlib import ExitStack
import json
import secrets

from cell import DeviceTwin
from field import FieldRegistry,configure,connect
from fsm import COLORS
from mock_device import DEVICES,camera_result
from server import start


def exercise(cfg):
    seen=set()
    jobs=set()
    twin=DeviceTwin()
    with ExitStack() as stack:
        panel=stack.enter_context(connect(cfg))
        devices={name:stack.enter_context(connect(cfg)) for name in DEVICES}
        for i in range(100):
            for name,device in devices.items():
                device.report(name,"ready")
            target=COLORS[i%4]
            other=COLORS[(i+1)%4]
            destination="AB"[i%2]
            step=panel.request(op="start",mode="select",approved=True,color=target,
                destination=destination,ticket=panel.table()["ticket"])["fsm"]
            jobs.add(step["job_id"])
            while step["device"]:
                name=step["device"]
                device=devices[name]
                device.report(name,"busy",step["job_id"])
                if name=="jetson":
                    result=camera_result(step,",".join((other,other,target)))
                else:
                    result=twin.act(step)
                step=device.finish(step,success=True,**result)
            items=panel.table()["objects"]
            if (step["phase"]!="COMPLETE" or [o["color"] for o in items]!=[other,other,target]
                    or [o["state"] for o in items]!=["ejected","ejected","placed"]):
                raise RuntimeError((i,step,items))
            for item in items:
                if item["object_id"] in seen:
                    raise RuntimeError("duplicate ID")
                seen.add(item["object_id"])
    return dict(jobs=len(jobs),objects=len(seen),ejected=200,placed=100)


async def main():
    cfg=dict(pi="127.0.0.1",role="pi",profile="bench",key=secrets.token_hex(32))
    async with await start(cfg["pi"],0,FieldRegistry(cfg)) as server:
        cfg["port"]=server.sockets[0].getsockname()[1]
        configure(cfg)
        print(json.dumps(await asyncio.to_thread(exercise,cfg)))


if __name__=="__main__":
    asyncio.run(main())
