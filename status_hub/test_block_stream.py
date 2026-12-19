import io
import json
from pathlib import Path
from queue import SimpleQueue
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


from block_stream import Detector,snapshot
from record_pose import record
from team_dispatch import BRIDGE,request
from vision import sample


class StreamTests(unittest.TestCase):
    def test_blank_mixed_and_switch(self):
        detector=Detector()
        for color in ("red","green","yellow"):
            self.assertEqual([detector.update(sample(color)) for _ in range(3)],[None,None,color])
        self.assertIsNone(detector.update(sample("mixed")))
        self.assertIsNone(detector.update(sample("empty")))

    def test_camera_bridge(self):
        with patch("block_stream.cv2.VideoCapture") as cap:
            cap.return_value.read.return_value=(True,sample("green"))
            jpg=snapshot(0)
            cap.return_value.release.assert_called_once()
        files=[]
        class Agent:
            def __init__(self,path):
                files.append(Path(path))
            def process(self,command):
                assert files[-1].read_bytes()==jpg
                return {"command":command}
        def run(*args,**opts):
            with patch.dict(sys.modules,agent_main=SimpleNamespace(RobotAgent=Agent)),patch("sys.stdin",io.StringIO(opts["input"].decode())),patch("sys.stdout",new_callable=io.StringIO) as out:
                exec(BRIDGE,{})
                return SimpleNamespace(returncode=0,stdout=out.getvalue().encode())
        with patch("team_dispatch.subprocess.run",side_effect=run):
            self.assertEqual(request("user@jetson","color",jpg),{"command":"color"})
            self.assertFalse(files[0].exists())
            with self.assertRaises(ValueError):
                request("user@jetson","color",b"bad")

    def test_capture_failure(self):
        with patch("block_stream.cv2.VideoCapture") as cap:
            cap.return_value.read.return_value=(False,None)
            with self.assertRaises(RuntimeError):
                snapshot(0)
            cap.return_value.release.assert_called_once()

    def test_pose(self):
        with tempfile.TemporaryDirectory() as tmp,patch("sys.stdout",io.StringIO()):
            path=Path(tmp)/"sample.jsonl"
            q=SimpleQueue()
            for label in ("home","hold","drop","q"):
                q.put(label)
            record(SimpleNamespace(read=lambda:range(6)),dict(id="mock",use_degrees=True),path,q)
            rows=list(map(json.loads,path.read_text().splitlines()))
            self.assertEqual([r["label"] for r in rows],["home","hold","drop"])
            self.assertEqual(rows[0]["pose"],list(range(5)))
            self.assertEqual(rows[0]["gripper"],5)
