import hashlib
import json
from collections import deque
from pathlib import Path

import numpy as np
import torch


VIEWS = ("front", "wrist")


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1<<20), b""):
            h.update(chunk)
    return h.hexdigest()


class OrinPolicy:
    def __init__(self, root, stage, steps=10):
        if stage not in ("pick","place") or steps not in (5,10):
            raise ValueError("Invalid stage or DDIM step count")
        if not torch.cuda.is_available():
            raise RuntimeError("Jetson CUDA-enabled PyTorch is required")
        root = Path(root)
        info = json.loads((root/"manifest.json").read_text())
        path = root/(stage+".pt")
        if info["format"]!="so101-orin-v1" or sha(path)!=info["models"][stage]["sha256"]:
            raise ValueError("Model hash mismatch")
        self.graph = torch.jit.load(str(path),map_location="cuda:0").eval()
        if any(p.dtype!=torch.float16 for p in self.graph.parameters()):
            raise ValueError("Expected FP16 weights")
        self.steps = steps
        self.stage = stage
        self.times = torch.arange(steps-1,-1,-1,device="cuda:0").view(-1,1)*(100//steps)
        self.last = torch.arange(steps,device="cuda:0")==steps-1
        self.queue = deque()
        self.reset()

    def reset(self):
        self.previous = None
        self.queue.clear()

    @torch.inference_mode()
    def chunk(self, states, rgb, noise=None):
        if states.shape!=(2,6) or rgb.shape!=(2,2,480,640,3) or rgb.dtype!=np.uint8:
            raise ValueError("Expected two observations in front, wrist order")
        if not np.isfinite(states).all():
            raise ValueError("Nonfinite observation")
        states = torch.as_tensor(states,device="cuda:0",dtype=torch.float32)
        images = torch.as_tensor(rgb,device="cuda:0")
        x = torch.randn((1,16,6),device="cuda:0") if noise is None else noise
        if x.shape!=(1,16,6) or not x.is_cuda or x.dtype!=torch.float32:
            raise ValueError("Invalid DDIM noise")
        cond = self.graph.encode(states,images)
        for i in range(self.steps):
            x = self.graph.denoise(x,self.times[i],cond,self.times[min(i+1,self.steps-1)],self.last[i])
        actions = self.graph.decode(x).cpu().numpy()
        if actions.shape!=(8,6) or not np.isfinite(actions).all():
            raise ValueError("Invalid action chunk")
        return actions

    def predict(self, pose, images):
        state = np.array(pose,dtype=np.float32)
        image = np.stack([images[k] for k in VIEWS])
        if (state.shape!=(6,) or not np.isfinite(state).all() or
                image.shape!=(2,480,640,3) or image.dtype!=np.uint8):
            raise ValueError("Invalid observation")
        if not self.queue:
            prior = self.previous if self.previous is not None else (state,image)
            actions = self.chunk(np.stack((prior[0],state)),np.stack((prior[1],image)))
            self.queue.extend(tuple(map(float,row)) for row in actions)
        self.previous = state,image
        return self.queue.popleft()


def load_pair(root,steps=10):
    return {key.upper():OrinPolicy(root,key,steps) for key in ("pick","place")}


def reference_chunk(model):
    rng = np.random.default_rng(173)
    states = rng.uniform(-10,10,(2,6)).astype(np.float32)
    images = rng.integers(0,256,(2,2,480,640,3),dtype=np.uint8)
    noise = torch.from_numpy(rng.standard_normal((1,16,6)).astype(np.float32)).cuda()
    return model.chunk(states,images,noise)
