import unittest

from cell import GOALS, HOME, free
from drive_sim import Drive, SCENES


class DriveTests(unittest.TestCase):
    def trip(self,dest,scene):
        d=Drive()
        d.start(dest)
        for _ in range(20):
            d.tick()
        d.change(scene)
        return d

    def finish(self,d):
        for _ in range(1500):
            d.tick()
            self.assertTrue(free(d.xy,SCENES[d.scene]))
            self.assertFalse(d.v and d.w)
            if d.phase=="COMPLETE":
                break
        self.assertEqual(d.phase,"COMPLETE")
        self.assertEqual(d.xy,HOME)
        self.assertEqual([e["position_mm"] for e in d.events if e["event"]=="ARRIVE"],
                         [GOALS[d.destination],HOME])
        self.assertTrue(d.report()["simulation_only"])
        return d.distance

    def test_round_trip(self):
        self.assertEqual(self.finish(self.trip("A","clear")),4600)
        self.assertEqual(self.finish(self.trip("B","clear")),2000)

    def test_detour(self):
        self.assertEqual(self.finish(self.trip("B","detour")),3400)
        self.finish(self.trip("A","detour"))

    def test_block_and_resume(self):
        for dest in GOALS:
            d=self.trip(dest,"wall")
            self.assertTrue(d.paused)
            self.assertEqual(d.events[-1]["event"],"BLOCKED")
            d.resume()
            self.assertTrue(d.paused)
            d.change("clear")
            for _ in range(100):
                d.tick()
            self.assertEqual(d.distance,200)
            self.assertEqual((d.v,d.w),(0,0))
            d.resume()
            self.finish(d)

    def test_pause_between_nodes(self):
        d=self.trip("B","clear")
        d.tick()
        pos=d.xy
        d.pause()
        d.change("detour")
        d.tick()
        self.assertEqual(d.xy,pos)
        d.resume()
        self.finish(d)

    def test_block_return(self):
        d=self.trip("B","clear")
        for _ in range(200):
            d.tick()
            if d.phase=="RETURN":
                break
        self.assertEqual(d.phase,"RETURN")
        d.change("wall")
        self.assertTrue(d.paused)
        self.assertEqual(d.xy,GOALS["B"])
        d.change("clear")
        d.resume()
        self.finish(d)

    def test_busy(self):
        with self.assertRaises(ValueError):
            self.trip("A","clear").start("B")
