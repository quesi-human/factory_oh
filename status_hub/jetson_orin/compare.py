import argparse
import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import torch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from policy import load_pair, VIEWS
from so101_fp16 import load_half


def main():
    parser = argparse.ArgumentParser()
    for name in ("source","bundle","data","out"):
        parser.add_argument("--"+name,required=True,type=Path)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    torch.set_num_threads(4)
    torch.backends.cudnn.allow_tf32 = False
    torch.backends.cuda.matmul.allow_tf32 = False
    rows = list(csv.DictReader((args.source/"pick/split_report.csv").read_text().splitlines()))
    states = np.load(args.data/"obs.npy")
    cams = {k:cv2.VideoCapture(str(args.data/f"test14_{k}.mp4")) for k in VIEWS}
    if len(states)!=84920 or not all(c.get(7)==4085 for c in cams.values()):
        raise ValueError("Wrong data revision")
    ref = load_half(args.source,10)
    results = []
    for steps in (10,5):
        pair = load_pair(args.bundle,steps)
        for ep in range(162,168):
            row = rows[ep]
            if row["split"]!="eval":
                raise ValueError("Expected evaluation data")
            x = sum(int(r["frames"]) for r in rows[:ep])
            cut,end = int(row["cut"]),int(row["end"])
            for key,phase,pos in (("PICK","lift",cut-16),("PLACE","carry",cut),("PLACE","release",end-8)):
                if not all(c.set(1,x+pos-(len(states)-4085)) for c in cams.values()):
                    raise RuntimeError("Video seek failed")
                inputs = [(states[j],{k:cv2.cvtColor(c.read()[1],cv2.COLOR_BGR2RGB)
                           for k,c in cams.items()}) for j in range(x+pos,x+pos+16)]
                ref[key].model.diffusion.num_inference_steps = steps
                def replay(policy):
                    policy.reset()
                    torch.manual_seed(ep*1000+pos)
                    return np.array([policy.predict(s,img) for s,img in inputs])
                delta = abs(replay(ref[key])-replay(pair[key]))
                results.append(dict(steps=steps,episode=ep,phase=phase,frames=len(delta),
                    mae=float(delta.mean()),maximum=float(delta.max())))
                print(results[-1],flush=True)
        del pair
    args.out.write_text(json.dumps(dict(device=torch.cuda.get_device_name(),results=results),
                                  indent=2,allow_nan=False)+"\n")
    if max(r["maximum"] for r in results)>.1:
        raise RuntimeError("Review numerical differences")


if __name__=="__main__":
    main()
