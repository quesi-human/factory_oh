import shutil
import subprocess
import threading
import time
import tkinter as tk
from queue import SimpleQueue
from urllib.request import urlopen

from agent import Conversation, validate
from drive_link import DriveLink
from drive_sim import Drive
from drive_window import Window, BG, INK, MINT, PANEL, FONT

NAMES = {"FEED":"블록 투입","TO_END":"끝단 이송","CLASSIFY":"색상 확인",
         "EJECT":"배출","KEEP":"선별","DOCK":"인계 대기","PICK":"집기",
         "DELIVER":"배송","PLACE":"놓기","RETURN":"복귀","COMPLETE":"완료",
         "IDLE":"준비","FAULT":"오류","TO_CAMERA":"카메라 이동","SORT":"분류"}


def prepare(plan):
    steps = validate(plan)
    converted = False
    for step in steps:
        if step["skill"]=="deliver":
            if not step["target"].endswith("-block"):
                raise ValueError("이 지도에서는 블록만 배송할 수 있습니다.")
            step.update(skill="select",target=step["target"].split("-")[0])
            converted = True
    if converted:
        validate(plan)
        plan["reply"]="컨베이어 선별 후 "+plan["reply"]
    return plan


class LiveWindow(Window):
    reset_label = "취소 / 초기화"

    def __init__(self,root):
        self.chat = Conversation("qwen3.5:2b")
        self.answers = SimpleQueue()
        self.plan = self.link = self.ollama = None
        self.thinking = False
        self.count = 0
        self.closed = threading.Event()
        self.line = tk.StringVar(root,value="파란 블록 한 개만 골라서 창고 2로 보내 줘")
        self.notice = tk.StringVar(root,value="명령을 입력하고 계획을 확인하세요.")
        root.configure(bg=BG)
        bar=tk.Frame(root,bg=BG)
        bar.pack(fill="x",padx=22,pady=(10,0))
        self.entry=tk.Entry(bar,textvariable=self.line,bg=PANEL,fg=INK,insertbackground=INK,
                            relief="flat",font=(FONT,12))
        self.entry.pack(side="left",fill="both",expand=True)
        self.entry.bind("<Return>",lambda _: self.propose())
        self.send=tk.Button(bar,text="계획 요청",command=self.propose,bg=MINT,
                            relief="flat",font=(FONT,10,"bold"),padx=14)
        self.send.pack(side="left",padx=(6,0))
        tk.Label(root,textvariable=self.notice,bg=BG,fg=MINT,font=(FONT,10,"bold"),
                 anchor="w",width=94).pack(fill="x",padx=22,pady=(4,0))
        super().__init__(root)
        root.title("Factory OH   /   AI 명령 · TCP 주행 모의 시험")
        root.protocol("WM_DELETE_WINDOW",self.close)
        self.entry.focus_set()

    def choose(self,parent,title,var,options,fn=None):
        if var is self.dest:
            self.phase=self.label(parent,"TCP  ·  명령 대기",11,MINT)
            self.phase.pack(anchor="w",pady=(8,4))
            self.progress=self.label(parent,"가상 장비 5대",10)
            self.progress.pack(anchor="w",pady=(0,5))
            self.vision=self.label(parent,"모의 카메라 2대  ·  대기",10,MINT)
            self.vision.pack(anchor="w")
        else:
            super().choose(parent,title,var,options,fn)

    def model(self,text):
        try:
            for i in range(40):
                if self.closed.is_set():
                    return
                try:
                    with urlopen("http://127.0.0.1:11434/api/tags",timeout=.6):
                        break
                except OSError:
                    if i==0 and shutil.which("ollama"):
                        self.ollama=subprocess.Popen(["ollama","serve"],
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
                            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    time.sleep(.2)
            else:
                raise RuntimeError("Ollama 서버와 qwen3.5:2b 설치를 확인하세요.")
            self.answers.put(prepare(self.chat.propose(text)))
        except Exception as exc:
            self.answers.put(str(exc))

    def propose(self):
        if self.thinking or self.link or not self.line.get().strip():
            return
        self.plan=None
        self.thinking=True
        self.notice.set("Qwen  ·  계획 생성 중")
        threading.Thread(target=self.model,args=(self.line.get().strip(),),daemon=True).start()

    def start(self):
        if not self.plan or self.link or self.thinking or self.line.get().strip():
            return
        plan,self.plan=self.plan,None
        self.drive=Drive()
        self.pending=None
        self.link=DriveLink()
        self.vision.config(text="모의 카메라 2대  ·  대기")
        self.count=0
        self.notice.set(plan["reply"])
        threading.Thread(target=self.link.run,args=(plan,),daemon=True).start()

    def begin_trip(self,destination):
        self.dest.set(destination)
        super().start()

    def reset(self):
        if self.link:
            self.link.cancel.set()
            self.drive.pause()
            self.notice.set("모의 작업 중단 중")
        elif not self.thinking:
            super().reset()
            self.chat.reset()
            self.plan=None
            self.notice.set("계획을 초기화했습니다.")
            self.phase.config(text="TCP  ·  명령 대기")
            self.progress.config(text="가상 장비 5대")
            self.vision.config(text="모의 카메라 2대  ·  대기")

    def close(self):
        self.closed.set()
        if self.link:
            self.link.cancel.set()
        if self.ollama and self.ollama.poll() is None:
            self.ollama.terminate()
        self.root.destroy()

    def receive(self):
        while not self.answers.empty():
            plan=self.answers.get()
            self.thinking=False
            if isinstance(plan,str):
                self.notice.set("계획 오류  ·  "+plan[:78])
                continue
            self.notice.set(plan["reply"][:90])
            if plan["steps"]:
                self.plan=plan
            self.line.set("")
        while self.link and not self.link.events.empty():
            kind,data=self.link.events.get()
            if kind=="vision":
                if data["confirmed"]:
                    obj=data["objects"][0]
                    self.vision.config(text=f"ID {obj['id']}  ·  {obj['color']}  ·  상단 {obj['top_px']} px")
                else:
                    self.vision.config(text="미확정  ·  "+data["reason"])
                continue
            if kind=="phase":
                self.link.accept(data,self)
                ctx=data["context"]
                if data["phase"]=="DELIVER":
                    self.count+=1
                self.phase.config(text="TCP  ·  "+NAMES.get(data["phase"],data["phase"]))
                self.progress.config(text=f"배송 {self.count}회   /   현재 배출 {ctx.get('rejected',0)}개")
                continue
            if self.link.cancel.is_set():
                msg="작업 취소"
            elif kind=="error":
                msg="연결 오류  ·  "+data[:60]
            elif data and data[-1].get("phase")=="FAULT":
                msg="공정 중단  ·  "+data[-1]["reason"]
            elif data and "message" in data[-1]:
                msg="   ".join(r["device"]+" "+str(r["state"]) for r in data[-1]["message"])
            else:
                msg=f"배송 {self.count}회 완료" if self.count else "끝단 선별 완료"
            self.notice.set(msg)
            self.drive.pause()
            self.phase.config(text="TCP  ·  세션 종료")
            self.link=None

    def loop(self):
        self.receive()
        if self.link:
            for _ in range(self.speed.get()):
                if self.pending and self.drive.distance>=200:
                    self.change()
                self.link.advance(self.drive)
        self.draw()
        busy=self.link or self.thinking
        self.send.config(state="disabled" if busy else "normal")
        self.entry.config(state="disabled" if busy else "normal")
        ready=self.plan and not busy and not self.line.get().strip()
        self.start_btn.config(text="계획 승인 및 실행",state="normal" if ready else "disabled")
        if not self.link:
            self.stop_btn.config(state="disabled")
        self.root.after(50,self.loop)


if __name__=="__main__":
    root=tk.Tk()
    LiveWindow(root)
    root.mainloop()
