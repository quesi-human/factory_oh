from contextlib import contextmanager
from pathlib import Path
import json
import os
import socket
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent


def memory():
    file=Path("/proc/meminfo")
    if not file.exists():
        return {}
    return {s.split(":")[0]:int(s.split()[1])//1024 for s in file.read_text().splitlines()
            if s.startswith(("MemAvailable:","SwapFree:","MemTotal:"))}


def vlm_active():
    try:
        with socket.create_connection(("127.0.0.1",8080),timeout=.5):
            return True
    except ConnectionRefusedError:
        return False


@contextmanager
def exclusive():
    import fcntl
    with (Path.home()/".factory_oh_gpu.lock").open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("GPU session already in use") from None
        yield lock.fileno()


def launch(cfg,mode):
    info=memory()
    info["vlm_port_open"]=vlm_active()
    print(json.dumps(info),flush=True)
    if mode=="gpu":
        return
    if not sys.platform.startswith("linux"):
        raise RuntimeError("Jetson Linux required")
    with exclusive() as fd:
        minimum=cfg["min_ram_mib"]["vlm" if mode=="vlm" else "diffusion"]
        if info["vlm_port_open"] or info.get("MemAvailable",0)<minimum:
            raise RuntimeError("Check RAM and stop existing VLM before switching")
        env=os.environ.copy()
        env.pop("PYTORCH_NO_CUDA_MEMORY_CACHING",None)
        if mode=="vlm":
            folder=Path.home()/"ssafy_ws/vlm_ws"
            cmd=["bash","run_server.sh"]
            env.pop("FACTORY_FIELD_KEY",None)
        else:
            folder=ROOT
            cmd=[sys.executable,"-B","jetson_orin/run.py","bench" if mode=="benchmark" else "live",
                 "--steps",str(cfg["steps"])]
            if mode=="live":
                cmd+=["--enable-motion","--config","so101.json","--host",cfg["pi"],"--port",str(cfg["port"])]
            else:
                cmd+=["--report",f"bench_{time.time_ns()}.json"]
        with (ROOT/"memory.jsonl").open("a",encoding="utf8") as log:
            with subprocess.Popen(cmd,cwd=folder,env=env,pass_fds=(fd,)) as proc:
                try:
                    while proc.poll() is None:
                        print(json.dumps(dict(ts=time.time(),mode=mode,**memory())),file=log,flush=True)
                        time.sleep(1)
                except BaseException:
                    if proc.poll() is None:
                        proc.terminate()
                    raise
                if proc.returncode:
                    raise RuntimeError(f"{mode} exit {proc.returncode}")
