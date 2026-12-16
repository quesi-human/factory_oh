import asyncio
import importlib.util
import unittest
from contextlib import ExitStack

if importlib.util.find_spec("cv2"):
    import cv2
    import numpy as np
    from end_demo import Bench, demo, frame, settings
    from end_camera import Inspection, calibrate
    from end_sorter import Outputs, Sorter
    from fsm import COLORS


@unittest.skipUnless(importlib.util.find_spec("cv2"),"OpenCV required")
class SorterTests(unittest.TestCase):
    def setUp(self):
        self.cfg = settings()
        self.eye = Inspection(frame(),self.cfg)
        self.bench = Bench(["red"])
        self.sorter = Sorter(self.bench,self.eye,self.bench,self.cfg)

    def test_four_colors(self):
        for color in COLORS:
            images = [cv2.convertScaleAbs(frame(color),alpha=a) for a in (.85,.91,1,1.05,1.1)]
            self.assertEqual(self.eye.stable(images),color)

    def test_red_wrap(self):
        images = {k:frame(k) for k in COLORS}
        hsv = cv2.cvtColor(images["red"],cv2.COLOR_BGR2HSV)
        hsv[185:295,265:320,0] = 179
        images["red"] = cv2.cvtColor(hsv,cv2.COLOR_HSV2BGR)
        bands = calibrate(images,[300,220,40,40])
        self.assertGreater(bands["red"][0],bands["red"][1])
        images["blue"] = images["red"]
        with self.assertRaises(ValueError):
            calibrate(images,[300,220,40,40])

    def test_reject_bad_frames(self):
        mixed = frame("red")
        mixed[135:180,200:255] = (225,0,0)
        for image in (frame(),frame("gray"),frame("blue"),mixed,
                      frame("red",True)):
            self.assertIsNone(self.eye.stable([frame("red")]*4+[image]))
        shifted = frame("red")
        shifted[120:360,190:450] = np.roll(shifted[120:360,190:450],12,axis=1)
        self.assertIsNone(self.eye.stable([frame("red")]*4+[shifted]))
        self.assertIsNone(self.eye.stable([frame("red")]*4))
        mixed[135:180,200:255] = 150
        mixed[130:215,200:255] = 150
        self.assertIsNone(self.eye.stable([mixed]*5))

    def test_recheck_before_push(self):
        self.sorter.job,self.sorter.color = "A","red"
        self.bench.label = "blue"
        step = dict(job_id="A",phase="EJECT",context=dict(mode="select",requested_color="blue",color="red"))
        with self.assertRaisesRegex(ValueError,"color_changed"):
            self.sorter.act(step,lambda:None)
        self.assertFalse(self.bench.commands)

    def test_stuck(self):
        self.sorter.stroke = .06
        self.bench.move = lambda out:None
        with self.assertRaises(TimeoutError):
            self.sorter.eject(lambda:None)

    def test_no_return(self):
        self.sorter.stroke = .09
        self.bench.move = lambda out:setattr(self.bench,"away",True)
        with self.assertRaises(TimeoutError):
            self.sorter.eject(lambda:None)

    def test_no_arrival(self):
        self.sorter.travel = .04
        self.bench.sequence = iter([None])
        with self.assertRaises(TimeoutError):
            self.sorter.transport(lambda:None)
        self.assertFalse(self.bench.moving)

    def test_lost_connection(self):
        def guard():
            if self.bench.moving:
                raise ConnectionError()
        with self.assertRaises(ConnectionError):
            self.sorter.transport(guard)
        self.assertFalse(self.bench.moving)

    def test_tcp(self):
        state,bench = asyncio.run(demo("blue",["red","yellow","blue"],lambda *a:None))
        self.assertEqual(state["phase"],"COMPLETE")
        self.assertEqual(state["context"]["rejected"],2)
        self.assertEqual(bench.commands,["RUN","PUSH","HOME"]*2+["RUN"])

    def test_unknown(self):
        state,bench = asyncio.run(demo("green",["gray"],lambda *a:None))
        self.assertEqual(state["reason"],"CLASSIFY/unknown_color")
        self.assertEqual(bench.commands,["RUN"])

    @unittest.skipUnless(importlib.util.find_spec("gpiozero"),"gpiozero required")
    def test_mock_pwm(self):
        from gpiozero import Device
        from gpiozero.pins.mock import MockFactory, MockPWMPin
        with ExitStack() as stack:
            stack.callback(setattr,Device,"pin_factory",Device.pin_factory)
            Device.pin_factory = MockFactory(pin_class=MockPWMPin)
            out = Outputs(dict(belt_pin=17,servo_pin=18,home_ms=1,push_ms=2,active_high=True),stack)
            self.assertFalse(out.belt.value)
            out.run()
            self.assertTrue(out.belt.value)
            out.stop()
            out.move(True)
            self.assertAlmostEqual(Device.pin_factory.pin(18).state,.1)
            out.move(False)
            self.assertAlmostEqual(Device.pin_factory.pin(18).state,.05)
            out.detach()
            self.assertIsNone(out.servo.value)
