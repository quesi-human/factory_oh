import unittest
from arm_buffer import ArmBuffer


class ArmTests(unittest.TestCase):
    def test_stale_actions(self):
        arm=ArmBuffer()
        token=arm.start("one")
        arm.enqueue(token,[[i]*6 for i in range(8)])
        self.assertEqual(arm.tick(),(0,)*6)
        self.assertTrue(arm.hold("one",[1]*6,True,True))
        self.assertFalse(arm.queue)
        for _ in range(90):
            self.assertEqual(arm.tick(),(1,)*6)
        with self.assertRaises(ValueError):
            arm.place("one",False)
        arm.place("one",True)
        arm.released()
        arm.start("two")
        with self.assertRaises(ValueError):
            arm.enqueue(token,[[2]*6])

    def test_unconfirmed(self):
        arm=ArmBuffer()
        token=arm.start("one")
        arm.enqueue(token,[[1]*6])
        self.assertFalse(arm.hold("one",[0]*6,True,False))
        self.assertIsNone(arm.tick())
        self.assertEqual(arm.phase,"FAULT")
