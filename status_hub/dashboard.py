import argparse
import base64
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from queue import SimpleQueue
import secrets
import subprocess
import threading
import time
from urllib.request import urlopen
import webbrowser

import cv2
import numpy as np

from agent import Conversation
from drive_link import DriveLink
from drive_sim import Drive, SCENES, DT
from live_drive import NAMES, prepare
from pair_tracker import PairTracker
from team_dispatch import dispatch, decode, request

ROOT=Path(__file__).resolve().parent
PALETTE=dict(red=(55,66,234),blue=(241,126,44),yellow=(24,194,246),green=(107,199,36))
LABEL=dict(red="빨강",blue="파랑",green="초록",yellow="노랑")
TRANSFORM=cv2.getRotationMatrix2D((200,100),12,.94)
TRANSFORM[:,2]+=[-12,7]


def views(color,x):
    y=np.arange(200)[:,None]
    u=np.arange(400)[None,:]
    gray=49+9*np.cos(y/22)+4*np.sin(u/14)+3*np.cos((u-x)/3)
    gray+=np.random.default_rng(44).normal(0,3,(200,400))
    frame=cv2.cvtColor(gray.astype("uint8"),cv2.COLOR_GRAY2BGR)
    for i in range(x%84,400,84):
        cv2.line(frame,(i,0),(i,199),(32,)*3,2)
    for j in (19,180):
        cv2.rectangle(frame,(0,j-11),(399,j+11),(23,)*3,-1)
        cv2.rectangle(frame,(0,j-7),(399,j+7),(115,)*3,-1)
        cv2.line(frame,(0,j-6),(399,j-6),(190,)*3,2)
        for i in range(20,400,64):
            cv2.circle(frame,(i,j),4,(41,)*3,-1)
            cv2.circle(frame,(i,j),2,(170,)*3,-1)
    cv2.rectangle(frame,(x-31,69),(x+42,144),(22,)*3,-1)
    bgr=PALETTE[color]
    cv2.rectangle(frame,(x-35,65),(x+35,136),bgr,-1)
    cv2.rectangle(frame,(x-32,68),(x+32,132),tuple(min(255,v+16) for v in bgr),2)
    cv2.line(frame,(x-35,134),(x+35,134),tuple(v//2 for v in bgr),4)
    return cv2.warpAffine(frame,TRANSFORM,(400,200),borderValue=(19,)*3),frame


def encode(images):
    return [base64.b64encode(cv2.imencode(".jpg",im,[cv2.IMWRITE_JPEG_QUALITY,84])[1]).decode()
            for im in images]


class Camera:
    def __init__(self,send):
        self.send=send
        self.tracker=PairTracker(np.vstack([cv2.invertAffineTransform(TRANSFORM),[0,0,1]]))

    def __call__(self,step,sequence):
        colors=sequence.split(",")
        color=colors[step["context"].get("rejected",0)%len(colors)]
        self.tracker.clear()
        for x in (104,126,148,170,192,208,208):
            images=views(color,x)
            report=self.tracker.update(*images)
            self.send(("frame",encode(images)))
            time.sleep(.075)
        self.send(("vision",report))
        return dict(confirmed=report["confirmed"],color=report.get("color"))


class Dashboard:
    def __init__(self,jetson=None):
        self.jetson=jetson
        self.lock=threading.RLock()
        self.chat=Conversation("qwen3.5:2b")
        self.events=SimpleQueue()
        self.log=deque(maxlen=120)
        self.ollama=None
        self.link=None
        self.revision=0
        self.speed=2
        self.reset()
        self.record("관제 서버 시작")
        self.record("가상 장비 5대 · 승인 대기")

    def record(self,text):
        self.log.appendleft([datetime.now().strftime("%H:%M:%S"),text])

    def reset(self):
        self.revision+=1
        self.drive=Drive()
        self.frames=encode(views("blue",182))
        self.preview=True
        self.rows=[]
        self.plan=None
        self.vision=None
        self.pending=False
        self.phase="IDLE"
        self.state="대기"
        self.notice="명령을 입력하거나 예시 계획을 선택하세요."
        self.completed=self.rejected=0
        self.job=None

    def begin_trip(self,destination):
        scene=self.drive.scene
        self.scene=scene
        self.drive=Drive()
        self.pending=scene!="clear"
        self.drive.start(destination)

    def generate(self,source,text,rev,chat):
        try:
            if source=="jetson":
                result=dispatch(request(self.jetson,text))
            else:
                for i in range(30):
                    try:
                        with urlopen("http://127.0.0.1:11434/api/tags",timeout=.6):
                            break
                    except OSError:
                        if i==0 and (not self.ollama or self.ollama.poll() is not None):
                            self.ollama=subprocess.Popen(["ollama","serve"],stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                        time.sleep(.25)
                else:
                    raise RuntimeError("Ollama 연결 실패")
                result=prepare(chat.propose(text))
                if any(s["skill"]=="deliver" for s in result["steps"]):
                    raise ValueError("블록 선별 배송을 요청하세요.")
            self.events.put((rev,result,None))
        except Exception as exc:
            self.events.put((rev,None,str(exc)[:120]))

    def offer(self,result):
        self.plan=result if result["steps"] else None
        self.state="승인 대기" if self.plan else "대기"
        self.notice=result["reply"]
        self.record(self.notice)

    def action(self,msg):
        op=msg["op"]
        if msg.get("revision")!=self.revision:
            raise ValueError("화면이 갱신되었습니다. 다시 확인하세요.")
        if op=="speed" and type(msg["value"]) is int and msg["value"] in (1,2,5):
            self.speed=msg["value"]
        elif op=="scene" and msg["value"] in SCENES:
            self.pending=False
            self.drive.change(msg["value"])
            self.record({"clear":"경로 장애물 해제","wall":"통로 차단","detour":"우회 장애물 배치"}[msg["value"]])
        elif op=="pause" and self.link and not self.link.cancel.is_set() and self.drive.phase in ("DELIVER","RETURN"):
            if self.drive.paused:
                self.drive.resume()
            else:
                self.drive.pause()
            self.record("주행 정지" if self.drive.paused else "주행 재개")
        elif op=="cancel":
            if self.link:
                self.link.cancel.set()
                self.drive.pause()
                self.state="취소 중"
            else:
                self.chat=Conversation("qwen3.5:2b")
                self.reset()
                self.record("계획 초기화")
        elif self.link or self.state=="계획 생성":
            raise ValueError("현재 작업 중입니다.")
        elif op=="approve" and self.plan:
            plan=self.plan
            scene=self.drive.scene
            self.reset()
            self.drive.change(scene)
            self.state="실행 중"
            self.notice=plan["reply"]
            self.record("승인 · 가상 TCP 세션 시작")
            stream=SimpleQueue()
            self.link=DriveLink(lambda rows:stream.put(("rows",rows)),Camera(stream.put))
            self.stream=stream
            threading.Thread(target=self.link.run,args=(plan,),daemon=True).start()
        elif op=="plan":
            source=msg["source"]
            self.revision+=1
            self.plan=None
            self.state="대기"
            self.notice="계획을 확인하세요."
            if source=="example":
                self.offer(dispatch(decode((ROOT/"team_delivery.json").read_bytes())))
            elif source=="json":
                self.offer(dispatch(decode(msg["text"].encode())))
            elif source=="qwen" or source=="jetson" and self.jetson:
                text=msg["text"].strip()
                if not 1<=len(text)<=500:
                    raise ValueError("명령을 1~500자로 입력하세요.")
                self.state="계획 생성"
                self.notice="모델 응답 대기 중"
                threading.Thread(target=self.generate,args=(source,text,self.revision,self.chat),daemon=True).start()
            else:
                raise ValueError("모델 설정을 확인하세요.")
        else:
            raise ValueError("현재 사용할 수 없는 명령입니다.")

    def tick(self):
        while not self.events.empty():
            rev,result,error=self.events.get()
            if rev==self.revision:
                if error:
                    self.state="오류"
                    self.notice=error
                    self.record(error)
                else:
                    self.offer(result)
        while self.link and (not self.stream.empty() or not self.link.events.empty()):
            kind,data=(self.stream if not self.stream.empty() else self.link.events).get()
            if kind=="rows":
                self.rows=data
            elif kind=="frame":
                self.frames=data
                self.preview=False
                self.vision=None
            elif kind=="vision":
                self.vision=data
                self.record("검출 · "+LABEL[data["color"]] if data["confirmed"] else "검출 미확정")
            elif kind=="phase":
                self.link.accept(data,self)
                self.phase=data["phase"]
                self.job=data["job_id"]
                self.record(NAMES.get(self.phase,self.phase))
                if self.phase=="FEED" and data["context"].get("rejected",0)>0:
                    self.rejected+=1
                if self.phase=="COMPLETE" and data["context"].get("destination"):
                    self.completed+=1
            else:
                self.drive.pause()
                if self.link.cancel.is_set():
                    self.state,self.notice="취소","모의 작업 취소"
                elif kind=="error" or data and data[-1].get("phase")=="FAULT":
                    self.state="오류"
                    self.notice=data if kind=="error" else data[-1]["reason"]
                else:
                    self.state="완료"
                    self.completed=sum(r.get("phase")=="COMPLETE" and bool(r["context"].get("destination")) for r in data)
                    self.notice=f"배송 {self.completed}회 완료" if self.completed else "요청 처리 완료"
                    if data and "message" in data[-1]:
                        self.notice="조회 시점 · "+str(sum(r["connection"]=="online" for r in data[-1]["message"]))+"대 온라인"
                self.rows=[]
                self.record(self.notice)
                self.link=None
                self.revision+=1
        if self.link:
            for _ in range(self.speed):
                if self.pending and self.drive.distance>=200:
                    self.drive.change(self.scene)
                    self.record("통로 차단 · 정지" if self.drive.paused else "우회 장애물 투입")
                    self.pending=False
                self.link.advance(self.drive)

    def snapshot(self):
        d=self.drive
        return dict(revision=self.revision,state=self.state,notice=self.notice,ready=bool(self.plan),
                    active=bool(self.link),phase=NAMES.get(self.phase,self.phase),job=self.job,
                    rows=self.rows,log=list(self.log),completed=self.completed,rejected=self.rejected,
                    preview=self.preview,frames=self.frames,vision=self.vision,jetson=bool(self.jetson),
                    drive=dict(xy=d.xy,heading=d.heading,path=d.path,history=d.history,
                        distance=d.distance,speed=self.speed,v=d.v,destination=d.destination,
                        paused=d.paused,phase=d.phase,scene=self.scene if self.pending else d.scene,
                        obstacles=SCENES[d.scene],elapsed=round(d.elapsed,1)))


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def respond(self,obj,status=200):
        html=isinstance(obj,bytes)
        raw=obj if html else json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",("text/html" if html else "application/json")+"; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except OSError:
            pass

    def do_GET(self):
        if self.headers.get("Host")!=self.server.host:
            return self.respond({},403)
        if self.path=="/":
            return self.respond(self.server.page)
        if self.path!="/state":
            return self.respond({},404)
        with self.server.app.lock:
            state=self.server.app.snapshot()
        self.respond(state)

    def do_POST(self):
        srv=self.server
        if (self.path!="/action" or self.headers.get("Host")!=srv.host
                or self.headers.get("X-Session")!=srv.key
                or self.headers.get("Origin")!="http://"+srv.host):
            return self.respond({},403)
        try:
            n=int(self.headers.get("Content-Length",0))
            if not 0<n<=32768:
                raise ValueError("요청 크기 오류")
            msg=json.loads(self.rfile.read(n))
            with srv.app.lock:
                srv.app.action(msg)
        except (ValueError,KeyError,TypeError,AttributeError,RecursionError) as exc:
            return self.respond(dict(error=str(exc)[:140]),400)
        self.respond(dict(ok=True))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--jetson")
    parser.add_argument("--no-browser",action="store_true")
    args=parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as srv:
        srv.app=app=Dashboard(args.jetson)
        srv.host="127.0.0.1:"+str(srv.server_port)
        srv.key=secrets.token_hex(24)
        srv.page=(ROOT/"dashboard.html").read_bytes().replace(b"__SESSION__",srv.key.encode())
        url="http://"+srv.host+"/"
        print(url,flush=True)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        if not args.no_browser:
            webbrowser.open(url)
        try:
            while True:
                with app.lock:
                    app.tick()
                time.sleep(DT)
        except KeyboardInterrupt:
            pass
        finally:
            if app.link:
                app.link.cancel.set()
            if app.ollama and app.ollama.poll() is None:
                app.ollama.terminate()
            srv.shutdown()


if __name__=="__main__":
    main()
