import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
import venv
import zipfile

from build_kit import ARCHIVE,FILES,ROOT,SHA,build,digest
from test_field import check_kit

PRIVATE=ROOT.parent/".local_model"
OFFLINE=PRIVATE/"offline"


def run(*args):
    subprocess.run(list(map(str,args)),cwd=ROOT,check=True)


def install():
    folder=ROOT.parent/".venv"
    py=folder/("Scripts/python.exe" if sys.platform=="win32" else "bin/python")
    if not py.exists():
        venv.EnvBuilder(with_pip=True).create(folder)
    wheels=OFFLINE/"windows/wheels"
    local=sys.platform=="win32" and sys.version_info[:2]==(3,12) and wheels.is_dir()
    opts=["--no-index","--find-links",wheels] if local else []
    run(py,"-m","pip","install","--disable-pip-version-check",*opts,"-r","requirements-vision.txt","pyserial>=3.5,<4")
    run(py,"-B","-c","import cv2,numpy,serial,tkinter; print('OpenCV',cv2.__version__)")
    run(py,"-B","trace_trial.py")
    print("PC ready:",py)


def verify():
    manifest=PRIVATE/"TRANSFER.sha256"
    if not manifest.exists():
        raise FileNotFoundError("Extract the private transfer ZIP first")
    rows=manifest.read_text(encoding="utf8").splitlines()
    if not rows:
        raise ValueError("empty manifest")
    for line in rows:
        expected,relative=line.split("  ",1)
        path=(PRIVATE/relative).resolve()
        if not path.is_relative_to(PRIVATE.resolve()) or not path.is_file() or digest(path)!=expected:
            raise ValueError("missing or damaged: "+relative)
    if digest(ARCHIVE)!=SHA:
        raise ValueError("FP16 archive mismatch")
    print("Private files OK:",len(rows))


def create(host,field):
    if field and not ARCHIVE.exists():
        raise FileNotFoundError("Extract private ZIP: .local_model/SO101_Orin_Super_FP16.zip required")
    out=PRIVATE/("Port_"+datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    build(out/"01_bench",host,models=False)
    check_kit(out/"01_bench")
    if field:
        build(out/"02_field",host,profile="field")
    for profile in out.iterdir():
        if not profile.is_dir():
            continue
        for role in FILES:
            with zipfile.ZipFile(profile/(role+".zip")) as z:
                site=json.loads(z.read("site.json"))
                if site["pi"]!=host or site["role"]!=role:
                    raise ValueError("site mismatch")
    print("Private packages:",out)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=["verify","pc","bench","pack"])
    p.add_argument("--pi")
    a=p.parse_args()
    if a.action=="verify":
        verify()
    elif a.action=="pc":
        install()
    else:
        if a.action=="pack" and not a.pi:
            p.error("specify --pi with the actual Pi LAN IPv4")
        create(a.pi or "127.0.0.1",a.action=="pack")
