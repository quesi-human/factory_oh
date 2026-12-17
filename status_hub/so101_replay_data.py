import argparse
import shutil
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq


def prepare(root,target):
    files = sorted((root/"data").glob("chunk-*/*.parquet"))
    if not files:
        raise FileNotFoundError(root/"data")
    arrays = {"observation.state":[],"action":[]}
    pos = 0
    for f in files:
        table = pq.read_table(f,columns=["index",*arrays])
        if not np.array_equal(table["index"].to_numpy(),np.arange(pos,pos+len(table))):
            raise ValueError("Invalid frame order")
        for key in arrays:
            arrays[key].append(np.stack(table[key].to_numpy()))
        pos += len(table)
    if pos!=84920:
        raise ValueError("Unexpected number of frames")
    target.mkdir(parents=True,exist_ok=False)
    for k,name in (("observation.state","obs"),("action","act")):
        np.save(target/(name+".npy"),np.concatenate(arrays[k]))
    for view in ("front","wrist"):
        video = root/"videos"/("observation.images."+view)/"chunk-000/file-014.mp4"
        shutil.copyfile(video,target/f"test14_{view}.mp4")


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("dataset",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    prepare(args.dataset,args.output)
