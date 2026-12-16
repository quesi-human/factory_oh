import argparse
import json
from pathlib import Path

import cv2
import numpy as np


def sample(label):
    image = np.zeros((240, 320, 3), np.uint8)
    if label in ("yellow","green"):
        cv2.rectangle(image,(70,70),(160,160),(0,220,220) if label=="yellow" else (0,220,0),-1)
    if label in ("red", "mixed"):
        cv2.rectangle(image, (45, 75), (130, 165), (0, 0, 220), -1)
    if label in ("blue", "mixed"):
        cv2.circle(image, (218, 120), 43, (220, 0, 0), -1)
    return image


def candidates(image, roi=None, profile=None, min_area=.01):
    h, w = image.shape[:2]
    x, y, width, height = roi if roi is not None else (0, 0, w, h)
    if min(x, y) < 0 or min(width, height) < 1 or x+width > w or y+height > h:
        raise ValueError("invalid_roi")
    hsv = cv2.cvtColor(image[y:y+height, x:x+width], cv2.COLOR_BGR2HSV)
    bands = profile or {
        "green": [38,85,90,60], "yellow": [20,35,90,60],
        "red": [170,10,90,60], "blue": [95,135,90,60],
    }
    masks = {}
    for name,(lo,hi,s,v) in bands.items():
        if lo<=hi:
            masks[name] = cv2.inRange(hsv,(lo,s,v),(hi,255,255))
        else:
            masks[name] = (cv2.inRange(hsv,(lo,s,v),(179,255,255)) |
                           cv2.inRange(hsv,(0,s,v),(hi,255,255)))
    found = []
    for color, mask in masks.items():
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            area = cv2.contourArea(contour)
            if area < max(25, width * height * min_area):
                continue
            moments = cv2.moments(contour)
            center = [x + round(moments["m10"]/area), y + round(moments["m01"]/area)]
            perimeter = cv2.arcLength(contour, True)
            shape = "circle" if 4*np.pi*area/perimeter**2 > 0.83 else "block"
            if profile is not None:
                left,top,bw,bh = cv2.boundingRect(contour)
                if left==0 or top==0 or left+bw==width or top+bh==height:
                    return []
            found.append(dict(color=color, center_px=center, shape=shape,
                              coverage=round(area/(width*height), 4)))
    return found


def classify(image, roi=None):
    items = candidates(image, roi)
    if len(items) != 1:
        return {"confirmed": False, "color": None, "count": len(items)}
    return dict(confirmed=True, **items[0])


def match_views(fixed, top, target):
    result = {"target": target, "detected": False}
    for key, image in (("fixed_px", fixed), ("top_px", top)):
        matches = [c for c in candidates(image) if c["color"]+"-"+c["shape"] == target]
        if len(matches) != 1:
            return result
        result[key] = matches[0]["center_px"]
    result["detected"] = True
    return result


def frames(path):
    image = cv2.imdecode(np.frombuffer(Path(path).read_bytes(), np.uint8), cv2.IMREAD_COLOR) if Path(path).suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp") else None
    if image is not None:
        yield image
        return
    stream = cv2.VideoCapture(str(path))
    try:
        ok, image = stream.read()
        if not ok:
            raise ValueError("unreadable_input")
        while ok:
            yield image
            ok, image = stream.read()
    finally:
        stream.release()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", nargs="?")
    parser.add_argument("--roi", nargs=4, type=int, metavar=("X", "Y", "W", "H"))
    args = parser.parse_args()
    images = frames(args.file) if args.file else map(sample, ("red", "blue", "mixed", "empty"))
    for index, frame in enumerate(images):
        print(json.dumps(dict(index=index, **classify(frame, args.roi))))
