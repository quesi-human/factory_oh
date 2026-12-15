"""Isolated test with a local model. Automatic approval only for this exact fixture."""
import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from agent import Conversation, execute
from cell import BLOCK
from client import Client
from fsm import Process
from mock_device import DEVICES,run_device
from server import Registry,start


def simulate(port,plan):
    stop=threading.Event()
    with ThreadPoolExecutor(max_workers=5) as pool, Client("127.0.0.1",port) as hub:
        tasks=[pool.submit(run_device,d,port,"blue",stop,obstacles=(BLOCK,)) for d in DEVICES]
        try:
            limit=time.monotonic()+15
            while not all(r["state"]=="ready" for r in hub.table()["message"]):
                if time.monotonic()>limit:
                    raise TimeoutError("device startup")
                time.sleep(.1)
            result=execute(plan,hub,lambda _:"승인")
            assert [x["phase"] for x in result[1:]]==["COMPLETE","COMPLETE"]
            print("SIMULATION",[(x["context"]["mode"],x["phase"],x["context"]["destination"]) for x in result[1:]])
        finally:
            stop.set()
        for t in tasks:
            t.result()


async def main():
    chat=Conversation("qwen3.5:2b")
    plan=chat.propose("장비 상태를 확인하고 기본 색상 분류를 한 뒤 파란 공을 2번으로 배송해 줘")
    print(plan,flush=True)
    if plan["steps"]!=[dict(skill="status",target="",destination=""),
                       dict(skill="sort",target="",destination=""),
                       dict(skill="deliver",target="blue-circle",destination="B")]:
        raise ValueError("plan does not match the isolated test case")
    async with await start("127.0.0.1",0,Registry(process=Process())) as server:
        await asyncio.to_thread(simulate,server.sockets[0].getsockname()[1],plan)


if __name__=="__main__":
    asyncio.run(main())
