import argparse
from collections import deque
import json
import time

import cv2
from vision import candidates


def capture(source,seconds=0):
    camera=isinstance(source,int)
    cap=cv2.VideoCapture(source)
    try:
        if not cap.isOpened():
            raise ValueError("input unavailable")
        fps=cap.get(cv2.CAP_PROP_FPS)
        if not camera and fps<=0:
            raise ValueError("missing FPS")
        if not camera and seconds:
            cap.set(cv2.CAP_PROP_POS_MSEC,seconds*1000)
        start=time.monotonic()
        index=0
        while True:
            ok,image=cap.read()
            if not ok:
                if camera or not index:
                    raise RuntimeError("frame unavailable")
                break
            yield (time.monotonic()-start if camera else seconds+index/fps),image
            index+=1
    finally:
        cap.release()


def snapshot(source,seconds=0):
    images=capture(source,seconds)
    try:
        for _ in range(5 if isinstance(source,int) else 1):
            _,image=next(images)
        if image.shape[1]>1280:
            image=cv2.resize(image,(1280,round(1280*image.shape[0]/image.shape[1])))
        ok,data=cv2.imencode(".jpg",image,[cv2.IMWRITE_JPEG_QUALITY,90])
        if not ok:
            raise ValueError("JPEG encoding failed")
        return data.tobytes()
    finally:
        images.close()


class Detector:
    def __init__(self,roi=None):
        self.roi=roi
        self.history=deque(maxlen=3)

    def update(self,image):
        bands={"green":[38,85,145,60],"yellow":[20,35,145,60],
               "red":[170,10,175,60],"blue":[106,135,165,45]}
        items=candidates(image,self.roi,profile=bands,min_area=.005)
        item=items[0] if len(items)==1 and items[0]["shape"]=="block" else None
        self.history.append(item)
        if not item or len(self.history)<3:
            return None
        x,y=item["center_px"]
        if all(p and p["color"]==item["color"] and
               (p["center_px"][0]-x)**2+(p["center_px"][1]-y)**2<=32**2 for p in self.history):
            return item["color"]
        return None


if __name__=="__main__":
    p=argparse.ArgumentParser()
    src=p.add_mutually_exclusive_group(required=True)
    src.add_argument("--video")
    src.add_argument("--camera",type=int)
    p.add_argument("--roi",type=int,nargs=4)
    p.add_argument("--jetson")
    p.add_argument("--seconds",type=float,default=0)
    p.add_argument("--question",default="블록은 무슨 색이야?")
    args=p.parse_args()
    if args.jetson:
        from team_dispatch import dispatch,request
        if args.roi or args.seconds<0 or (args.camera is not None and args.seconds):
            p.error("Jetson uses a full frame, --seconds requires video")
        frame=snapshot(args.video or args.camera,args.seconds)
        print(dispatch(request(args.jetson,args.question,frame))["reply"])
        raise SystemExit
    if args.seconds:
        p.error("--seconds requires --jetson")
    detector=Detector(args.roi)
    last=""
    for t,image in capture(args.video or args.camera):
        color=detector.update(image)
        if color!=last:
            print(json.dumps(dict(seconds=round(t,3),color=color)),flush=True)
            last=color
