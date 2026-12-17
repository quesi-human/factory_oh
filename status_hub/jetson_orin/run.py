import argparse
import json
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import numpy as np
import torch
from policy import load_pair, VIEWS, reference_chunk, OrinPolicy

HERE = Path(__file__).resolve().parent


def configure():
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable. Use a JetPack-compatible NVIDIA PyTorch build.")
    torch.set_num_threads(2)
    torch.backends.cudnn.allow_tf32 = False
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.benchmark = False


def environment():
    model = Path("/proc/device-tree/model")
    return dict(board=model.read_bytes().rstrip(b"\0").decode() if model.exists() else "desktop",
                device=torch.cuda.get_device_name(0),torch=torch.__version__,
                cuda=torch.version.cuda,free_mib=round(torch.cuda.mem_get_info()[0]/2**20))


def inspect_pair(pair, count):
    rng = np.random.default_rng(41)
    images = {k:rng.integers(0,256,(480,640,3),dtype=np.uint8) for k in VIEWS}
    pose = (0.,)*6
    for model in pair.values():
        for _ in range(3):
            model.reset()
            model.predict(pose,images)
        model.reset()
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()
    results = {}
    for stage,model in pair.items():
        times = []
        for _ in range(count):
            for i in range(8):
                start = time.perf_counter()
                target = model.predict(pose,images)
                if i==0:
                    times.append((time.perf_counter()-start)*1000)
                if len(target)!=6 or not np.isfinite(target).all():
                    raise ValueError("Invalid action")
        model.reset()
        results[stage] = dict(chunks=count,median_ms=round(float(np.median(times)),2),
            p95_ms=round(float(np.percentile(times,95)),2),max_ms=round(max(times),2),
            over_200ms=sum(v>200 for v in times),over_chunk=sum(v>8000/30 for v in times),
            over_500ms=sum(v>=500 for v in times))
    return dict(steps=pair["PICK"].steps,stages=results,
                peak_allocated_mib=round(torch.cuda.max_memory_allocated()/2**20,1))


def live(args, models, report):
    if any(v["over_500ms"] for v in report["stages"].values()):
        raise RuntimeError("Inference exceeded the existing 500ms controller timeout")
    sys.path.insert(0,str(HERE.parent))
    from so101 import Follower
    from so101_control import Controller, serve
    cfg = json.loads(args.config.read_text(encoding="utf-8-sig"))
    required = ("port","id","front","wrist","use_degrees","low","high","delta",
                "home","hold","drop","tolerance","grip","alpha","confirm")
    if any(cfg.get(k) is None for k in required):
        raise ValueError("Incomplete hardware settings")
    controller = Controller(models,cfg)
    with ExitStack() as stack:
        io = Follower(cfg,stack)
        serve(io,controller,args.host,args.port)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode",choices=("check","bench","infer","live"),nargs="?",default="check")
    parser.add_argument("--input",type=Path)
    parser.add_argument("--stage",choices=("pick","place"))
    parser.add_argument("--bundle",type=Path,default=HERE/"models")
    parser.add_argument("--steps",type=int,choices=(10,5),default=10)
    parser.add_argument("--count",type=int,default=30)
    parser.add_argument("--report",type=Path)
    parser.add_argument("--config",type=Path)
    parser.add_argument("--enable-motion",action="store_true")
    parser.add_argument("--host",default="127.0.0.1")
    parser.add_argument("--port",type=int,default=8765)
    args = parser.parse_args()
    if args.mode=="live" and not (args.enable_motion and args.config and args.config.is_file()):
        parser.error("live requires --enable-motion and --config with measured values")
    if args.count<1 or args.count>10000:
        parser.error("count must be 1..10000")
    if args.report and args.report.exists():
        parser.error("use a new report filename")
    configure()
    info = environment()
    print(info,file=sys.stderr,flush=True)
    if args.mode=="infer":
        if not args.stage or not args.input:
            parser.error("infer requires --stage and --input")
        model = OrinPolicy(args.bundle,args.stage,args.steps)
        with np.load(args.input,allow_pickle=False) as sample:
            actions = model.chunk(sample["state"],np.stack([sample[k] for k in VIEWS],axis=1))
        print(json.dumps({"stage":args.stage,"actions":actions.tolist()},allow_nan=False))
        return
    pair = load_pair(args.bundle,args.steps)
    expected = json.loads((args.bundle/"reference.json").read_text())[str(args.steps)]
    differences = {}
    for name,model in pair.items():
        value = np.asarray(expected[name.lower()])
        if value.shape!=(8,6) or not np.isfinite(value).all():
            raise ValueError("Invalid reference")
        differences[name] = float(np.abs(reference_chunk(model)-value).max())
    if max(differences.values())>.1:
        raise RuntimeError(f"Reference deviation exceeds 0.1: {differences}")
    report = inspect_pair(pair,{"check":1,"live":10,"bench":args.count}[args.mode])
    report["reference_max_delta"] = differences
    report.update(info)
    report["input"] = "synthetic RGB and zero joint state"
    text = json.dumps(report,indent=2,allow_nan=False)
    print(text,flush=True)
    if args.report:
        with args.report.open("x",encoding="utf8") as f:
            f.write(text+"\n")
    if args.mode=="live":
        live(args,pair,report)


if __name__=="__main__":
    main()
