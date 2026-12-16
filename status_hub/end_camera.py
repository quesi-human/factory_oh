import argparse
import json
from pathlib import Path
from threading import Condition, Event, Thread
import time

import cv2
import numpy as np

from fsm import COLORS
from vision import candidates, frames


def crop(image, box):
    x,y,w,h = box
    if min(x,y)<0 or min(w,h)<5 or x+w>image.shape[1] or y+h>image.shape[0]:
        raise ValueError("invalid_roi")
    return image[y:y+h,x:x+w]


def calibrate(samples, patch):
    result = {}
    used = set()
    for color in COLORS:
        hsv = cv2.cvtColor(crop(samples[color],patch),cv2.COLOR_BGR2HSV)
        pixels = hsv[(hsv[:,:,1]>=55)&(hsv[:,:,2]>=45)]
        if len(pixels)<hsv.shape[0]*hsv.shape[1]*.7:
            raise ValueError(color+"/insufficient_color")
        hue = pixels[:,0].astype(float)
        center = round(np.angle(np.exp(1j*hue*np.pi/90).mean())*90/np.pi)%180
        radius = max(5,round(np.percentile(abs((hue-center+90)%180-90),95))+3)
        band = {h%180 for h in range(center-radius,center+radius+1)}
        if radius>14 or used & band:
            raise ValueError(color+"/ambiguous_sample")
        used.update(band)
        sat,val = np.percentile(pixels[:,1:],5,axis=0)
        result[color] = [(center-radius)%180,(center+radius)%180,
                         max(55,int(sat*.55)),max(45,int(val*.45))]
    return result


class Camera:
    def __init__(self,index,width,height):
        self.stream = cv2.VideoCapture(index)
        self.stream.set(cv2.CAP_PROP_FRAME_WIDTH,width)
        self.stream.set(cv2.CAP_PROP_FRAME_HEIGHT,height)
        self.stream.set(cv2.CAP_PROP_BUFFERSIZE,1)
        self.size = height,width
        self.lock = Condition()
        self.stop = Event()
        self.frame = None
        self.stamp = 0
        self.thread = Thread(target=self.capture,daemon=True)
        self.thread.start()

    def capture(self):
        try:
            while not self.stop.is_set():
                ok,image = self.stream.read()
                if not ok or image.shape[:2]!=self.size:
                    break
                with self.lock:
                    self.frame,self.stamp = image,time.monotonic()
                    self.lock.notify_all()
        finally:
            self.stream.release()
            with self.lock:
                self.stop.set()
                self.lock.notify_all()

    def read(self):
        start = time.monotonic()
        with self.lock:
            ok = self.lock.wait_for(lambda:self.stop.is_set() or self.stamp>start,.4)
            if not ok or self.stop.is_set() or time.monotonic()-self.stamp>.2:
                raise RuntimeError("camera_unavailable")
            return self.frame

    def close(self):
        self.stop.set()
        self.thread.join(1)


