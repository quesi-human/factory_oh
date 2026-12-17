import argparse
import csv
import json
import time
from pathlib import Path

import numpy as np
import torch

from so101_benchmark import opening, records
from so101_fp16 import load_half, digest, VIEWS


def measure(models, data, rows, steps, seeds):
    blank = {k:np.zeros((480,640,3),np.uint8) for k in VIEWS}
    for policy in models.values():
        policy.model.diffusion.num_inference_steps = steps
        for _ in range(3):
            policy.reset()
            policy.predict((0,)*6,blank)
        policy.reset()
        if len(policy.model.diffusion.noise_scheduler.timesteps)!=steps:
            raise RuntimeError("DDIM scheduler mismatch")
    torch.cuda.synchronize()
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    times,errors,changes,events,episodes = [],[],[],[],[]
    for seed in seeds:
        for ep,key,stream,ref,end in records(data,rows):
            policy = models[key]
            policy.reset()
            torch.manual_seed(seed*1000+ep*2+int(key=="PLACE"))
            out,latency = [],[]
            for i,(state,images) in enumerate(stream):
                start = time.perf_counter()
                out.append(policy.predict(state,images))
                if i%8==0:
                    latency.append((time.perf_counter()-start)*1000)
            pred = np.array(out)
            if pred.shape!=ref.shape or not np.isfinite(pred).all():
                raise ValueError("Invalid prediction")
            err = np.abs(pred-ref)
            change = np.abs(np.diff(pred[:,:5],n=2,axis=0))
            times.extend(latency)
            errors.append(err)
            changes.append(change)
            item = dict(episode=ep,seed=seed,stage=key,frames=len(ref),arm_mae=err[:,:5].mean(),
                        grip_mae=err[:,5].mean(),second_diff=change.mean(),chunk_ms=latency)
            if key=="PLACE":
                actual,estimate = opening(ref[:,5],end),opening(pred[:,5],end)
                if actual is None:
                    raise ValueError("Missing reference release")
                lag = None if estimate is None else estimate-actual
                item["release_lag_frames"] = lag
                events.append(lag)
                print(steps,seed,ep,len(times),"chunks",round(np.median(times),1),"ms",flush=True)
            episodes.append(item)
    err = np.concatenate(errors)
    valid = [abs(i) for i in events if i is not None]
    return dict(mode=f"fp16_{steps}",chunks=len(times),frames=len(err),
                peak_mib=torch.cuda.max_memory_allocated()/2**20,
                median_ms=np.median(times),p95_ms=np.percentile(times,95),max_ms=max(times),
                over_200ms=sum(t>200 for t in times),over_chunk=sum(t>8000/30 for t in times),
                arm_mae=err[:,:5].mean(),grip_mae=err[:,5].mean(),second_diff=np.concatenate(changes).mean(),
                release_lags=events,missed=len(events)-len(valid),
                release_abs_frames=np.mean(valid) if valid else None,episodes=episodes)


def main():
    parser = argparse.ArgumentParser()
    for key in ("fp16","data","out"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--steps",type=int,nargs="+",choices=(10,15,20,25),default=[15,20,25])
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    torch.set_num_threads(4)
    torch.backends.cudnn.allow_tf32 = False
    torch.backends.cuda.matmul.allow_tf32 = False
    split = args.fp16/"pick/split_report.csv"
    if digest(split)!=digest(args.fp16/"place/split_report.csv"):
        raise ValueError("Inconsistent split")
    rows = list(csv.DictReader(split.read_text().splitlines()))
    report = dict(device=torch.cuda.get_device_name(),torch=torch.__version__,cuda=torch.version.cuda,
                  seeds=[17,41],split_sha256=digest(split),results=[])
    models = load_half(args.fp16,10)
    for steps in args.steps:
        result = measure(models,args.data,rows,steps,report["seeds"])
        report["results"].append(result)
        args.out.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf8")
        print({k:v for k,v in result.items() if k!="episodes"},flush=True)


if __name__=="__main__":
    main()
