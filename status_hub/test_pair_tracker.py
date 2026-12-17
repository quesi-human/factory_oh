import importlib.util
import unittest


@unittest.skipUnless(importlib.util.find_spec("cv2"),"OpenCV required")
class TrackerTests(unittest.TestCase):
    def setUp(self):
        import pair_tracker as v
        self.v=v
        self.tracker=v.PairTracker(v.MOCK_TRANSFORM)

    def test_count_and_recovery(self):
        for color in self.v.COLORS:
            self.tracker.clear()
            updates=[self.tracker.update(*self.v.sample_pair(color,x)) for x in range(70,170,5)]
            self.assertFalse(updates[1]["confirmed"])
            self.assertTrue(updates[2]["confirmed"])
            self.assertEqual(sum(len(r["new_ids"]) for r in updates),1)
            a,b=self.v.sample_pair(color,165)
            self.assertFalse(self.tracker.update(a,b*0)["confirmed"])
            for _ in range(3):
                result=self.tracker.update(a,b)
            self.assertTrue(result["confirmed"])
            self.assertEqual(result["new_ids"],[])
        self.assertEqual(result["total"],4)

    def test_disagreement(self):
        a,b=self.v.sample_pair("red",90)
        for bad in [self.v.sample_pair("blue",90)[1],self.v.sample_pair("red",170)[1],a]:
            for _ in range(4):
                result=self.tracker.update(a,bad)
            self.assertEqual(result["total"],0)
            self.assertFalse(result["confirmed"])

    def test_two_same_color(self):
        a,b=self.v.sample_pair("red",80)
        c,d=self.v.sample_pair("red",200)
        for _ in range(5):
            result=self.tracker.update(a+c,b+d)
        self.assertEqual(result["total"],2)
        self.assertFalse(result["confirmed"])
        self.assertEqual(self.tracker.update(a,b)["reason"],"track_lost")

    def test_circle_and_stream_length(self):
        import vision
        frame=vision.sample("blue")
        identity=self.v.np.eye(3)
        result=list(self.v.replay([frame]*4,[frame]*4,identity))[-1]
        self.assertEqual(result["objects"][0]["shape"],"circle")
        self.assertFalse(result["confirmed"])
        with self.assertRaises(ValueError):
            list(self.v.replay([frame],[],identity))
        with self.assertRaises(ValueError):
            self.v.PairTracker(self.v.np.zeros((3,3)))
