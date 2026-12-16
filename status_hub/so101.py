import argparse
import json
import time
from contextlib import ExitStack
from pathlib import Path
from threading import Lock, Thread, Event

from so101_control import Controller, serve
from so101_policy import JOINTS, VIEWS, load_pair


class Camera:
    def __init__(self, index, stack):
        import cv2
        cap = cv2.VideoCapture(index)
        stack.callback(cap.release)
        if not cap.isOpened():
            raise RuntimeError(f"camera {index} unavailable")
        cap.set(cv2.CAP_PROP_FRAME_WIDTH,640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT,480)
        cap.set(cv2.CAP_PROP_FPS,30)
        cap.set(cv2.CAP_PROP_BUFFERSIZE,1)
        self.lock = Lock()
        self.frame = None
        self.stamp = 0
        stop = Event()

        def capture():
            while not stop.is_set():
                ok,bgr = cap.read()
                if not ok or bgr.shape!=(480,640,3):
                    break
                rgb = cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB)
                with self.lock:
                    self.frame,self.stamp = rgb,time.monotonic()

        thread = Thread(target=capture,daemon=True)
        thread.start()
        stack.callback(thread.join,2)
        stack.callback(stop.set)
        deadline = time.monotonic()+5
        while self.frame is None:
            if not thread.is_alive() or time.monotonic()>deadline:
                raise RuntimeError(f"camera {index} requires 640x480")
            time.sleep(.02)

    def latest(self):
        with self.lock:
            return self.frame,self.stamp


class Follower:
    def __init__(self, cfg, stack):
        from lerobot.robots.so_follower import SO101Follower, SO101FollowerConfig
        if (type(cfg["use_degrees"]) is not bool or not cfg["id"] or not cfg["port"]
                or cfg["front"]==cfg["wrist"] or any(type(cfg[v]) is not int or cfg[v]<0 for v in VIEWS)):
            raise ValueError("check_hardware_settings")
        self.cameras = {v:Camera(cfg[v],stack) for v in VIEWS}
        self.images()
        settings = SO101FollowerConfig(id=cfg["id"],port=cfg["port"],use_degrees=cfg["use_degrees"],
                                       disable_torque_on_disconnect=False)
        self.robot = SO101Follower(settings)
        if not self.robot.calibration:
            raise ValueError("missing_calibration")
        self.robot.connect(calibrate=False)
        stack.callback(self.robot.disconnect)
        if not self.robot.is_calibrated:
            raise ValueError("calibration_mismatch")

    def read(self):
        obs = self.robot.get_observation()
        return tuple(obs[k] for k in JOINTS)

    def images(self):
        samples = {k:v.latest() for k,v in self.cameras.items()}
        stamps = [s for _,s in samples.values()]
        if time.monotonic()-min(stamps)>.2 or max(stamps)-min(stamps)>.1:
            raise RuntimeError("stale_camera")
        return {k:rgb for k,(rgb,_) in samples.items()}

    def write(self, pose):
        self.robot.send_action(dict(zip(JOINTS,pose,strict=True)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode",choices=("check","live"))
    parser.add_argument("--pick",type=Path,required=True)
    parser.add_argument("--place",type=Path,required=True)
    parser.add_argument("--device",choices=("cpu","cuda"),default="cpu")
    parser.add_argument("--host",default="127.0.0.1")
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--config",type=Path)
    parser.add_argument("--enable-motion",action="store_true")
    args = parser.parse_args()
    if args.mode=="live" and not (args.config and args.enable_motion):
        parser.error("live requires --config and --enable-motion")
    if args.mode=="live":
        cfg = json.loads(args.config.read_text(encoding="utf-8-sig"))
        required = ("port","id","front","wrist","use_degrees","low","high","delta",
                    "home","hold","drop","tolerance","grip","alpha","confirm")
        missing = [k for k in required if cfg.get(k) is None]
        if missing:
            parser.error("missing measurements or settings: " + ", ".join(missing))
    models = load_pair(args.pick,args.place,args.device)
    if args.mode=="check":
        return
    control = Controller(models,cfg)
    with ExitStack() as stack:
        io = Follower(cfg,stack)
        serve(io,control,args.host,args.port)


if __name__=="__main__":
    main()
