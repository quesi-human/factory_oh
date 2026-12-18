import secrets
import threading
import time
import webbrowser
from http.server import ThreadingHTTPServer
from pathlib import Path

from web_handler import Handler
from field import connect
from team_dispatch import dispatch, decode, color_name, STATIONS
from agent import Conversation, validate


class Panel:
    def __init__(self,cfg,enabled):
        self.cfg=cfg
        self.enabled=enabled
        self.lock=threading.RLock()
        self.info=None
        self.notice="Pi 연결 대기"
        self.plan=None
        self.revision=0
        self.updated=0

    def refresh(self,info):
        with self.lock:
            if (bool(self.info)!=bool(info) or info and
                    (self.info["ticket"]!=info["ticket"] or self.info["fsm"]["job_id"]!=info["fsm"]["job_id"])):
                self.revision+=1
                self.plan=None
                self.notice="Pi 연결됨" if info else "Pi 재접속 중"
            self.info=info
            self.updated=time.monotonic()

    def monitor(self):
        while True:
            try:
                with connect(self.cfg) as hub:
                    while True:
                        self.refresh(hub.table())
                        time.sleep(.25)
            except (OSError,ValueError) as exc:
                self.refresh(None)
                self.notice=str(exc)
                time.sleep(1)

    def snapshot(self):
        current=self.info if time.monotonic()-self.updated<2 else None
        return dict(info=current,enabled=self.enabled,profile=self.cfg["profile"],
                    host=self.cfg["pi"],revision=self.revision,notice=self.notice,
                    plan=self.plan["reply"] if current and self.plan else None)

    def generate(self,text,revision):
        try:
            plan=Conversation("qwen3.5:2b").propose(text)
            steps=validate(plan)
            if len(steps)!=1 or steps[0]["skill"]!="select" or steps[0]["destination"] not in STATIONS:
                raise ValueError("색상 한 가지와 목적지를 지정해 블록 한 개 선별 배송을 요청하세요.")
            item=steps[0]
            label=color_name(item["target"])
            plan["reply"]=f"{label} 블록 1개 선별·집기 → {STATIONS[item['destination']]} → 놓기 → 복귀"
            notice=plan["reply"]
        except Exception as exc:
            plan=None
            notice="계획 거부 · "+str(exc)[:120]
        with self.lock:
            if self.revision==revision:
                self.plan=plan
                self.notice=notice
                self.revision+=1

    def action(self,msg):
        if not self.enabled or not self.snapshot()["info"] or msg["revision"]!=self.revision:
            raise ValueError("읽기 전용 또는 상태 갱신 필요")
        step=self.info["fsm"]
        op=msg["op"]
        self.revision+=1
        pending,self.plan=self.plan,None
        if op in ("plan","qwen"):
            if step["phase"] not in ("IDLE","COMPLETE"):
                raise ValueError("현재 작업 확인 필요")
            self.notice="계획 미확정"
            if op=="qwen":
                text=msg["text"].strip()
                if not 1<=len(text)<=500:
                    raise ValueError("명령 길이 확인")
                self.notice="로컬 Ollama 응답 대기"
                threading.Thread(target=self.generate,args=(text,self.revision),daemon=True).start()
                return
            plan=dispatch(decode(msg["text"].encode()))
            self.notice=plan["reply"].replace("모의 ","실기 " if self.cfg["profile"]=="field" else "모의 ")
            if plan["steps"]:
                self.plan=plan
            return
        if op=="clear":
            self.notice="계획 삭제"
            return
        with connect(self.cfg) as hub:
            if op=="abort" and step["step_id"] and step["job_id"]==msg.get("job"):
                hub.request(op="abort",job_id=step["job_id"])
                self.notice="서버 중단 요청 완료 · 장비별 정지 확인 필요"
            elif op=="start" and pending:
                fresh=hub.table()["fsm"]
                if fresh["job_id"]!=step["job_id"] or fresh["phase"] not in ("IDLE","COMPLETE"):
                    raise ValueError("작업 상태 변경")
                item=pending["steps"][0]
                self.notice="전송 결과 미확인 · Pi 상태 확인"
                hub.request(op="start",mode="select",approved=True,color=item["target"],
                            destination=item["destination"],ticket=self.info["ticket"])
                self.notice="승인 작업 전송 완료"
            else:
                raise ValueError("계획 또는 작업 ID 확인 필요")


def launch(cfg,enabled):
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as srv:
        srv.app=Panel(cfg,enabled)
        srv.host="127.0.0.1:"+str(srv.server_port)
        srv.key=secrets.token_hex(24)
        srv.page=Path(__file__).with_name("field_panel.html").read_bytes().replace(b"__SESSION__",srv.key.encode())
        threading.Thread(target=srv.app.monitor,daemon=True).start()
        url="http://"+srv.host+"/"
        print(url,flush=True)
        webbrowser.open(url)
        srv.serve_forever()
