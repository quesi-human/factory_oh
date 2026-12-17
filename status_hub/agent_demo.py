import argparse
import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from agent import Conversation, execute
from client import Client
from fsm import Process, COLORS
from mock_device import DEVICES, run_device
from server import Registry, start


def exercise(port,plan,ask,sequence,driver=None,cancel=None,camera=None):
    stop=threading.Event()
    with ThreadPoolExecutor(max_workers=5) as pool, Client("127.0.0.1",port) as hub:
        tasks=[pool.submit(driver,port,stop) if driver and d=="turtlebot3" else
               pool.submit(run_device,d,port,sequence,stop,delay=.18 if driver else .03,camera=camera)
               for d in DEVICES]
        try:
            deadline=time.monotonic()+10
            while not all(row["state"]=="ready" for row in hub.table()["message"]):
                if cancel and cancel.is_set():
                    return []
                for task in tasks:
                    if task.done():
                        task.result()
                if time.monotonic()>deadline:
                    raise TimeoutError("device startup")
                time.sleep(.05)
            return execute(plan,hub,ask,cancel)
        finally:
            stop.set()
            for task in tasks:
                task.result()


async def simulate(plan,ask=input,sequence="blue,red",driver=None,cancel=None,camera=None):
    async with await start("127.0.0.1",0,Registry(process=Process())) as server:
        return await asyncio.to_thread(exercise,server.sockets[0].getsockname()[1],plan,ask,sequence,driver,cancel,camera)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--model",default="qwen3.5:2b")
    parser.add_argument("--sequence",default="blue,red,green,yellow")
    args=parser.parse_args()
    if not set(args.sequence.split(",")) <= set(COLORS):
        parser.error("Use comma-separated red,blue,green,yellow")
    chat=Conversation(args.model)
    print("선별 모의 시험 · 매 계획마다 새 가상 장비 5대를 사용합니다.")
    while True:
        text=input("명령 (취소 / 종료) > ").strip()
        if text=="종료":
            return
        try:
            plan=chat.propose(text)
            print(plan["reply"])
            if not plan["steps"]:
                continue
            if any(s["skill"] not in ("status","select") for s in plan["steps"]):
                print("이 시험은 상태 조회와 색상 선별·배송만 지원합니다.")
                continue
            results=asyncio.run(simulate(plan,sequence=args.sequence))
            if not results:
                print("승인 취소")
            for result in results:
                if "message" in result:
                    print(result["message"])
                else:
                    ctx=result["context"]
                    print(result["phase"],result["job_id"],ctx["requested_color"],
                          ctx["destination"],"배출",ctx["rejected"],result["reason"] or "")
        except (ValueError,KeyError,OSError) as exc:
            print("진행 중단",exc)


if __name__=="__main__":
    main()
