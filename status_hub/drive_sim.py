import math

from cell import BLOCK, GOALS, HOME, STEP, free, route

WALL = (0, 1000, 2000, 1100)
SCENES = {"clear": (), "detour": (BLOCK,), "wall": (WALL,)}
DT = .05


def clear_line(a, b, obstacles):
    length = round(math.dist(a, b))
    return all(free((a[0]+(b[0]-a[0])*i/max(1,length),
                     a[1]+(b[1]-a[1])*i/max(1,length)), obstacles)
               for i in range(length+1))


class Drive:
    def __init__(self):
        self.xy = HOME
        self.heading = -90
        self.destination = None
        self.phase = "IDLE"
        self.scene = "clear"
        self.path = []
        self.history = [HOME]
        self.events = []
        self.distance = 0
        self.elapsed = 0
        self.v = self.w = 0
        self.hold = 0
        self.paused = False

    def event(self, name):
        self.events.append(dict(time_s=round(self.elapsed,2),event=name,
                                position_mm=self.xy,phase=self.phase,scene=self.scene))

    def start(self, destination):
        if destination not in GOALS or self.phase not in ("IDLE","COMPLETE"):
            raise ValueError("Reset or complete the current trip first")
        scene = self.scene
        self.__init__()
        self.scene = scene
        self.destination = destination
        self.phase = "DELIVER"
        self.plan()

    def change(self, scene):
        if scene not in SCENES:
            raise ValueError(scene)
        if scene == self.scene:
            return
        self.scene = scene
        self.v = self.w = 0
        self.event("MAP")
        if self.phase in ("DELIVER","RETURN") and not self.paused:
            self.plan()

    def pause(self):
        if self.phase in ("DELIVER","RETURN","DROP"):
            self.paused = True
            self.v = self.w = 0
            self.event("PAUSE")

    def resume(self):
        if self.paused:
            self.paused = False
            if self.phase != "DROP":
                self.plan()
            self.event("RESUME")

    def plan(self):
        target = HOME if self.phase=="RETURN" else GOALS[self.destination]
        obs = SCENES[self.scene]
        x,y = self.xy
        anchors = {(a,b) for a in (x-x%STEP,x+(-x)%STEP)
                         for b in (y-y%STEP,y+(-y)%STEP)}
        candidates = []
        for point in sorted(anchors):
            if clear_line(self.xy,point,obs):
                path = route(point,target,obs)
                if path:
                    candidates.append(path)
        if not candidates:
            self.path = []
            self.paused = True
            self.v = self.w = 0
            self.event("BLOCKED")
            return
        path = min(candidates,key=lambda p:math.dist(self.xy,p[0])+STEP*(len(p)-1))
        self.path = path[1:] if path[0]==self.xy else path
        self.event("ROUTE")

    def tick(self):
        self.v = self.w = 0
        if self.paused or self.phase in ("IDLE","COMPLETE"):
            return
        self.elapsed += DT
        if self.phase=="DROP":
            self.hold -= 1
            if self.hold==0:
                self.phase = "RETURN"
                self.plan()
            return
        if not self.path:
            if self.phase=="DELIVER":
                self.phase = "DROP"
                self.hold = 20
            else:
                self.phase = "COMPLETE"
            self.event("ARRIVE")
            return
        x,y = self.xy
        dx,dy = self.path[0][0]-x,self.path[0][1]-y
        desired = round(math.degrees(math.atan2(dy,dx)))
        error = (desired-self.heading+180)%360-180
        if error:
            turn = max(-5,min(5,error))
            self.heading = (self.heading+turn+180)%360-180
            self.w = turn/DT
            return
        step = min(10,abs(dx)+abs(dy))
        new = (x+max(-step,min(step,dx)),y+max(-step,min(step,dy)))
        if not clear_line(self.xy,new,SCENES[self.scene]):
            self.paused = True
            self.event("BLOCKED")
            return
        self.v = step/DT
        self.distance += step
        self.xy = new
        self.history.append(new)
        if new==self.path[0]:
            self.path.pop(0)

    def report(self):
        return dict(simulation_only=True,destination=self.destination,phase=self.phase,
                    paused=self.paused,elapsed_s=round(self.elapsed,2),distance_mm=self.distance,
                    heading_deg=self.heading,events=self.events,trajectory_mm=self.history)
