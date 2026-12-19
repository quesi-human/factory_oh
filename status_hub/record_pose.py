import argparse
from contextlib import ExitStack
from datetime import datetime,timezone
import json
from pathlib import Path
from queue import SimpleQueue
import sys
from threading import Thread
import time

from arm_buffer import ArmBuffer
from so101 import Follower,JOINTS


def record(io,cfg,path,commands):
    print("home / hold / drop + Enter to record, q to quit",flush=True)
    print(*JOINTS)
    while True:
        values=ArmBuffer.vector(io.read())
        print(" ".join(f"{v:9.3f}" for v in values),end="\r",flush=True)
        if not commands.empty():
            label=commands.get()
            if label=="q":
                return
            if label in ("home","hold","drop"):
                row=dict(utc=datetime.now(timezone.utc).isoformat(),robot=cfg["id"],
                         use_degrees=cfg["use_degrees"],label=label,pose=values[:5],gripper=values[5])
                with path.open("a",encoding="utf8") as f:
                    f.write(json.dumps(row,allow_nan=False)+"\n")
                print("\nSaved",label,path)
        time.sleep(.1)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--config",type=Path,default=Path(__file__).with_name("so101.json"))
    p.add_argument("--connect",action="store_true",required=True)
    args=p.parse_args()
    cfg=json.loads(args.config.read_text(encoding="utf-8-sig"))
    commands=SimpleQueue()
    def keyboard():
        for line in sys.stdin:
            label=line.strip().lower()
            commands.put(label)
            if label=="q":
                return
        commands.put("q")
    with ExitStack() as stack:
        io=Follower(cfg,stack)
        Thread(target=keyboard,daemon=True).start()
        record(io,cfg,args.config.with_name("pose_samples.jsonl"),commands)


if __name__=="__main__":
    main()