class Inspection:
    def __init__(self, reference, cfg):
        self.reference = reference
        self.cfg = cfg
        self.roi = cfg["roi"]
        self.trigger = cfg["trigger"]
        self.marker = cfg["marker"]
        for box in (self.roi,self.marker,self.trigger):
            crop(reference,box)
        x,y,w,h = self.roi
        u,v,m,n = self.trigger
        if not (x<=u and u+m<=x+w and y<=v and v+n<=y+h):
            raise ValueError("trigger_outside_roi")
        a,b,c,d = self.marker
        if x<a+c and a<x+w and y<b+d and b<y+h:
            raise ValueError("overlapping_regions")
        self.profile = cfg["bands"]
        if set(self.profile)!=set(COLORS):
            raise ValueError("missing_color")
        if not (0<cfg["empty"]<cfg["occupied"]<1 and 0<cfg["marker_home"]<cfg["marker_away"]<1
                and 0<cfg["change"]<255 and 0<cfg["min_area"]<1 and 0<cfg["jitter_px"]<min(w,h)):
            raise ValueError("invalid_thresholds")

    def difference(self, image, box):
        if image.shape!=self.reference.shape:
            raise ValueError("resolution_changed")
        delta = cv2.absdiff(crop(image,box),crop(self.reference,box))
        return float(np.mean(delta.max(axis=2)>self.cfg["change"]))

    def home(self,image):
        return self.difference(image,self.marker)<=self.cfg["marker_home"]

    def empty(self,image):
        return self.difference(image,self.roi)<=self.cfg["empty"]

    def present(self,image):
        return self.difference(image,self.roi)>=self.cfg["occupied"]

    def arrived(self,image):
        return self.difference(image,self.trigger)>.5

    def stable(self,images):
        first = None
        original = None
        count = 0
        for image in images:
            items = candidates(image,self.roi,self.profile,self.cfg["min_area"])
            if len(items)!=1 or not self.home(image) or not self.present(image):
                return None
            item = items[0]
            delta = cv2.absdiff(crop(image,self.roi),crop(self.reference,self.roi))
            view = delta.max(axis=2)>self.cfg["change"]
            contours,_ = cv2.findContours(view.astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
            if sum(cv2.contourArea(c)>=self.cfg["min_area"]*view.size for c in contours)!=1:
                return None
            if original is None:
                original = view
            if np.mean(view!=original)>.03:
                return None
            if view.mean()>item["coverage"]*1.35+.015:
                return None
            first = first or item
            if (item["color"]!=first["color"] or
                    np.linalg.norm(np.subtract(item["center_px"],first["center_px"]))>self.cfg["jitter_px"] or
                    abs(item["coverage"]-first["coverage"])>.2*first["coverage"]):
                return None
            count += 1
        return first["color"] if count>=5 else None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode",choices=("snapshot","calibrate","check","overlay"))
    p.add_argument("config",type=Path)
    p.add_argument("path",type=Path)
    p.add_argument("--patch",nargs=4,type=int)
    args = p.parse_args()
    cfg = json.loads(args.config.read_text(encoding="utf-8-sig"))
    if args.mode=="snapshot":
        camera = Camera(cfg["camera"],*cfg["size"])
        try:
            for _ in range(12):
                image = camera.read()
            if args.path.suffix.lower()!=".png":
                p.error("use a .png file")
            args.path.write_bytes(cv2.imencode(".png",image)[1].tobytes())
        finally:
            camera.close()
    elif args.mode=="overlay":
        image = next(frames(args.path))
        for key,color in (("roi",(80,230,80)),("trigger",(255,190,30)),("marker",(35,170,255))):
            crop(image,cfg[key])
            x,y,w,h = cfg[key]
            cv2.rectangle(image,(x,y),(x+w-1,y+h-1),color,2)
            cv2.putText(image,key,(x,max(16,y-6)),cv2.FONT_HERSHEY_SIMPLEX,.55,color,2)
        out = args.path.with_name(args.path.stem+"-regions.png")
        out.write_bytes(cv2.imencode(".png",image)[1].tobytes())
        print(out)
    elif args.mode=="calibrate":
        if not args.patch:
            p.error("--patch X Y W H required")
        samples = {k:next(frames(args.path/(k+".png"))) for k in COLORS}
        cfg["bands"] = calibrate(samples,args.patch)
        out = args.path/"calibrated.json"
        cfg["reference"] = "empty.png"
        inspect = Inspection(next(frames(args.path/"empty.png")),cfg)
        for k,image in samples.items():
            if not inspect.arrived(image) or inspect.stable([image]*5)!=k:
                raise ValueError(k+"/check_roi_or_thresholds")
        out.write_text(json.dumps(cfg,indent=2)+"\n",encoding="utf8")
        print(out)
    else:
        inspect = Inspection(next(frames(args.config.parent/cfg["reference"])),cfg)
        group = []
        for i,image in enumerate(frames(args.path)):
            group.append(image)
            if len(group)==5:
                print(i-4,i,inspect.stable(group) or "unknown")
                group.clear()
        if group:
            print("insufficient_frames",len(group))


if __name__=="__main__":
    main()
