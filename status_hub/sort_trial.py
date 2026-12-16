import argparse
import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from client import Client
from fsm import Process, COLORS
from mock_device import DEVICES, run_device
from server import Registry, start


def exercise(port, color, sequence, destination, limit, emit):
    stop = threading.Event()
    with ThreadPoolExecutor(max_workers=5) as pool, Client("127.0.0.1", port) as hub:
        workers = [pool.submit(run_device, d, port, sequence, stop, delay=.08) for d in DEVICES]
        try:
            deadline = time.monotonic()+15
            while not all(r["state"]=="ready" for r in hub.table()["message"]):
                if time.monotonic()>deadline:
                    raise TimeoutError("device startup")
                time.sleep(.03)
            current = hub.request(op="start",mode="select",color=color,
                                  destination=destination,max_blocks=limit,approved=True)["fsm"]
            last = None
            while True:
                if current["phase"] != last:
                    last = current["phase"]
                    ctx = current["context"]
                    emit(last,ctx.get("color"),ctx["rejected"],current["reason"])
                if last in ("COMPLETE","FAULT"):
                    return current
                for worker in workers:
                    if worker.done():
                        worker.result()
                time.sleep(.015)
                current = hub.request(op="status")["fsm"]
        finally:
            stop.set()


async def run(color, sequence="random", destination=None, limit=10, emit=print):
    async with await start("127.0.0.1",0,Registry(process=Process())) as server:
        return await asyncio.to_thread(exercise,server.sockets[0].getsockname()[1],
                                       color,sequence,destination,limit,emit)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("color",choices=COLORS)
    parser.add_argument("--sequence",default="random")
    parser.add_argument("--destination",choices=["A","B"])
    parser.add_argument("--limit",type=int,default=10)
    args=parser.parse_args()
    state=asyncio.run(run(args.color,args.sequence,args.destination,args.limit))
    print(state["context"])
    if state["phase"]!="COMPLETE":
        raise SystemExit(1)
