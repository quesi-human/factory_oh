import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import venv
import zipfile

MODELS={
    "Qwen3VL-2B-Instruct-Q4_K_M.gguf":"089d75c52f4b7ffc56ba998ffc50aae89fcafc755f9e7208aacca281dca6c2ae",
    "mmproj-Qwen3VL-2B-Instruct-F16.gguf":"c3d5afbef5287953acd57b4043d2269456e5761a4eaccb3b71b062996970aea5",
}


def check(root):
    for name,expected in MODELS.items():
        h=hashlib.sha256()
        with (root/"models/Qwen3-VL-2B-Instruct-GGUF"/name).open("rb") as stream:
            for data in iter(lambda:stream.read(1048576),b""):
                h.update(data)
        if h.hexdigest()!=expected:
            raise ValueError("Model mismatch: "+name)
    for name in ("run_server.sh","agent/agent_main.py","test.jpg","llama.cpp/CMakeLists.txt"):
        if not (root/name).is_file():
            raise FileNotFoundError(name)


def unpack(archive,root):
    if root.exists():
        raise FileExistsError("Keep the existing VLM workspace. Use --check instead.")
    root.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        stage=Path(tmp)/"stage"
        with zipfile.ZipFile(archive) as z:
            for f in z.infolist():
                if not (stage/f.filename).resolve().is_relative_to(stage.resolve()):
                    raise ValueError("Invalid archive path")
            z.extractall(stage)
        check(stage)
        (stage/"results/agent").mkdir(parents=True,exist_ok=True)
        for script in (stage/"llama.cpp").rglob("*.sh"):
            script.chmod(0o755)
        stage.rename(root)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--extract",type=Path)
    p.add_argument("--check",action="store_true")
    p.add_argument("--build",action="store_true")
    p.add_argument("--cuda",type=Path,default=Path("/usr/local/cuda-12.6"))
    a=p.parse_args()
    if not sys.platform.startswith("linux") or not (a.extract or a.check or a.build):
        p.error("Run on Jetson Linux with --extract ZIP, --check or --build")
    root=Path.home()/"ssafy_ws/vlm_ws"
    env=Path.home()/"venvs/jetson_ai"
    if a.extract:
        unpack(a.extract,root)
    else:
        check(root)
    print("VLM files OK",flush=True)
    py=env/"bin/python"
    if a.build:
        if not (a.cuda/"bin/nvcc").is_file() or not shutil.which("cmake"):
            p.error("Check CUDA toolkit and cmake")
        if not env.exists():
            venv.EnvBuilder(with_pip=True).create(env)
        if subprocess.call([str(py),"-c","import requests"]):
            subprocess.run([str(py),"-m","pip","install","--no-index","--find-links",str(root/"wheels"),"requests"],check=True)
        src=root/"llama.cpp"
        subprocess.run(["cmake","-S",".","-B","build","-DCMAKE_BUILD_TYPE=Release",
            "-DGGML_CUDA=ON","-DCMAKE_CUDA_ARCHITECTURES=87",f"-DCMAKE_CUDA_COMPILER={a.cuda}/bin/nvcc",
            f"-DCUDAToolkit_ROOT={a.cuda}","-DLLAMA_BUILD_TESTS=OFF","-DLLAMA_BUILD_EXAMPLES=OFF",
            "-DLLAMA_BUILD_TOOLS=ON","-DLLAMA_BUILD_SERVER=ON"],cwd=src,check=True)
        subprocess.run(["cmake","--build","build","--config","Release","-j","2"],cwd=src,check=True)
    if a.check or a.build:
        if not (root/"llama.cpp/build/bin/llama-server").is_file():
            raise FileNotFoundError("llama-server")
        subprocess.run([str(py),"-B","-c","from agent_main import RobotAgent; RobotAgent('../test.jpg')"],cwd=root/"agent",check=True)
        print("Agent imports and server binary OK. No inference performed.")


if __name__=="__main__":
    main()
