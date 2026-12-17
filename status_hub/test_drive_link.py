import importlib.util
import threading
import time
import unittest
from types import SimpleNamespace

from cell import HOME, GOALS
from drive_link import DriveLink
from drive_sim import Drive


def request(n=1):
    return dict(reply="test",steps=[dict(skill="select",target="red",destination="B")
                                    for _ in range(n)])


class LinkTests(unittest.TestCase):
    def test_no_spurious_arrival(self):
        link=DriveLink()
        drive=Drive()
        drive.start("B")
        link.step=dict(device="turtlebot3",phase="DELIVER",job_id="1",step_id="2",
                       context=dict(destination="B"))
        drive.pause()
        for _ in range(400):
            link.advance(drive)
        self.assertTrue(link.ack.empty())
        drive.resume()
        for _ in range(400):
            link.advance(drive)
        self.assertEqual(drive.phase,"DROP")
        self.assertEqual(link.ack.get_nowait(),(("1","2","DELIVER"),"B",1000))
        self.assertTrue(link.ack.empty())
        link.step.update(phase="PLACE",device="so101")
        for _ in range(100):
            link.advance(drive)
        self.assertEqual(drive.xy,GOALS["B"])

    @unittest.skipUnless(importlib.util.find_spec("cv2"),"OpenCV required")
    def test_tcp_stop_resume_and_cancel(self):
        for cancel in (False,True):
            with self.subTest(cancel=cancel):
                self.exercise(cancel)

    def exercise(self,cancel):
        link=DriveLink()
        d=Drive()
        window=SimpleNamespace(drive=d,begin_trip=d.start)
        worker=threading.Thread(target=link.run,args=(request(2 if cancel else 1),),daemon=True)
        worker.start()
        phases=[]
        ids=[]
        since=None
        end=time.monotonic()+18
        try:
            while time.monotonic()<end:
                while not link.events.empty():
                    kind,data=link.events.get()
                    if kind=="error":
                        self.fail(data)
                    if kind=="vision":
                        self.assertTrue(data["confirmed"])
                        ids.append(data["objects"][0]["id"])
                        continue
                    if kind=="finished":
                        self.assertEqual(ids,[1,2])
                        self.assertIsNotNone(since)
                        if cancel:
                            self.assertNotIn("PLACE",phases)
                            self.assertEqual(phases.count("DELIVER"),1)
                            self.assertEqual(d.distance,200)
                            self.assertEqual(data[-1]["phase"],"FAULT")
                        else:
                            self.assertIn("PLACE",phases)
                            self.assertIn("RETURN",phases)
                            self.assertEqual(data[-1]["phase"],"COMPLETE")
                            self.assertEqual(d.xy,HOME)
                            self.assertEqual(d.distance,2000)
                        return
                    phases.append(data["phase"])
                    link.accept(data,window)
                for _ in range(10):
                    link.advance(d)
                    if d.distance==200 and since is None:
                        d.change("wall")
                        since=time.monotonic()
                if d.paused and since and not link.cancel.is_set():
                    self.assertEqual(link.step["phase"],"DELIVER")
                    if time.monotonic()-since>.65:
                        if cancel:
                            link.cancel.set()
                        else:
                            d.change("clear")
                            d.resume()
                time.sleep(.01)
            self.fail(phases)
        finally:
            link.cancel.set()
            worker.join(3)
