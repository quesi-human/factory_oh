import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile
from types import SimpleNamespace
from contextlib import nullcontext
from io import BytesIO

import build_kit
import dobot_driver as mag
from field import FieldRegistry,configure,connect
from field_nav import poses
from field_panel import Panel

ROOT=Path(__file__).resolve().parent


def check_kit(folder,repeat=1):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        with socket.socket() as s:
            s.bind(("127.0.0.1",0))
            port=s.getsockname()[1]
        for role in build_kit.FILES:
            with zipfile.ZipFile(folder/(role+".zip")) as z:
                z.extractall(root/role)
            path=root/role/"site.json"
            cfg=json.loads(path.read_text())
            if cfg["profile"]!="bench" or cfg["role"]!=role:
                raise ValueError("bench packages only")
            cfg.update(port=port,pi="127.0.0.1")
            path.write_text(json.dumps(cfg))
            subprocess.run([sys.executable,"-E","-S","-B","setup_device.py"],
                           cwd=root/role,check=True,stdout=subprocess.DEVNULL)
        children=[]
        def spawn(role,mode):
            proc=subprocess.Popen([sys.executable,"-E","-S","-B","field.py",mode],
                                  cwd=root/role,stdout=subprocess.DEVNULL)
            children.append(proc)
            return proc
        def wait(predicate,seconds=12):
            deadline=time.monotonic()+seconds
            while time.monotonic()<deadline:
                if any(proc.poll() is not None for proc in children):
                    raise RuntimeError("package exited early")
                try:
                    with connect(cfg) as hub:
                        table=hub.table()
                    if predicate(table):
                        return table
                except OSError:
                    pass
                time.sleep(.08)
            raise TimeoutError("bench deadline")
        def ready(table):
            return len(table["message"])==5 and all(r["state"]=="ready" for r in table["message"])
        configure(cfg)
        try:
            for role in ("pi","jetson","dobot","turtlebot"):
                spawn(role,"run")
            server=spawn("pi","server")
            wait(ready)
            server.terminate()
            server.wait(4)
            children.remove(server)
            spawn("pi","server")
            wait(ready)
            subprocess.run([sys.executable,"-E","-S","-B","setup_device.py","--link"],
                           cwd=root/"windows",check=True,stdout=subprocess.DEVNULL)
            subprocess.run([sys.executable,"-E","-S","-B","-c","import field_panel,field;field.main()","check"],
                           cwd=root/"windows",check=True,stdout=subprocess.DEVNULL)
            panel=Panel(cfg,True)
            raw=(root/"windows/team_delivery.json").read_text()
            for i in range(repeat):
                panel.refresh(wait(ready))
                panel.action(dict(op="plan",revision=panel.revision,text=raw))
                panel.action(dict(op="start",revision=panel.revision))
                final=wait(lambda t:t["fsm"]["phase"] in ("COMPLETE","FAULT"))
                result=final["fsm"]
                if [item["state"] for item in final.get("objects",[])]!=["ejected","placed"]:
                    raise RuntimeError("object log mismatch")
                if (result["phase"]!="COMPLETE" or result["context"]["rejected"]!=1 or
                        result["context"]["destination"]!="A"):
                    raise RuntimeError(str(result))
                print("ZIP TCP",i+1,result["phase"],flush=True)
            panel.refresh(wait(ready))
            panel.action(dict(op="plan",revision=panel.revision,text=raw))
            panel.action(dict(op="start",revision=panel.revision))
            f=wait(lambda t:t["fsm"]["phase"]=="DELIVER")
            panel.refresh(f)
            panel.action(dict(op="abort",revision=panel.revision,job=f["fsm"]["job_id"]))
            with connect(cfg) as hub:
                if hub.table()["fsm"]["reason"]!="DELIVER/aborted":
                    raise RuntimeError("abort failed")
            print("ZIP abort OK",flush=True)
        finally:
            for proc in children:
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(5)


