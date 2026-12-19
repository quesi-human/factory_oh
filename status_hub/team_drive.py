import threading
import tkinter as tk
from tkinter import filedialog
from pathlib import Path

from drive_window import BG, INK, PANEL, FONT
from live_drive import LiveWindow
from team_dispatch import request, from_file, dispatch


class TeamWindow(LiveWindow):
    def __init__(self,root):
        self.source = tk.StringVar(root,value="cjw@cjw-desktop")
        self.origin = ""
        row=tk.Frame(root,bg=BG)
        row.pack(fill="x",padx=22,pady=(6,0))
        tk.Label(row,text="JETSON  /  SSH",bg=BG,fg=INK,font=(FONT,10)).pack(side="left")
        self.host=tk.Entry(row,textvariable=self.source,width=28,font=(FONT,10),
                           bg=PANEL,fg=INK,insertbackground=INK)
        self.host.pack(side="left",padx=10)
        self.files=[]
        for label,action in (("계획 JSON 열기",self.open_file),("예시 계획",self.example)):
            button=tk.Button(row,text=label,command=action,font=(FONT,10),relief="flat")
            button.pack(side="right",padx=4)
            self.files.append(button)
        super().__init__(root)
        camera_row=tk.Frame(root,bg=BG)
        camera_row.pack(before=row,fill="x",padx=22)
        self.camera=tk.StringVar(value="0")
        camera=tk.Entry(camera_row,textvariable=self.camera,width=5)
        camera.pack(side="left")
        self.live=tk.BooleanVar(value=False)
        switch=tk.Checkbutton(camera_row,text="요청 시 PC 카메라 한 장을 Jetson으로 전송",variable=self.live)
        switch.pack(side="left")
        self.files.extend([camera,switch])
        root.title("Factory OH   /   Jetson VLM · TCP 모의 배송")
        self.line.set("빨간색 블록을 A 구역으로 옮겨줘")
        self.notice.set("SSH 계획 요청 또는 예시 계획을 선택하세요. 모든 동작은 가상 장비에서 실행됩니다.")
        self.send.config(text="Jetson에 계획 요청")

    def example(self):
        self.load(Path(__file__).with_name("team_delivery.json"),"예시")

    def open_file(self):
        path=filedialog.askopenfilename(filetypes=[("JSON","*.json")])
        if path:
            self.load(path,"파일")

    def load(self,path,origin):
        if self.link or self.thinking:
            return
        self.plan=None
        self.thinking=True
        self.origin=origin
        try:
            self.answers.put(dispatch(from_file(path)))
        except Exception as exc:
            self.answers.put(str(exc))

    def propose(self):
        if self.link or self.thinking:
            return
        self.plan=None
        self.thinking=True
        self.origin="Jetson"
        source=self.camera.get().strip() if self.live.get() else None
        self.notice.set("Jetson VLM  ·  "+("카메라 촬영 및 요청 중" if source is not None else "고정 이미지 기반 계획 요청 중"))
        threading.Thread(target=self.fetch,args=(self.source.get().strip(),self.line.get().strip(),source),
                         daemon=True).start()

    def fetch(self,host,command,source=None):
        try:
            jpeg=None
            if source is not None:
                if not source.isdecimal():
                    raise ValueError("카메라 번호 확인 필요")
                from block_stream import snapshot
                jpeg=snapshot(int(source))
            self.answers.put(dispatch(request(host,command,jpeg)))
        except Exception as exc:
            self.answers.put(str(exc))

    def receive(self):
        was_busy=self.thinking
        super().receive()
        if was_busy and not self.thinking:
            self.notice.set(self.origin+"  /  "+self.notice.get())
        state="disabled" if self.link or self.thinking else "normal"
        for item in [self.host,*self.files]:
            item.config(state=state)


if __name__=="__main__":
    root=tk.Tk()
    TeamWindow(root)
    root.mainloop()
