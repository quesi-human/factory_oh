import argparse
import gc
import json
from pathlib import Path
import sys
import tempfile

import torch
from safetensors.torch import load_file

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from so101_fp16 import HalfPolicy, checkpoint
from policy import VIEWS, sha, OrinPolicy, reference_chunk


class Graph(torch.nn.Module):
    def __init__(self,policy,path):
        super().__init__()
        self.net = policy.model.diffusion
        scheduler = self.net.noise_scheduler
        cfg = scheduler.config
        if (cfg.prediction_type!="epsilon" or cfg.num_train_timesteps!=100 or
                cfg.timestep_spacing!="leading" or not cfg.clip_sample or cfg.clip_sample_range!=1
                or not cfg.set_alpha_to_one or cfg.steps_offset!=0 or cfg.thresholding):
            raise ValueError("Unsupported scheduler")
        if list(policy.model.config.image_features)!=["observation.images."+k for k in VIEWS]:
            raise ValueError("Camera order mismatch")
        pre = load_file(str(next(path.glob("policy_preprocessor*.safetensors"))))
        post = load_file(str(next(path.glob("policy_postprocessor*.safetensors"))))
        for key in ("mean","std"):
            self.register_buffer(key,torch.stack([pre[f"observation.images.{v}.{key}"] for v in VIEWS]))
        for name,stats,key in (("obs",pre,"observation.state"),("act",post,"action")):
            low = stats[key+".min"]
            span = stats[key+".max"]-low
            if not (span>0).all():
                raise ValueError("Invalid joint range")
            self.register_buffer(name+"_low",low)
            self.register_buffer(name+"_span",span)
        a = scheduler.alphas_cumprod
        self.register_buffer("alpha",a.sqrt())
        self.register_buffer("sigma",(1-a).sqrt())

    def encode(self,state,rgb):
        state = 2*(state-self.obs_low)/self.obs_span-1
        x = rgb.permute(0,1,4,2,3).float()/255.
        x = (x-self.mean)/(self.std+1e-8)
        return self.net._prepare_global_conditioning({"observation.state":state.unsqueeze(0),
                                                       "observation.images":x.unsqueeze(0)})

    def denoise(self,x,t,cond,prev,last):
        eps = self.net.unet(x,t,global_cond=cond)
        clean = ((x-self.sigma[t].half()*eps)/self.alpha[t]).clamp(-1,1)
        return torch.where(last,clean,self.alpha[prev]*clean+self.sigma[prev].half()*eps)

    def decode(self,x):
        return (x[0,1:9]+1)*self.act_span/2+self.act_low


def export_stage(source,stage,dest):
    path = checkpoint(source/stage,stage)
    meta = json.loads((source/stage/"fp16.json").read_text())
    if meta["stage"]!=stage or sha(path/"model.safetensors")!=meta["fp16_sha256"]:
        raise ValueError("Wrong FP16 file")
    ref = HalfPolicy(path,10)
    net = Graph(ref,path).cuda().eval()
    d = "cuda:0"
    state = torch.zeros((2,6),device=d)
    rgb = torch.zeros((2,2,480,640,3),dtype=torch.uint8,device=d)
    x = torch.randn(1,16,6,device=d)
    with torch.no_grad(),torch.autocast("cuda",dtype=torch.float16,cache_enabled=False):
        cond = net.encode(state,rgb)
        args = {"encode":(state,rgb),"denoise":(x,torch.tensor([90],device=d),cond,
                torch.tensor([80],device=d),torch.tensor(False,device=d)),"decode":(x,)}
        graph = torch.jit.trace_module(net,args,check_trace=False)
    file = dest/(stage+".pt")
    graph.save(str(file))
    return dict(sha256=sha(file),source=meta["fp16_sha256"],bytes=file.stat().st_size)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.resolve().is_relative_to(args.source.resolve()):
        raise ValueError("Use a new output folder outside source")
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        dest = Path(tmp)/"bundle"
        dest.mkdir()
        models = {}
        for stage in ("pick","place"):
            models[stage] = export_stage(args.source,stage,dest)
            print(stage,models[stage],flush=True)
            gc.collect()
            torch.cuda.empty_cache()
        (dest/"manifest.json").write_text(json.dumps(dict(format="so101-orin-v1",
              torch=torch.__version__,models=models),indent=2))
        write_reference(dest)
        dest.rename(args.output)


def write_reference(dest):
    expected = {}
    for steps in (10,5):
        expected[str(steps)] = {name:reference_chunk(OrinPolicy(dest,name,steps)).tolist()
                                for name in ("pick","place")}
    with (dest/"reference.json").open("x") as f:
        json.dump(expected,f,allow_nan=False)


if __name__=="__main__":
    main()