class PortTests(unittest.TestCase):
    def test_ticket(self):
        cfg=dict(profile="field",key="a"*64)
        auth=dict(profile="field",field_key=cfg["key"])
        r=FieldRegistry(cfg)
        def send(op,**extra):
            return r.dispatch(object(),dict(auth,op=op,**extra))
        ticket=send("table")["ticket"]
        start=dict(ticket=ticket,mode="select",color="red",destination="B",approved=True)
        for name in r.devices:
            send("report",device=name,state="ready")
        job=send("start",**start)["fsm"]["job_id"]
        send("abort",job_id=job)
        send("reset",job_id=job)
        with self.assertRaisesRegex(ValueError,"stale_start"):
            send("start",**start)
        r=FieldRegistry(cfg)
        with self.assertRaisesRegex(ValueError,"stale_start"):
            send("start",**start)

    def test_invalid_site(self):
        cfg=dict(role="pi",profile="field",key="a"*64,pi="127.0.0.1",port=8765)
        for extra in (dict(port=True),dict(port=65536),dict(pi="0.0.0.0"),dict(key="g"*64)):
            with self.assertRaises(ValueError):
                configure(dict(cfg,**extra))

    def test_motion_feedback(self):
        from field_nav import Driver
        nav=Driver.__new__(Driver)
        nav.still=None
        nav.last=0
        velocity=SimpleNamespace(x=0.,y=0.,z=0.)
        stamp=SimpleNamespace(sec=1,nanosec=0)
        nav.nav=SimpleNamespace(get_clock=lambda:SimpleNamespace(now=lambda:SimpleNamespace(nanoseconds=int(sec*10**9))))
        msg=SimpleNamespace(header=SimpleNamespace(stamp=stamp),twist=SimpleNamespace(twist=SimpleNamespace(linear=velocity,angular=velocity)))
        with patch("field_nav.time.monotonic") as clock:
            for sec in (1.,1.2,1.4,1.6):
                clock.return_value=sec
                stamp.nanosec=int(sec*10**9)-10**9
                nav.odometry(msg)
            self.assertTrue(nav.stationary())
            stamp.sec=0
            nav.odometry(msg)
            self.assertFalse(nav.stationary())
            stamp.sec=1
            clock.return_value=2.1
            self.assertFalse(nav.stationary())
            velocity.x=.2
            nav.odometry(msg)
            self.assertFalse(nav.stationary())

    def test_gpu_refusal(self):
        import field_gpu
        cfg={"min_ram_mib":{"diffusion":2048}}
        with patch("field_gpu.sys.platform","linux"),patch.object(field_gpu,"exclusive",return_value=nullcontext(1)),patch.object(field_gpu,"memory") as mem,patch.object(field_gpu,"vlm_active") as busy,patch.object(subprocess,"Popen") as launch:
            for used,available in [(True,5000),(False,1024)]:
                busy.return_value=used
                mem.return_value={"MemAvailable":available}
                with self.assertRaises(RuntimeError):
                    field_gpu.launch(cfg,"live")
            launch.assert_not_called()

    def test_zip(self):
        with patch.dict(os.environ),tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/"kit"
            build_kit.build(folder,"127.0.0.1",models=False)
            check_kit(folder)

    def test_key(self):
        cfg=dict(profile="field",key="a"*64)
        r=FieldRegistry(cfg)
        for profile,key in [("bench",cfg["key"]),("field","bad")]:
            with self.assertRaises(ValueError):
                r.dispatch(object(),dict(profile=profile,field_key=key,op="status"))
        with self.assertRaises(ValueError):
            r.dispatch(object(),dict(profile="field",field_key=cfg["key"],op="start",mode="basic"))
        with self.assertRaises(ValueError):
            Panel(cfg,False).action(dict(op="start",revision=0))

    def test_packets(self):
        self.assertEqual(mag.packet(10),bytes.fromhex("aaaa020a00f6"))
        payload=struct.pack("<8f",*range(8))
        packet=mag.packet(10,0,payload)
        self.assertEqual(mag.receive(BytesIO(packet),10),payload)
        for bad in (packet[:-1],packet[:-1]+bytes([packet[-1]^1])):
            with self.assertRaises(ValueError):
                mag.receive(BytesIO(bad),10)

    def test_unmeasured(self):
        with self.assertRaises(ValueError):
            mag.validate(dict(measured=False))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"stations.json"
            path.write_text('{"measured":false}')
            with self.assertRaises(ValueError):
                poses(path)

    def test_usb_sequence(self):
        class Fake:
            def __init__(self):
                self.p=[0,0,1,0]
                self.index=0
                self.cmds=[]
            def pose(self):
                return self.p
            def call(self,cmd,ctrl=0,data=b""):
                if cmd==246:
                    return struct.pack("<Q",self.index)
                if cmd==84:
                    self.p=struct.unpack("<B4f",data)[1:]
                self.cmds.append(cmd)
                self.index+=1
                return struct.pack("<Q",self.index)
        cfg=dict(measured=True,port="mock",tool="suction",ratio=5,
                 low=[-10]*4,high=[10]*4,park=[0,0,1,0],above_pick=[1,0,1,0],
                 pick=[1,0,0,0],above_drop=[2,0,1,0],drop=[2,0,0,0])
        with tempfile.TemporaryDirectory() as tmp,patch.object(mag,"USB",return_value=Fake()):
            path=Path(tmp)
            (path/"magician.json").write_text(json.dumps(cfg))
            driver=mag.Driver(path)
            driver.begin(dict(phase="FEED"))
            for _ in range(40):
                driver.due=0
                result=driver.poll()
                if result:
                    break
            self.assertEqual(result,dict(fed=True))
            self.assertEqual(driver.usb.cmds,[241,245,240,83,84,84,62,84,84,84,62,84,84,241])
