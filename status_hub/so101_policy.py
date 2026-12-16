import json
from pathlib import Path

from arm_buffer import ArmBuffer

JOINTS = ("shoulder_pan.pos", "shoulder_lift.pos", "elbow_flex.pos",
          "wrist_flex.pos", "wrist_roll.pos", "gripper.pos")
VIEWS = ("front", "wrist")


def checkpoint(folder, stage):
    root = Path(folder)
    manifest = json.loads((root / "run_manifest.json").read_text(encoding="utf8"))
    if manifest["stage"] != stage:
        raise ValueError("wrong_stage")
    features = manifest["split_info"]["features"]
    for key in ("observation.state", "action"):
        if tuple(features[key]["names"]) != JOINTS:
            raise ValueError("joint_order")
    path = root / "pretrained_model"
    cfg = json.loads((path / "config.json").read_text(encoding="utf8"))
    expected = {"observation.state": [6], **{"observation.images."+v: [3,480,640] for v in VIEWS}}
    if (cfg["type"] != "diffusion" or manifest["split_info"]["fps"] != 30 or
            {k:v["shape"] for k,v in cfg["input_features"].items()} != expected or
            cfg["output_features"]["action"]["shape"] != [6]):
        raise ValueError("incompatible_policy")
    return path


class Diffusion:
    def __init__(self, path, device):
        import torch
        from lerobot.configs.policies import PreTrainedConfig
        from lerobot.policies.diffusion.modeling_diffusion import DiffusionPolicy
        from lerobot.policies.factory import make_pre_post_processors

        if device == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("CUDA unavailable")
        cfg = PreTrainedConfig.from_pretrained(str(path))
        cfg.device = device
        cfg.pretrained_backbone_weights = None
        self.model = DiffusionPolicy.from_pretrained(str(path), config=cfg, strict=True).eval()
        self.pre, self.post = make_pre_post_processors(
            cfg, pretrained_path=str(path),
            preprocessor_overrides={"device_processor": {"device": device}})

    def reset(self):
        self.model.reset()
        self.pre.reset()
        self.post.reset()

    def predict(self, pose, images):
        import torch
        with torch.inference_mode():
            batch = {"observation.state": torch.tensor(pose, dtype=torch.float32).unsqueeze(0)}
            for key, rgb in images.items():
                if rgb.shape != (480,640,3) or rgb.dtype.name != "uint8":
                    raise ValueError("invalid_rgb")
                tensor = torch.from_numpy(rgb).permute(2,0,1).float().div_(255)
                batch["observation.images."+key] = tensor.unsqueeze(0)
            action = self.post(self.model.select_action(self.pre(batch)))
            return ArmBuffer.vector(action.reshape(-1).cpu().tolist())


def load_pair(pick, place, device):
    import numpy as np
    paths = {name:checkpoint(folder,name) for name,folder in (("pick",pick),("place",place))}
    if paths["pick"].joinpath("model.safetensors").samefile(paths["place"]/"model.safetensors"):
        raise ValueError("duplicate_model")
    policies = {}
    for key,path in paths.items():
        model = Diffusion(path,device)
        model.predict((0,)*6, {v:np.zeros((480,640,3),dtype=np.uint8) for v in VIEWS})
        model.reset()
        policies[key.upper()] = model
        print(key, "ready", flush=True)
    return policies
