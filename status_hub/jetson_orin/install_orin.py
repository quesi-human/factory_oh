import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / "SO101_Orin_Super_FP16.zip"
SHA = "a540da0b9caa0cc816a80f8de9cde9a491e726b78c6f2ae9b50e2218deb5cbb4"


def memory():
    path = Path("/proc/meminfo")
    if not path.exists():
        return {}
    return {line.split(":")[0]: int(line.split()[1]) // 1024
            for line in path.read_text().splitlines()
            if line.startswith(("MemAvailable:", "MemTotal:", "SwapFree:"))}


def probe():
    import numpy as np
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable. Check the active Python environment.")
    x = torch.ones((16, 16), device="cuda", dtype=torch.float16)
    if (x @ x)[0, 0].item() != 16:
        raise RuntimeError("FP16 check failed")
    release = Path("/etc/nv_tegra_release")
    print(json.dumps(dict(python=sys.executable, version=platform.python_version(),
                          arch=platform.machine(), torch=torch.__version__, numpy=np.__version__,
                          cuda=torch.version.cuda, cudnn=torch.backends.cudnn.version(),
                          gpu=torch.cuda.get_device_name(0), memory_mib=memory(),
                          cuda_free_mib=torch.cuda.mem_get_info()[0] // 2**20,
                          l4t=release.read_text().strip() if release.exists() else None)))


def unpack():
    digest = hashlib.sha256()
    with ARCHIVE.open("rb") as f:
        for block in iter(lambda: f.read(2**20), b""):
            digest.update(block)
        if digest.hexdigest() != SHA:
            raise ValueError("Archive hash mismatch. Transfer the original ZIP again.")
        with zipfile.ZipFile(f) as z:
            dest = ROOT / "so101_fp16_v1"
            if dest.exists():
                for item in z.infolist():
                    path = dest / item.filename
                    with z.open(item) as original, path.open("rb") as installed:
                        while True:
                            data = original.read(2**20)
                            if data != installed.read(2**20):
                                raise ValueError("Existing installation differs. Use a new folder.")
                            if not data:
                                break
                return dest
            if shutil.disk_usage(ROOT).free < sum(i.file_size for i in z.infolist()) + 128*2**20:
                raise RuntimeError("Insufficient space for extraction")
            with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                stage = Path(tmp) / "stage"
                z.extractall(stage)
                stage.rename(dest)
            return dest


def execute(out, name, args, env):
    print("Running", name, flush=True)
    with (out / (name + ".log")).open("w") as log:
        status = subprocess.run([sys.executable, "-B", "-u", *args],
                                stdout=log, stderr=subprocess.STDOUT, env=env)
    print((out / (name + ".log")).read_text(errors="replace")[-3000:], flush=True)
    status.check_returncode()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--count", type=int, default=30)
    args = parser.parse_args()
    if not 1 <= args.count <= 10000:
        parser.error("count must be 1..10000")
    results = ROOT / "results"
    results.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d_%H%M%S_"), dir=results))
    print("Reports", out, flush=True)
    env = os.environ.copy()
    env.pop("PYTORCH_NO_CUDA_MEMORY_CACHING", None)
    env.pop("PYTHONPATH", None)
    execute(out, "environment", [str(Path(__file__).resolve()), "--probe"], env)
    app = unpack() / "status_hub/jetson_orin/run.py"
    rows = []
    for mode in (["check"] if args.check_only else ["check", "bench"]):
        for steps in (10, 5):
            name = mode + str(steps)
            report = out / (name + ".json")
            ram = memory().get("MemAvailable")
            if ram is not None and ram < 2048:
                raise RuntimeError("Less than 2048 MiB available. Stop other workloads and retry.")
            execute(out, name, [str(app), mode, "--steps", str(steps), "--count",
                                str(args.count), "--report", str(report)], env)
            result = json.loads(report.read_text())
            rows.append(dict(test=name, available_before_mib=ram, **result))
            if any(stage["over_500ms"] for stage in result["stages"].values()):
                print("WARNING: controller timeout reached in", name)
    (out / "summary.json").write_text(json.dumps(rows, indent=2))
    print("Finished without motion.", out / "summary.json")


if __name__ == "__main__":
    if sys.argv[1:] == ["--probe"]:
        probe()
    else:
        main()
