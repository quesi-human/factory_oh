import argparse
import hashlib
import ipaddress
import json
from pathlib import Path
import secrets
import shutil
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parent
COMMON="field.py setup_device.py server.py client.py fsm.py layout.json cell.py arm_buffer.py PORTING.md"
FILES={
    "pi":"end_camera.py end_sorter.py vision.py END_SORTER.md requirements-vision.txt",
    "windows":"field_panel.py field_panel.html web_handler.py team_dispatch.py team_delivery.json agent.py",
    "dobot":"manual_feed.py dobot_driver.py",
    "turtlebot":"field_nav.py",
    "jetson":"field_gpu.py prepare_vlm.py record_pose.py so101.py so101_policy.py so101_control.py SO101.md jetson_orin/policy.py jetson_orin/run.py"
}
ARCHIVE=ROOT.parent/".local_model/SO101_Orin_Super_FP16.zip"
SHA="a540da0b9caa0cc816a80f8de9cde9a491e726b78c6f2ae9b50e2218deb5cbb4"


def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(2**20),b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(z,name,value):
    z.writestr(name,json.dumps(value,indent=2)+"\n")


def add_models(z):
    if digest(ARCHIVE)!=SHA:
        raise ValueError("Unexpected original FP16 archive")
    with zipfile.ZipFile(ARCHIVE) as source:
        for name in ("pick.pt","place.pt","manifest.json","reference.json"):
            path="jetson_orin/models/"+name
            with source.open("status_hub/"+path) as src,z.open(path,"w") as dest:
                shutil.copyfileobj(src,dest,2**20)


def build(out,host,port=8765,profile="bench",models=True):
    addr=ipaddress.ip_address(host)
    if (addr.version!=4 or not addr.is_private or addr.is_unspecified or addr.is_multicast
            or addr.is_reserved or not 1<=port<=65535 or profile not in ("bench","field")):
        raise ValueError("Use Pi LAN IPv4 or 127.0.0.1 and a valid port/profile")
    if out.exists():
        raise FileExistsError(out)
    out.parent.mkdir(parents=True,exist_ok=True)
    cfg=dict(pi=host,port=port,profile=profile,key=secrets.token_hex(32))
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        folder=Path(tmp)/"kit"
        folder.mkdir()
        sums=[]
        for role,files in FILES.items():
            dest=folder/(role+".zip")
            with zipfile.ZipFile(dest,"x") as z:
                for f in (COMMON+" "+files).split():
                    z.write(ROOT/f,f)
                site=dict(cfg,role=role)
                if role=="jetson":
                    site.update(steps=10,min_ram_mib=dict(diffusion=2048,vlm=5000))
                    z.write(ROOT/"so101.example.json","so101.json")
                    if models:
                        add_models(z)
                if role=="pi":
                    z.write(ROOT/"end_sorter.example.json","end_sorter.json")
                    z.writestr("requirements.txt","-r requirements-vision.txt\ngpiozero>=2,<3\n")
                if role=="dobot":
                    write_json(z,"magician.json",dict(measured=False,port=None,tool=None,ratio=None,
                               low=None,high=None,park=None,above_pick=None,pick=None,above_drop=None,drop=None))
                    z.writestr("requirements.txt","pyserial>=3.5,<4\n")
                if role=="turtlebot":
                    write_json(z,"stations.json",dict(measured=False,HOME=None,A=None,B=None))
                write_json(z,"site.json",site)
                write_json(z,"package.json",[role,profile])
            with zipfile.ZipFile(dest) as z:
                if z.testzip():
                    raise ValueError("CRC error")
            sums.append(digest(dest)+"  "+dest.name)
        (folder/"SHA256SUMS").write_text("\n".join(sums)+"\n",encoding="ascii")
        shutil.copyfile(ROOT/"PORTING.md",folder/"PORTING.md")
        folder.rename(out)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--pi",required=True)
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--profile",choices=["field","bench"],default="bench")
    p.add_argument("--code-only",action="store_true")
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    build(a.out,a.pi,a.port,a.profile,not a.code_only)
    print("Private kit:",a.out)
