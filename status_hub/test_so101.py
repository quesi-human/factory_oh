import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from so101_demo import Controller, Sample, Twin, demo, settings
from so101_policy import JOINTS, checkpoint


class ArmInferenceTests(unittest.TestCase):
    def setUp(self):
        self.models = {k:Sample(k) for k in ("PICK","PLACE")}
        self.c = Controller(self.models,settings())
        self.io = Twin()
        self.c.begin(dict(phase="PICK",job_id="one"),self.io.read())

    def pickup(self):
        for _ in range(45):
            cmd,result = self.c.update(self.io.read(),{})
            self.io.write(cmd)
            if result:
                self.assertEqual(result,{"holding":True})
                return
        self.fail("no hold")

    def test_monitor_and_place(self):
        self.pickup()
        self.assertEqual(self.models["PICK"].index,0)
        for _ in range(100):
            self.assertEqual(self.c.monitor(self.io.read()),self.io.writes[-1])
        with self.assertRaisesRegex(ValueError,"unexpected_place"):
            self.c.begin(dict(phase="PLACE",job_id="two"),self.io.read())
        self.c.begin(dict(phase="PLACE",job_id="one"),self.io.read())
        cmd,result = self.c.update(self.io.read(),{})
        self.assertLess(cmd[5],8)
        self.assertIsNone(result)

    def test_loss(self):
        self.pickup()
        with self.assertRaisesRegex(ValueError,"hold_lost"):
            self.c.monitor(self.io.read()[:5]+(1,))

    def test_empty(self):
        pose = self.io.read()
        with self.assertRaisesRegex(ValueError,"empty_grasp"):
            for _ in range(24):
                pose,_ = self.c.update(pose,{})

    def test_limit_and_smoothing(self):
        model = self.models["PICK"]
        model.predict = lambda *_:(1,10,0,0,0,30)
        self.assertEqual(self.c.update(self.io.read(),{})[0],(.75,2,0,0,0,10))
        for v in (float("nan"),float("inf"),21):
            model.predict = lambda *_:(v,)*6
            with self.assertRaises(ValueError):
                self.c.update(self.io.read(),{})

    def test_release_needs_feedback(self):
        self.pickup()
        self.c.begin(dict(phase="PLACE",job_id="one"),self.io.read())
        for _ in range(40):
            cmd,result = self.c.update(self.io.read(),{})
            self.io.pose = cmd[:5]+(12,)
            self.assertIsNone(result)
        self.assertTrue(self.c.releasing)
        self.assertEqual(self.c.arm.phase,"PLACE")

    def test_manifest(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root/"pretrained_model"
            path.mkdir()
            features = {k:dict(names=JOINTS) for k in ("observation.state","action")}
            meta = dict(stage="pick",split_info=dict(fps=30,features=features))
            (root/"run_manifest.json").write_text(json.dumps(meta))
            with self.assertRaisesRegex(ValueError,"wrong_stage"):
                checkpoint(root,"place")
            inputs = {"observation.state":dict(shape=[6]),"observation.images.top":dict(shape=[3,480,640]),
                      "observation.images.wrist":dict(shape=[3,480,640])}
            cfg = dict(type="diffusion",input_features=inputs,output_features=dict(action=dict(shape=[6])))
            (path/"config.json").write_text(json.dumps(cfg))
            with self.assertRaisesRegex(ValueError,"incompatible_policy"):
                checkpoint(root,"pick")
            inputs["observation.images.front"] = inputs.pop("observation.images.top")
            (path/"config.json").write_text(json.dumps(cfg))
            self.assertEqual(checkpoint(root,"pick"),path)

    def test_delivery(self):
        events = []
        result = asyncio.run(demo(lambda s,j:events.append(s)))
        self.assertEqual(result["phase"],"COMPLETE")
        self.assertEqual(events,["PICK","HOLD","PLACE","IDLE","COMPLETE"])

    def test_delivery_interrupted(self):
        events = []
        result = asyncio.run(demo(lambda s,j:events.append(s),True))
        self.assertEqual(result["phase"],"FAULT")
        self.assertNotIn("PLACE",events)
