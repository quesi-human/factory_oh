"""Build a separate, simulation-only RoboDK station using local meshes."""
from pathlib import Path
import sys, json
sys.path.insert(0, r"C:\RoboDK\Python")
from robodk.robolink import Robolink, RUNMODE_SIMULATE
from robodk.robomath import transl, rotz
from math import pi
root=Path(__file__).resolve().parent
data=json.loads((root.parent/"status_hub/maps/simulation.json").read_text())
assert data["simulation_only"]
station=root/"Mobile"/"Delivery.rdk"
rdk=Robolink(args=["-NEWINSTANCE","-NOUI","-Settings=LicenseLoad","-EXIT_LAST_COM"],quit_on_close=False)
try:
    rdk.setRunMode(RUNMODE_SIMULATE)
    cell=rdk.AddStation("Delivery simulation 2m")
    rdk.Render(False)
    def block(name,bounds,h,color,base=0):
        x,y,u,v=bounds
        verts=[[a,b,z] for z in (base,base+h) for a,b in ((x,y),(u,y),(u,v),(x,v))]
        tris=[]
        for a,b,c,d in [(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]:
            tris.extend(verts[i] for i in (a,b,c,a,c,d))
        obj=rdk.AddShape(tris)
        obj.setName(name)
        obj.setColor(color)
    block("Floor",(0,0,2000,2000),20,[.83,.87,.92,1],-20)
    for name,bounds in data["fixed_mm"].items():
        block(name,bounds,140 if name=="Belt" else 175,
              [.12,.51,.55,1] if name in ("Belt","Dobot") else [.94,.56,.15,1])
    agv=rdk.AddFrame("AGV")
    files=sorted((root/"WafflePi/motion_groups").glob("*.stl"))+sorted((root/"Mobile").glob("*.stl"))
    assert len(files)==11
    for p in files:
        obj=rdk.AddFile(str(p),agv)
        assert obj.Valid(),p
        obj.setName(p.stem)
        obj.setColor([.04,.64,.61,1] if p.stem.startswith(("J1","J4","Left","Right")) else [.2,.29,.42,1])
    agv.setPose(transl(1650,1650,0)*rotz(pi))
    for dest in ("A","B","detour_B"):
        pts=data["paths_mm"][dest]
        color=[.06,.39,.8,1] if dest=="A" else [.82,.23,.12,1] if dest=="B" else [.06,.6,.36,1]
        for i,((x,y),(u,v)) in enumerate(zip(pts,pts[1:])):
            if dest=="detour_B" and x==u==1650:continue
            if dest=="A" and x==u==1650:continue
            block(dest+"_"+str(i),(min(x,u)-5,min(y,v)-5,max(x,u)+5,max(y,v)+5),2,color,1)
    rdk.Render(True)
    rdk.Save(str(station),cell)
    assert station.stat().st_size>10000
    rdk.CloseStation()
    reopened=rdk.AddFile(str(station))
    assert reopened.Valid() and rdk.Item("AGV").Valid()
    assert len(rdk.Item("AGV").Childs())==11
    print("STATION OK",len(rdk.Item("AGV").Childs()),station.stat().st_size,flush=True)
finally:
    rdk.CloseRoboDK()
