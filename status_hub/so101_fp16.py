import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

import numpy as np
import torch
from safetensors.torch import load_file, save_file

from arm_buffer import ArmBuffer
from so101_policy import Diffusion, VIEWS, checkpoint


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file,"sha256").hexdigest()


def convert(source, output):
    source, output = source.resolve(),output.resolve()
    if source==output or source in output.parents or output.exists():
        raise ValueError("Choose a new directory outside the original model folder")
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        dest = Path(tmp)/"fp16"
        for stage in ("pick","place"):
            original = checkpoint(source/stage,stage)
            target = dest/stage/"pretrained_model"
            target.mkdir(parents=True)
            for name in ("run_manifest.json","checkpoint_index.json","split_report.csv"):
                shutil.copy2(source/stage/name,dest/stage/name)
            for path in original.iterdir():
                if path.name!="model.safetensors" and path.is_file():
                    shutil.copy2(path,target/path.name)
            weights = original/"model.safetensors"
            tensors = load_file(str(weights),device="cpu")
            for name,t in tensors.items():
                if t.is_floating_point():
                    if t.dtype!=torch.float32:
                        raise ValueError("Expected FP32 weights")
                    tensors[name] = t.half()
                    if not torch.isfinite(tensors[name]).all():
                        raise ValueError("Non-finite FP16 tensor: "+name)
            model = target/weights.name
            save_file(tensors,str(model),metadata={"format":"pt"})
            saved = load_file(str(model),device="cpu")
            if saved.keys()!=tensors.keys() or not all(torch.equal(saved[k],v) for k,v in tensors.items()):
                raise ValueError("FP16 verification failed")
            meta = dict(stage=stage,source_sha256=digest(weights),fp16_sha256=digest(model),
                        source_bytes=weights.stat().st_size,fp16_bytes=model.stat().st_size)
            (dest/stage/"fp16.json").write_text(json.dumps(meta,indent=2),encoding="utf8")
            print(meta,flush=True)
            del tensors,saved
        if output.exists():
            raise FileExistsError(output)
        dest.rename(output)


class HalfPolicy(Diffusion):
    def __init__(self,path,steps):
        if steps not in (3,5,10):
            raise ValueError("Unsupported step count")
        super().__init__(path,"cuda")
        cfg = self.model.config
        if cfg.noise_scheduler_type!="DDIM" or cfg.n_action_steps!=8 or cfg.horizon!=16:
            raise ValueError("Unsupported diffusion settings")
        self.model.half()
        self.model.diffusion.num_inference_steps = steps

    @torch.inference_mode()
    def predict(self,pose,images):
        batch = {"observation.state":torch.as_tensor(pose,dtype=torch.float32).unsqueeze(0)}
        for key in VIEWS:
            image = images[key]
            if image.shape!=(480,640,3) or image.dtype!=np.uint8:
                raise ValueError("invalid_rgb")
            rgb = torch.from_numpy(image).permute(2,0,1).float().div_(255)
            batch["observation.images."+key] = rgb.unsqueeze(0)
        data = self.pre(batch)
        noise = None
        if not self.model._queues["action"]:
            noise = torch.randn((1,16,6),device="cuda",dtype=torch.float32)
        with torch.autocast("cuda",dtype=torch.float16):
            action = self.model.select_action(data,noise=noise)
        return ArmBuffer.vector(self.post(action.float()).reshape(-1).cpu().tolist())


def load_half(root,steps):
    pair = {}
    for name in ("pick","place"):
        folder = root/name
        path = checkpoint(folder,name)
        meta = json.loads((folder/"fp16.json").read_text())
        if meta["stage"]!=name or digest(path/"model.safetensors")!=meta["fp16_sha256"]:
            raise ValueError("FP16 checkpoint mismatch")
        pair[name.upper()] = HalfPolicy(path,steps)
    return pair


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode",choices=("convert","check"))
    p.add_argument("--source",type=Path)
    p.add_argument("--fp16",type=Path,required=True)
    p.add_argument("--steps",type=int,choices=(10,5,3),default=10)
    args = p.parse_args()
    if args.mode=="convert":
        if not args.source:
            p.error("--source required")
        convert(args.source,args.fp16)
    else:
        for key,policy in load_half(args.fp16,args.steps).items():
            print(key,policy.predict((0,)*6,{k:np.zeros((480,640,3),np.uint8) for k in VIEWS}))
            policy.reset()
