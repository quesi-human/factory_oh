import argparse
import json
import math
from pathlib import Path
import struct
import time

ROOT=Path(__file__).resolve().parent


def packet(cmd,ctrl=0,payload=b""):
    body=bytes([cmd,ctrl])+payload
    return b"\xaa\xaa"+bytes([len(body)])+body+bytes([-sum(body)%256])


def receive(port,cmd):
    head=port.read(3)
    if len(head)!=3 or head[:2]!=b"\xaa\xaa" or not 2<=head[2]<=128:
        raise ValueError("Magician header/timeout")
    body=port.read(head[2]+1)
    if len(body)!=head[2]+1 or body[0]!=cmd or sum(body)%256:
        raise ValueError("Magician checksum or response ID")
    return body[2:-1]


class USB:
    def __init__(self,port):
        import serial
        self.port=serial.Serial(port,115200,timeout=.35,write_timeout=.25)

    def call(self,cmd,ctrl=0,data=b""):
        self.port.write(packet(cmd,ctrl,data))
        return receive(self.port,cmd)

    def pose(self):
        pose=struct.unpack("<8f",self.call(10))[:4]
        if not all(math.isfinite(x) for x in pose):
            raise ValueError("invalid pose")
        return pose


def valid_vector(v):
    return isinstance(v,list) and len(v)==4 and all(type(x) in (float,int) and math.isfinite(x) for x in v)


def validate(c):
    if (c.get("measured") is not True or not c.get("port") or c.get("tool") not in ("suction","gripper")
            or type(c.get("ratio")) is not int or not 1<=c["ratio"]<=20):
        raise ValueError("calibrate magician.json first")
    for key in ("low","high","park","above_pick","pick","above_drop","drop"):
        if not valid_vector(c.get(key)):
            raise ValueError(key)
    for key in ("park","above_pick","pick","above_drop","drop"):
        if not all(lo<=v<=hi for lo,v,hi in zip(c["low"],c[key],c["high"])):
            raise ValueError("out of configured bounds: "+key)
    for name in ("pick","drop"):
        above,down=c["above_"+name],c[name]
        if above[2]<=down[2] or above[:2]!=down[:2] or above[3]!=down[3]:
            raise ValueError("vertical approach required")
    if c["pick"][:2]==c["drop"][:2]:
        raise ValueError("duplicate stations")


class Driver:
    def __init__(self,root):
        self.cfg=json.loads((root/"magician.json").read_text(encoding="utf-8-sig"))
        validate(self.cfg)
        self.usb=USB(self.cfg["port"])
        self.active=False

    def near(self,target):
        return all(abs(a-b)<=2 for a,b in zip(self.usb.pose(),target))

    def ready(self):
        return self.near(self.cfg["park"])

    def begin(self,step):
        if step["phase"]!="FEED" or self.active or not self.ready():
            raise ValueError("not ready for feed")
        self.active=True
        self.usb.call(241,1)
        self.usb.call(245,1)
        self.usb.call(240,1)
        self.todo=iter(["speed","above_pick","pick","close","above_pick","above_drop",
                        "drop","open","above_drop","park"])
        self.wait=None
        self.due=0

    def poll(self):
        if self.wait is not None:
            index=struct.unpack("<Q",self.usb.call(246))[0]
            if index!=self.wait:
                return None
            if self.target and not self.near(self.target):
                return None
            self.wait=None
            self.due=time.monotonic()+self.delay
            return None
        if time.monotonic()<self.due:
            return None
        item=next(self.todo,None)
        self.target=None
        self.delay=0
        if item is None:
            self.usb.call(241,1)
            self.active=False
            return dict(fed=True)
        if item=="speed":
            cmd,data=83,struct.pack("<ff",self.cfg["ratio"],self.cfg["ratio"])
        elif item in ("close","open"):
            cmd=62 if self.cfg["tool"]=="suction" else 63
            data=bytes([1,int(item=="close")])
            self.delay=.5
        else:
            self.target=self.cfg[item]
            cmd,data=84,struct.pack("<B4f",2,*self.target)
        self.wait=struct.unpack("<Q",self.usb.call(cmd,3,data))[0]

    def stop(self):
        if self.active:
            self.usb.call(241,1)
            self.usb.call(245,1)
            self.active=False


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--pose",metavar="PORT")
    parser.add_argument("--validate",action="store_true")
    args=parser.parse_args()
    if args.validate:
        validate(json.loads((ROOT/"magician.json").read_text(encoding="utf-8-sig")))
        print("Configuration OK")
    elif args.pose:
        print("X Y Z R",USB(args.pose).pose())
    else:
        from serial.tools.list_ports import comports
        for port in comports():
            print(port.device,port.description)
