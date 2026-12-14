import asyncio
import importlib.util
import unittest
from unittest.mock import Mock

from plan import approve, parse


class CommandTests(unittest.TestCase):
    def test_cancel(self):
        hub = Mock()
        self.assertIsNone(approve(hub, "빨간 블록을 집어서 1번으로 옮겨", lambda _: "취소"))
        hub.request.assert_not_called()

    def test_ambiguous(self):
        for text in ("블록 옮겨", "파란 공을 A나 B로 옮겨", "파란 공을 A로 옮겨 그리고 빨간 블록을 B로 옮겨"):
            with self.assertRaises(ValueError):
                parse(text)


@unittest.skipUnless(importlib.util.find_spec("cv2"), "install requirements-vision.txt")
class VisionTests(unittest.TestCase):
    def test_roi(self):
        import vision
        mixed = vision.sample("mixed")
        self.assertFalse(vision.classify(mixed)["confirmed"])
        self.assertFalse(vision.classify(vision.sample("empty"))["confirmed"])
        self.assertEqual(vision.classify(mixed, (0, 0, 155, 240))["color"], "red")
        self.assertEqual(vision.classify(mixed, (155, 0, 165, 240))["color"], "blue")
        with self.assertRaises(ValueError):
            vision.classify(mixed, (-1, 0, 100, 100))

    def test_two_views(self):
        import vision
        a, b = vision.sample("red"), vision.sample("blue")
        self.assertFalse(vision.match_views(a, b, "red-block")["detected"])
        self.assertTrue(vision.match_views(b, b[:, ::-1], "blue-circle")["detected"])
        import numpy as np
        self.assertFalse(vision.match_views(np.hstack([a,a]), a, "red-block")["detected"])

    def test_end_to_end(self):
        from trial import run
        history = asyncio.run(run("blue", lambda *args: None))
        self.assertEqual([s["context"]["destination"] for s in history if s["phase"] == "COMPLETE"], ["B", "B"])
        self.assertEqual(history[-1]["context"]["frame"], "mock_only")

    def test_ambiguous_stops_sort(self):
        from trial import run
        history = asyncio.run(run("mixed", lambda *args: None))
        self.assertEqual(history[-1]["reason"], "CLASSIFY/unknown_color")
        self.assertNotIn("SORT", [s["phase"] for s in history])
