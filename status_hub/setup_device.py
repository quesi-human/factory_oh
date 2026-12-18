import argparse
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT/name).read_text(encoding="utf-8-sig"))


def require(condition,message):
    if not condition:
        raise ValueError(message)


def settings(name,keys):
    c=read(name)
    missing=[k for k in keys.split() if c.get(k) is None]
    require(not missing,"missing "+", ".join(missing))
    return c


def sorter():
    c=settings("end_sorter.json","camera size roi trigger marker bands reference belt_pin active_high servo_pin home_ms push_ms travel_timeout stroke_min stroke_timeout")
    pins=c["belt_pin"],c["servo_pin"]
    require(all(type(p) is int and p>=0 for p in pins) and pins[0]!=pins[1] and type(c["active_high"]) is bool,"GPIO pins or polarity")
    a,b=c["home_ms"],c["push_ms"]
    require(0<a<20 and 0<b<20 and a!=b,"servo pulse widths")
    from end_sorter import Inspection,Sorter,frames
    ref=ROOT/c["reference"]
    require(ref.is_file() and ref.suffix.lower() in (".png",".jpg",".jpeg",".bmp"),"reference image")
    frame=next(frames(ref))
    require(list(frame.shape[:2][::-1])==c["size"],"reference resolution")
    eye=Inspection(frame,c)
    for band in c["bands"].values():
        require(len(band)==4 and all(type(v) is int and 0<=v<=limit for v,limit in zip(band,(179,179,255,255))),"HSV bands")
    Sorter(None,eye,None,c)


def arm():
    c=settings("so101.json","id port front wrist use_degrees low high delta home hold drop tolerance grip alpha confirm")
    require(type(c["use_degrees"]) is bool and c["id"] and c["port"],"id, port or units")
    require(c["front"]!=c["wrist"] and all(type(c[k]) is int and c[k]>=0 for k in ("front","wrist")),"camera indices")
    from so101_control import Controller
    Controller({},c)


def weights(stage):
    folder=ROOT/"jetson_orin/models"
    manifest=read(folder/"manifest.json")
    h=hashlib.sha256()
    with (folder/(stage+".pt")).open("rb") as stream:
        for chunk in iter(lambda:stream.read(1048576),b""):
            h.update(chunk)
    require(manifest["format"]=="so101-orin-v1" and h.hexdigest()==manifest["models"][stage]["sha256"],"model SHA256")


def gpu(cfg):
    from field_gpu import memory,vlm_active
    require(sys.platform.startswith("linux"),"Jetson Linux required")
    require(cfg["steps"] in (5,10),"DDIM steps")
    require(memory().get("MemAvailable",0)>=cfg["min_ram_mib"]["diffusion"]>0,"available RAM")
    require(not vlm_active(),"stop VLM on port 8080 first")
    import torch
    require(torch.cuda.is_available(),"CUDA PyTorch required")


def usb(name):
    from serial.tools.list_ports import comports
    from os.path import realpath
    port=read(name).get("port")
    require(isinstance(port,str) and port.strip() and realpath(port) in {realpath(p.device) for p in comports()},"USB port not found")


def inspect_device(cfg,manual=False,link=False):
    from field import connect
    failures=[]
    def check(label,action):
        try:
            action()
            print("[OK]",label,flush=True)
        except Exception as exc:
            failures.append(label)
            print("[FAIL]",label,type(exc).__name__,str(exc)[:200],flush=True)

    def network():
        with connect(cfg) as hub:
            info=hub.table()
            require(info.get("ticket"),"update all packages")
            print("FSM",info["fsm"]["phase"]," ".join(r["device"]+"="+str(r["state"] or r["connection"]) for r in info["message"]))

    role=cfg["role"]
    print(role,cfg["profile"],cfg["pi"],cfg["port"],sys.executable,flush=True)
    if cfg["pi"].startswith("127."):
        print("[LOCAL] Loopback only. Rebuild with the Pi LAN IP for multiple hosts.")
    if link:
        check("Pi TCP + profile + key",network)
    if role=="windows":
        check("panel",lambda:importlib.import_module("field_panel"))
    if cfg["profile"]=="field":
        if role=="pi":
            check("end_sorter.json",sorter)
            modules="gpiozero cv2 numpy"
        elif role=="dobot" and not manual:
            from dobot_driver import validate
            check("magician.json",lambda:validate(read("magician.json")))
            check("Magician USB",lambda:usb("magician.json"))
            modules="serial.tools.list_ports"
        elif role=="turtlebot":
            from field_nav import poses
            check("stations.json",lambda:poses(ROOT/"stations.json"))
            modules="rclpy.action nav2_msgs.action nav_msgs.msg action_msgs.msg geometry_msgs.msg"
        elif role=="jetson":
            check("so101.json",arm)
            check("SO101 USB",lambda:usb("so101.json"))
            check("GPU",lambda:gpu(cfg))
            for stage in ("pick","place"):
                check(stage+".pt",lambda:weights(stage))
            modules="cv2 numpy torch lerobot.robots.so_follower"
        else:
            modules=""
        for module in modules.split():
            check(module,lambda:importlib.import_module(module))
    print("BLOCKED" if failures else "Checks passed. No motion tested.",flush=True)
    return not failures


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--config",type=Path,default=ROOT/"site.json")
    p.add_argument("--install",action="store_true")
    p.add_argument("--link",action="store_true")
    p.add_argument("--manual-feed",action="store_true")
    args=p.parse_args()
    cfg=json.loads(args.config.read_text(encoding="utf-8-sig"))
    from field import configure
    configure(cfg)
    if args.manual_feed and cfg["role"]!="dobot":
        p.error("--manual-feed is Dobot only")
    if args.install:
        if cfg["profile"]!="field" or cfg["role"] not in ("pi","dobot") or args.manual_feed:
            p.error("automatic installation is for field Pi and USB Dobot only")
        import venv
        folder=ROOT/".venv"
        venv.EnvBuilder(with_pip=True,system_site_packages=cfg["role"]=="pi").create(folder)
        py=folder/("Scripts/python.exe" if sys.platform=="win32" else "bin/python")
        subprocess.run([str(py),"-m","pip","install","-r",str(ROOT/"requirements.txt")],check=True)
        return subprocess.call([str(py),str(Path(__file__).resolve()),"--config",str(args.config)]+(["--link"] if args.link else []))
    return 0 if inspect_device(cfg,args.manual_feed,args.link) else 1


if __name__=="__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        sys.exit("Setup failed: "+str(exc)[:200])
