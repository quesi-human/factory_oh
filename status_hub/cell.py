import heapq
from arm_buffer import ArmBuffer
import json
from pathlib import Path

HOME = (1650, 1650)
GOALS = {"A": (350, 650), "B": (1650, 650)}
FIXED = {"Dobot": (50, 1500, 450, 1900), "Belt": (500, 1625, 1350, 1875),
         "A": (100, 50, 600, 350), "B": (1400, 50, 1900, 350)}
BLOCK = (1600, 1000, 1700, 1060)
STEP = 50
RADIUS = 270


def free(point, extra=(), radius=RADIUS):
    x, y = point
    if min(x, y, 2000-x, 2000-y) < radius:
        return False
    for a,b,c,d in (*FIXED.values(), *extra):
        if max(a-x,0,x-c)**2 + max(b-y,0,y-d)**2 <= radius**2:
            return False
    return True


def route(start, end, extra=()):
    if not free(start,extra) or not free(end,extra):
        return []
    if {start,end} == {HOME,GOALS["A"]}:
        first,last=(start[0],1050),(end[0],1050)
        legs=[route(start,first,extra),route(first,last,extra),route(last,end,extra)]
        if all(legs):
            return legs[0][:-1]+legs[1][:-1]+legs[2]
    initial=(start,(0,0))
    queue = [(0,0,initial)]
    cost, parent = {initial:0}, {initial:None}
    while queue:
        _, g, node = heapq.heappop(queue)
        if g != cost[node]:
            continue
        point,heading=node
        if point == end:
            path = []
            while node is not None:
                path.append(node[0])
                node = parent[node]
            return path[::-1]
        x,y = point
        for dx,dy in [(0,-STEP),(-STEP,0),(0,STEP),(STEP,0)]:
            n = x+dx,y+dy
            key=(n,(dx,dy))
            score=g+STEP+(0 if heading in ((0,0),(dx,dy)) else 75)
            if score >= cost.get(key,float("inf")) or not free(n,extra):
                continue
            if not free((x+dx/2,y+dy/2),extra):
                continue
            cost[key], parent[key] = score,node
            h = abs(n[0]-end[0])+abs(n[1]-end[1])
            heapq.heappush(queue,(score+h,score,key))
    return []


def replan(path, index, observed):
    here=path[index]
    replacement=route(here,path[-1],observed)
    if not replacement:
        return "STOP", [here]
    return ("DETOUR" if replacement!=path[index:] else "CONTINUE"), replacement


class DeviceTwin:
    def __init__(self, obstacles=()):
        self.position = HOME
        self.belt = None
        self.arm = ArmBuffer()
        self.obstacles = obstacles
        self.seen = set()

    def act(self, step):
        phase, job = step["phase"],step["job_id"]
        dest = step["context"].get("destination")
        if step["step_id"] in self.seen:
            raise ValueError("duplicate_step")
        self.seen.add(step["step_id"])
        if phase == "FEED":
            return {"fed": True}
        if phase == "TO_END":
            self.belt=job
            return dict(arrived=True,belt_stopped=True)
        if phase in ("EJECT","KEEP"):
            if self.belt!=job:
                return {}
            self.belt=None
            if phase=="EJECT":
                return dict(cleared=True,motor_home=True)
            return dict(retained=True,belt_stopped=True)
        if phase == "TO_CAMERA":
            self.belt = job
            return {"arrived": True}
        if phase == "SORT":
            arrived = self.belt == job and dest in GOALS
            self.belt = None
            return {"arrived": arrived, "branch": dest}
        if phase == "PICK":
            if self.arm.phase!="IDLE":
                return {"holding": False}
            token=self.arm.start(job)
            self.arm.enqueue(token,[[i]*6 for i in range(8)])
            measured=self.arm.tick()
            return {"holding": self.arm.hold(job,measured,True,True)}
        if phase == "PLACE":
            if self.arm.job != job or self.arm.phase!="HOLD":
                return {"released": False}
            self.arm.place(job,True)
            self.arm.released()
            return {"released": True}
        if phase not in ("DOCK","DELIVER","RETURN"):
            raise ValueError("unknown_step")
        target = GOALS[dest] if phase == "DELIVER" else HOME
        path = route(self.position,target,self.obstacles)
        if path:
            self.position = path[-1]
        return dict(arrived=bool(path), stationary=True, distance_mm=max(0,len(path)-1)*STEP,
                    station=dest if phase=="DELIVER" else "HOME")


def save_maps():
    root = Path(__file__).with_name("maps")
    root.mkdir(exist_ok=True)
    for name,obs in (("cell",()),("detour",(BLOCK,))):
        pixels = bytes(254 if free((10*x+5,10*y+5),obs,0) else 0
                       for y in reversed(range(200)) for x in range(200))
        (root/(name+".pgm")).write_bytes(b"P5\n200 200\n255\n"+pixels)
        (root/(name+".yaml")).write_text(f"image: {name}.pgm\nmode: trinary\nresolution: 0.01\n"
            "origin: [0.0, 0.0, 0.0]\nnegate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.196\n")
    paths = {dest:route(HOME,goal) for dest,goal in GOALS.items()}
    status, remaining = replan(paths["B"],4,(BLOCK,))
    assert status == "DETOUR"
    paths["detour_B"] = paths["B"][:4]+remaining
    paths["blocked"] = route(HOME,GOALS["B"],((0,1000,2000,1100),))
    (root/"simulation.json").write_text(json.dumps(dict(simulation_only=True, fixed_mm=FIXED,
        obstacle_mm=BLOCK, radius_mm=RADIUS, paths_mm=paths),indent=1))


if __name__ == "__main__":
    save_maps()
