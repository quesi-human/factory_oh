"""Pure simulation. Reopen a copy of the saved station in a new RoboDK process."""
import json, sys, math, time
from pathlib import Path
sys.path.insert(0,r"C:\RoboDK\Python")
from robodk.robolink import Robolink, RUNMODE_SIMULATE
from robodk.robomath import transl, rotz
root=Path(__file__).resolve().parent
scene=json.loads((root.parent/"status_hub/maps/simulation.json").read_text())
assert scene["simulation_only"]
visible="--show" in sys.argv
args=["-NEWINSTANCE","-Settings=LicenseLoad","-EXIT_LAST_COM"]
if not visible:
    args.append("-NOUI")
rdk=Robolink(args=args)
try:
    rdk.setRunMode(RUNMODE_SIMULATE)
    station=rdk.AddFile(str(root/"Mobile/Delivery.rdk"))
    base=rdk.Item("AGV")
    assert station.Valid() and base.Valid() and len(base.Childs())==11
    rdk.Render(visible)
    yaw=math.pi
    def move(x,y,angle):
        base.setPose(transl(x,y,0)*rotz(angle))
        if visible:
            time.sleep(.07)
    def turn(x,y,target):
        global yaw
        diff=math.atan2(math.sin(target-yaw),math.cos(target-yaw))
        count=max(1,math.ceil(abs(diff)*6))
        for n in range(1,count+1):
            move(x,y,yaw+diff*n/count)
        yaw=target
    for dest in ("A","B","detour_B"):
        pts=scene["paths_mm"][dest]
        for direction in (pts,pts[::-1]):
            for (x,y),(u,v) in zip(direction,direction[1:]):
                theta=math.atan2(v-y,u-x)
                if abs(theta-yaw)>1e-6:
                    turn(x,y,theta)
                move(u,v,yaw)
            assert math.dist(base.Pose().Pos(),[*direction[-1],0])<.01
        turn(*pts[0],math.pi)
        print(dest,"return verified",base.Pose().Pos())
finally:
    rdk.CloseRoboDK()
