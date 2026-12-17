import argparse
import json
import math
from itertools import zip_longest
from pathlib import Path

import cv2
import numpy as np

from vision import candidates, frames


class PairTracker:
    def __init__(self, fixed_to_top, tolerance=15, motion=32):
        self.matrix = np.asarray(fixed_to_top,dtype=float)
        if (self.matrix.shape!=(3,3) or not np.isfinite(self.matrix).all()
                or np.linalg.matrix_rank(self.matrix)!=3):
            raise ValueError("invalid fixed-to-top homography")
        self.tolerance = tolerance
        self.motion = motion
        self.next_id = 1
        self.seen = set()
        self.clear()

    def clear(self):
        self.tracks = {}
        self.streak = 0

    def uncertain(self,reason):
        self.streak = 0
        return dict(confirmed=False,reason=reason,objects=[],new_ids=[],total=len(self.seen))

    def update(self,fixed,top):
        a,b = candidates(fixed),candidates(top)
        if not a and not b:
            return self.uncertain("empty")
        if len(a)!=len(b):
            return self.uncertain("view_count")
        paired = []
        used = set()
        for item in a:
            x,y,z = self.matrix @ [*item["center_px"],1]
            if abs(z)<1e-9:
                return self.uncertain("projection")
            label = (item["color"],item["shape"])
            matches = [i for i,obj in enumerate(b)
                       if (obj["color"],obj["shape"])==label and
                       math.dist((x/z,y/z),obj["center_px"])<=self.tolerance]
            if len(matches)!=1 or matches[0] in used:
                return self.uncertain("ambiguous_pair")
            used.add(matches[0])
            center = b[matches[0]]["center_px"]
            paired.append(dict(color=label[0],shape=label[1],
                               fixed_px=item["center_px"],top_px=center))

        staged = {}
        next_id = self.next_id
        for obj in paired:
            matches = [key for key,last in self.tracks.items()
                       if math.dist(last["top_px"],obj["top_px"])<=self.motion]
            if len(matches)>1 or matches and matches[0] in staged:
                return self.uncertain("ambiguous_track")
            if matches:
                key = matches[0]
                if any(self.tracks[key][k]!=obj[k] for k in ("shape","color")):
                    return self.uncertain("identity_changed")
            else:
                key = next_id
                next_id += 1
            staged[key] = dict(obj,id=key)
        if self.tracks.keys()-staged.keys():
            return self.uncertain("track_lost")
        self.streak = self.streak+1 if self.tracks.keys()==staged.keys() else 1
        self.tracks,self.next_id = staged,next_id
        stable = self.streak>=3
        new = sorted(staged.keys()-self.seen) if stable else []
        self.seen.update(new)
        objects = list(staged.values())
        ok = stable and len(objects)==1 and objects[0]["shape"]=="block"
        reason = "pending" if not stable else "ok" if ok else "not_one_block"
        return dict(confirmed=ok,reason=reason,objects=objects,new_ids=new,
                    color=objects[0]["color"] if ok else None,total=len(self.seen))


COLORS = dict(red=(0,0,220),blue=(220,0,0),green=(0,220,0),yellow=(0,220,220))
MOCK_TRANSFORM = [[1,0,20],[0,1,-10],[0,0,1]]


def sample_pair(color,x):
    fixed = np.zeros((240,320,3),np.uint8)
    top = np.zeros_like(fixed)
    cv2.rectangle(fixed,(x-24,96),(x+24,144),COLORS[color],-1)
    cv2.rectangle(top,(x-4,86),(x+44,134),COLORS[color],-1)
    return fixed,top


class MockPair:
    def __init__(self,emit):
        self.emit=emit
        self.tracker=PairTracker(MOCK_TRANSFORM)
        self.last=None

    def __call__(self,step,sequence):
        labels=sequence.split(",")
        color=labels[step["context"].get("rejected",0)%len(labels)]
        token=(step["job_id"],step["step_id"])
        if self.last!=token:
            self.tracker.clear()
            self.last=token
        for x in (85,97,109,121,121):
            report=self.tracker.update(*sample_pair(color,x))
        self.emit(("vision",report))
        return dict(confirmed=report["confirmed"],color=report.get("color"))


def replay(fixed,top,matrix):
    tracker=PairTracker(matrix)
    for i,(a,b) in enumerate(zip_longest(fixed,top)):
        if a is None or b is None:
            raise ValueError("paired streams have different lengths")
        yield dict(index=i,**tracker.update(a,b))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("fixed")
    parser.add_argument("top")
    parser.add_argument("matrix",type=Path)
    args=parser.parse_args()
    transform=json.loads(args.matrix.read_text(encoding="utf-8-sig"))
    for result in replay(frames(args.fixed),frames(args.top),transform):
        print(json.dumps(result))
