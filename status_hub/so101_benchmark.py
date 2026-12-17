import argparse
import csv
import gc
import json
import time
from pathlib import Path

import cv2
import numpy as np
import torch

from so101_policy import load_pair, VIEWS
from so101_fp16 import digest, load_half


def opening(grip,end):
    for i in range(max(0,end-16),min(len(grip)-2,end+32)):
        if np.all(grip[i:i+3]>=20):
            return i
    return None


def records(data,rows):
    obs = np.load(data/"obs.npy",mmap_mode="r")
    acts = np.load(data/"act.npy",mmap_mode="r")
    cams = {v:cv2.VideoCapture(str(data/f"test14_{v}.mp4")) for v in VIEWS}
    try:
        if (obs.shape!=acts.shape or obs.shape!=(84920,6) or len(rows)!=168 or
            any(not c.isOpened() or int(c.get(7))!=4085 or abs(c.get(5)-30)>.01 for c in cams.values())):
            raise ValueError("Expected so101-task001 recording and camera file 014")
        offset = sum(int(r["frames"]) for r in rows[:162])
        for c in cams.values():
            if not c.set(cv2.CAP_PROP_POS_FRAMES,offset-(len(obs)-4085)):
                raise RuntimeError("video seek")
        for r in rows[162:]:
            if r["split"]!="eval":
                raise ValueError("Expected held-out episodes")
            n,cut = int(r["frames"]),int(r["cut"])
            for key,lo,hi in (("PICK",0,cut),("PLACE",cut,n)):
                def observations():
                    for i in range(lo,hi):
                        images = {}
                        for v,c in cams.items():
                            ok,bgr = c.read()
                            if not ok:
                                raise RuntimeError("incomplete video")
                            images[v] = cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB)
                        yield obs[offset+i].copy(),images
                yield int(r["episode"]),key,observations(),acts[offset+lo:offset+hi],int(r["end"])-cut
            offset += n
        if offset!=len(obs):
            raise ValueError("frame count")
    finally:
        for c in cams.values():
            c.release()


def measure(args,rows,half,steps):
    label = f'fp{16 if half else 32}_{steps}'
    models = (load_half(args.fp16,steps) if half else
              load_pair(args.source/"pick",args.source/"place","cuda"))
    blank = {v:np.zeros((480,640,3),np.uint8) for v in VIEWS}
    for m in models.values():
        if m.model.diffusion.num_inference_steps!=steps:
            raise ValueError("DDIM step mismatch")
        for _ in range(3):
            m.reset()
            m.predict((0,)*6,blank)
        m.reset()
    torch.cuda.synchronize()
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    times,errors,jerks,events,per_episode = [],[],[],[],[]
    for seed in args.seeds:
        for ep,key,stream,ref,end in records(args.data,rows):
            policy = models[key]
            policy.reset()
            torch.manual_seed(seed*1000+ep*2+int(key=="PLACE"))
            output = []
            for i,(state,images) in enumerate(stream):
                begin = time.perf_counter()
                output.append(policy.predict(state,images))
                if i%8==0:
                    times.append((time.perf_counter()-begin)*1000)
            pred = np.array(output)
            if pred.shape!=ref.shape or not np.isfinite(pred).all():
                raise ValueError("invalid prediction")
            err = np.abs(pred-ref)
            jerk = np.abs(np.diff(pred[:,:5],n=2,axis=0))
            errors.append(err)
            jerks.append(jerk)
            item = dict(episode=ep,seed=seed,stage=key,arm_mae=err[:,:5].mean(),
                        grip_mae=err[:,5].mean(),second_diff=jerk.mean())
            if key=="PLACE":
                actual = opening(ref[:,5],end)
                estimate = opening(pred[:,5],end)
                if actual is None:
                    raise ValueError("no reference release")
                lag = None if estimate is None else estimate-actual
                item["release_lag_frames"] = lag
                events.append(lag)
            per_episode.append(item)
    error = np.concatenate(errors)
    valid = [abs(i) for i in events if i is not None]
    result = dict(mode=label,chunks=len(times),frames=len(error),
                  peak_mib=torch.cuda.max_memory_allocated()/2**20,
                  median_ms=np.median(times),p95_ms=np.percentile(times,95),max_ms=max(times),
                  over_200ms=sum(t>200 for t in times),arm_mae=error[:,:5].mean(),
                  grip_mae=error[:,5].mean(),second_diff=np.concatenate(jerks).mean(),
                  release_lags=events,missed=len(events)-len(valid),
                  release_abs_frames=np.mean(valid) if valid else None,episodes=per_episode)
    print({k:v for k,v in result.items() if k!="episodes"},flush=True)
    return result


def main():
    p = argparse.ArgumentParser()
    for arg in ("source","fp16","data","out"):
        p.add_argument("--"+arg,type=Path,required=True)
    p.add_argument("--seeds",type=int,nargs="+",default=[17])
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    torch.set_num_threads(4)
    torch.backends.cudnn.allow_tf32 = False
    torch.backends.cuda.matmul.allow_tf32 = False
    rows = list(csv.DictReader((args.source/"pick/split_report.csv").read_text().splitlines()))
    for stage in ("pick","place"):
        meta = json.loads((args.fp16/stage/"fp16.json").read_text())
        if digest(args.source/stage/"pretrained_model/model.safetensors")!=meta["source_sha256"]:
            raise ValueError("weights mismatch")
        if digest(args.source/stage/"split_report.csv")!=digest(args.source/"pick/split_report.csv"):
            raise ValueError("inconsistent split")
    report = dict(device=torch.cuda.get_device_name(),torch=torch.__version__,
                  cuda=torch.version.cuda,seeds=args.seeds,results=[])
    for half,steps in ((False,10),(True,10),(True,5),(True,3)):
        gc.collect()
        torch.cuda.empty_cache()
        report["results"].append(measure(args,rows,half,steps))
        args.out.write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
