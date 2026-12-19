import argparse
from collections import Counter
import json

from block_stream import capture,Detector
from vision import classify

ROI=(530,323,310,107)
LABELS={1.5:"green",4.5:None,6.5:None,8.8:"blue",12.5:None,21.5:None,23.5:None,25.2:"red"}


def evaluate(path):
    samples={}
    totals=Counter()
    detector=Detector(ROI)
    times=iter(LABELS)
    mark=next(times)
    for index,(t,frame) in enumerate(capture(path)):
        if frame.shape[:2]!=(720,1280):
            raise ValueError("1280x720 required")
        color=detector.update(frame)
        totals[color or "unknown"]+=1
        if mark is not None and t>=mark:
            samples[mark]=[LABELS[mark],classify(frame)["color"],color]
            mark=next(times,None)
    if mark is not None:
        raise ValueError("incomplete video")
    return dict(frames=index+1,counts=totals,samples=samples,
                correct=[sum(row[0]==row[i] for row in samples.values()) for i in (1,2)])


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("video")
    print(json.dumps(evaluate(p.parse_args().video),indent=2))
