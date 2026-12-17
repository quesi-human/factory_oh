import json
import math
import tkinter as tk
from tkinter import filedialog

from cell import FIXED, GOALS, HOME, RADIUS
from drive_sim import Drive, SCENES

BG, PANEL, INK, DIM = "#0b1321","#172538","#f2f6fc","#a6b9ce"
MINT, BLUE, RED = "#5fe1bd","#79bfff","#ff886e"
FONT = "Malgun Gothic"
PHASES = dict(IDLE="출발 대기", DELIVER="배송 중", DROP="하차 대기",
              RETURN="복귀 중", COMPLETE="왕복 완료")
LABELS = dict(clear="기본",detour="우회 시험",wall="통로 차단")


def point(x,y):
    return 20+x*.26,540-y*.26


class Window:
    def __init__(self, root):
        self.root = root
        root.title("Factory OH   /   주행 시뮬레이터")
        root.configure(bg=BG)
        root.resizable(False,False)
        self.drive = Drive()
        self.speed = tk.IntVar(value=2)
        self.dest = tk.StringVar(value="B")
        self.scene = tk.StringVar(value="clear")
        self.auto = tk.BooleanVar(value=True)
        self.pending = None
        self.label(root,"FACTORY OH     /     TURTLEBOT3                                 SIMULATION ONLY    •    2 m × 2 m",13,MINT).pack(anchor="w",padx=22,pady=(16,0))
        body=tk.Frame(root,bg=BG)
        body.pack(padx=14,pady=8)
        self.map=tk.Canvas(body,width=560,height=560,bg=BG,highlightthickness=0)
        self.map.pack(side="left")
        col=tk.Frame(body,bg=BG,width=286,height=548)
        col.pack(side="left",padx=(10,12))
        col.pack_propagate(False)
        self.state=self.label(col,"",18)
        self.state.pack(anchor="w")
        self.stats=self.label(col,"",10,DIM)
        self.stats.pack(anchor="w",pady=(2,10))
        self.choose(col,"배송 목적지",self.dest,{"A":"창고 1  ·  A","B":"창고 2  ·  B"})
        self.choose(col,"장애물",self.scene,LABELS,self.change)
        tk.Checkbutton(col,text="출발 200 mm 후 장애물 투입",variable=self.auto,
                       font=(FONT,10),bg=BG,fg=DIM,selectcolor=PANEL,activebackground=BG,
                       activeforeground=INK).pack(anchor="w")
        self.choose(col,"재생 속도",self.speed,{1:"1×",2:"2×",5:"5×"})
        self.start_btn=self.button(col,"왕복 시작",self.start,MINT)
        self.stop_btn=self.button(col,"일시 정지",self.toggle,BLUE)
        row=tk.Frame(col,bg=BG)
        row.pack(fill="x",pady=3)
        for text,fn in ((getattr(self,"reset_label","초기화"),self.reset),("기록 저장",self.save)):
            tk.Button(row,text=text,command=fn,bg=PANEL,fg=INK,relief="flat",
                      font=(FONT,10),pady=5).pack(side="left",expand=True,fill="x",padx=1)
        self.note=self.label(col,"",10,RED)
        self.note.pack(anchor="w",pady=4)
        self.label(root,"실선   주행 기록       ·       점선   예정 경로       ·       원   가상 점유 반경 270 mm       /       실측 전 모의 좌표",10,DIM).pack(pady=(0,12))
        root.bind("<Escape>",lambda _: self.drive.pause())
        self.loop()

    def label(self,parent,text,size,color=INK):
        return tk.Label(parent,text=text,font=(FONT,size,"bold"),bg=BG,fg=color,justify="left")

    def button(self,parent,text,fn,color):
        b=tk.Button(parent,text=text,command=fn,font=(FONT,11,"bold"),pady=6,
                    bg=color,fg=BG,relief="flat",disabledforeground="#546982")
        b.pack(fill="x",pady=3)
        return b

    def choose(self,parent,title,var,options,fn=None):
        self.label(parent,title,10,DIM).pack(anchor="w",pady=(5,3))
        row=tk.Frame(parent,bg=BG)
        row.pack(fill="x",pady=(0,4))
        for value,text in options.items():
            b=tk.Radiobutton(row,text=text,variable=var,value=value,indicatoron=False,
                        bg=PANEL,selectcolor="#306380",activebackground="#306380",fg=INK,
                        activeforeground=INK,font=(FONT,10),relief="flat",pady=5,command=fn)
            b.pack(side="left",expand=True,fill="x",padx=1)

    def reset(self):
        self.drive=Drive()
        self.pending=None
        self.scene.set("clear")

    def start(self):
        self.drive=Drive()
        self.pending=self.scene.get() if self.auto.get() and self.scene.get()!="clear" else None
        if not self.pending:
            self.drive.change(self.scene.get())
        self.drive.start(self.dest.get())

    def change(self):
        self.pending=None
        self.drive.change(self.scene.get())

    def toggle(self):
        if self.drive.paused:
            self.drive.resume()
        else:
            self.drive.pause()

    def save(self):
        self.drive.pause()
        path=filedialog.asksaveasfilename(defaultextension=".json",filetypes=[("JSON","*.json")])
        if path:
            with open(path,"w",encoding="utf8") as f:
                json.dump(self.drive.report(),f,indent=2)

    def loop(self):
        d=self.drive
        for _ in range(self.speed.get()):
            if self.pending and d.distance>=200:
                self.change()
            d.tick()
        self.draw()
        self.root.after(50,self.loop)

    def draw(self):
        c,d=self.map,self.drive
        c.delete("all")
        c.create_rectangle(20,20,540,540,fill="#101e30",outline="#536881")
        for n in range(46,540,26):
            c.create_line(n,20,n,540,fill="#203249")
            c.create_line(20,n,540,n,fill="#203249")
        for name,(x,y,u,v) in FIXED.items():
            c.create_rectangle(*point(x,v),*point(u,y),fill="#253e59",outline="#60809e")
            text={"A":"창고 1 · A","B":"창고 2 · B","Belt":"컨베이어    →","Dobot":"DOBOT"}[name]
            c.create_text(*point((x+u)/2,(y+v)/2),text=text,fill=INK,font=(FONT,11,"bold"))
        for x,y,u,v in SCENES[d.scene]:
            c.create_rectangle(*point(x,v),*point(u,y),fill=RED,outline="#ffccb8")
        for name,pos in dict(HOME=HOME,**GOALS).items():
            a,b=point(*pos)
            c.create_oval(a-5,b-5,a+5,b+5,fill=BLUE,outline="")
            c.create_text(a,b+28,text=name,fill=BLUE,font=(FONT,10,"bold"))
        for points,color,dash in ((d.history,MINT,()),([d.xy]+d.path,BLUE,(6,5))):
            if len(points)>1:
                c.create_line(*[point(*p) for p in points],fill=color,width=3,dash=dash)
        x,y=point(*d.xy)
        r=RADIUS*.26
        color=RED if d.paused else MINT
        c.create_oval(x-r,y-r,x+r,y+r,outline=color,dash=(3,4))
        c.create_oval(x-19,y-19,x+19,y+19,fill=color,outline=INK,width=2)
        angle=math.radians(d.heading)
        c.create_line(x,y,x+17*math.cos(angle),y-17*math.sin(angle),fill=BG,width=4,arrow="last")
        active=d.phase not in ("IDLE","COMPLETE")
        self.start_btn.config(state="disabled" if active else "normal")
        self.stop_btn.config(text="경로 확인 후 재개" if d.paused else "일시 정지",
                             state="normal" if active else "disabled")
        self.state.config(text=("정지" if d.paused else PHASES[d.phase])+"   /   "+(d.destination or self.dest.get()),fg=color)
        self.stats.config(text=f"X {d.xy[0]}    Y {d.xy[1]} mm     {d.heading}°\n{d.distance/1000:.2f} m    {d.elapsed:.1f} s    {d.v:.0f} mm/s")
        self.note.config(text="장애물 확인 후 재개하세요." if d.paused else
                         "장애물 투입 대기" if self.pending else "현재 지도  ·  "+LABELS[d.scene])


if __name__=="__main__":
    root=tk.Tk()
    Window(root)
    root.mainloop()
