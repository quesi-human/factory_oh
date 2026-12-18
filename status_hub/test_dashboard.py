import importlib.util
import time
import unittest


@unittest.skipUnless(importlib.util.find_spec("cv2"),"OpenCV required")
class DashboardTests(unittest.TestCase):
    def setUp(self):
        from dashboard import Dashboard
        self.app=Dashboard()

    def action(self,op,**params):
        self.app.action(dict(op=op,revision=self.app.revision,**params))

    def test_pair(self):
        from dashboard import PALETTE,views,TRANSFORM,cv2,np,PairTracker
        for color in PALETTE:
            tracker=PairTracker(np.vstack([cv2.invertAffineTransform(TRANSFORM),[0,0,1]]))
            for x in (100,120,140):
                result=tracker.update(*views(color,x))
            self.assertTrue(result["confirmed"])
            self.assertEqual(result["color"],color)

    def test_replacement(self):
        self.action("plan",source="example")
        rev=self.app.revision
        self.assertTrue(self.app.plan)
        with self.assertRaises(ValueError):
            self.action("plan",source="json",text="{}")
        self.assertIsNone(self.app.plan)
        with self.assertRaises(ValueError):
            self.app.action(dict(op="approve",revision=rev))
        with self.assertRaises(ValueError):
            self.action("speed",value=1.0)
        self.assertIsNone(self.app.link)

    def test_cancel_response(self):
        self.app.events.put((self.app.revision,dict(reply="late",steps=[{}]),None))
        self.action("cancel")
        self.app.tick()
        self.assertIsNone(self.app.plan)

    def test_tcp(self):
        self.action("plan",source="example")
        self.assertFalse(self.app.rows)
        self.action("speed",value=5)
        self.action("approve")
        try:
            with self.assertRaises(ValueError):
                self.action("approve")
            online=False
            limit=time.monotonic()+17
            while self.app.link and time.monotonic()<limit:
                self.app.tick()
                online |= sum(r["connection"]=="online" for r in self.app.rows)==5
                time.sleep(.012)
            self.assertTrue(online)
            state=self.app.snapshot()
            self.assertEqual(state["state"],"완료",state["notice"])
            self.assertEqual(state["rows"],[])
            self.assertEqual(state["completed"],1)
            self.assertEqual(state["rejected"],1)
            self.assertEqual(state["drive"]["distance"],4600)
            self.assertEqual(state["vision"]["objects"][0]["color"],"red")
        finally:
            if self.app.link:
                self.app.link.cancel.set()
