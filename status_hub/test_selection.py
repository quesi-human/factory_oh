import asyncio
import importlib.util
import unittest
from fsm import Process
from server import Registry
from sort_trial import run


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.p=Process()
        self.r=Registry(process=self.p)
        self.ids={d:object() for d in self.r.devices}
        for d,session in self.ids.items():
            self.r.dispatch(session,dict(op="report",device=d,state="ready"))
        self.cmd=dict(op="start",mode="select",approved=True,color="blue")
        self.r.dispatch(object(),self.cmd)
        self.finish(fed=True)
        self.finish(arrived=True,belt_stopped=True)

    def finish(self,**result):
        d=self.p.device
        self.r.dispatch(self.ids[d],dict(op="report",device=d,state="busy",job_id=self.p.job_id))
        self.r.dispatch(self.ids[d],dict(op="finish",device=d,job_id=self.p.job_id,
                        step_id=self.p.step_id,result=dict(success=True,**result)))

    def test_keep_lock(self):
        self.finish(color="blue",confirmed=True)
        self.assertEqual(self.p.phase,"KEEP")
        self.finish(retained=True,belt_stopped=True)
        with self.assertRaisesRegex(ValueError,"remove_retained"):
            self.r.dispatch(object(),self.cmd)
        clear=dict(op="clear_end",job_id=self.p.job_id,empty=True)
        with self.assertRaises(ValueError):
            self.r.dispatch(self.ids["dobot"],clear)
        self.r.dispatch(self.ids["conveyor"],clear)
        self.assertFalse(self.p.retained)
        self.assertEqual(self.p.objects[-1]["state"],"removed")

    def test_identical_blocks_and_duplicate_ack(self):
        first=self.p.context["object_id"]
        self.finish(color="red",confirmed=True)
        step=self.p.view()
        self.finish(cleared=True,motor_home=True)
        with self.assertRaises(ValueError):
            self.p.complete(dict(step,result=dict(success=True,cleared=True,motor_home=True)),0)
        self.assertNotIn("object_id",self.p.context)
        self.finish(fed=True)
        self.finish(arrived=True,belt_stopped=True)
        self.finish(color="red",confirmed=True)
        self.finish(cleared=True,motor_home=False)
        a,b=self.r.dispatch(object(),dict(op="table"))["objects"]
        self.assertEqual(a,dict(object_id=first,color="red",state="ejected"))
        self.assertNotEqual(first,b["object_id"])
        self.assertEqual(b["state"],"check_required")

    def test_wrong_destination(self):
        self.p.require_station=True
        self.p.context["destination"]="A"
        self.finish(color="blue",confirmed=True)
        self.finish(retained=True,belt_stopped=True)
        self.finish(arrived=True,stationary=True,station="HOME")
        self.finish(holding=True)
        self.finish(arrived=True,stationary=True,station="B")
        self.assertEqual(self.p.reason,"DELIVER/station_mismatch")
        self.assertEqual(self.p.objects[-1]["state"],"check_required")
        self.r.dispatch(object(),dict(op="reset",job_id=self.p.job_id))
        self.assertTrue(self.r.process.require_station)
        self.assertEqual(self.r.process.objects,[])

    def test_stuck(self):
        self.finish(color="red",confirmed=True)
        self.finish(cleared=True,motor_home=False)
        self.assertEqual(self.p.reason,"EJECT/eject_unconfirmed")

    def test_unknown(self):
        self.finish(confirmed=False)
        self.assertEqual(self.p.reason,"CLASSIFY/unknown_color")

    @unittest.skipUnless(importlib.util.find_spec("cv2"),"requires OpenCV")
    def test_tcp(self):
        for seq,goal,limit,count,phase in [("red,yellow,blue",None,3,2,"COMPLETE"),
                 ("green,blue","A",2,1,"COMPLETE"), ("red",None,2,2,"FAULT")]:
            state=asyncio.run(run("blue",seq,goal,limit,lambda *a:None))
            self.assertEqual(state["phase"],phase)
            self.assertEqual(state["context"]["rejected"],count)
            self.assertEqual(state["context"]["destination"],goal)
            self.assertEqual(state["context"].get("retained",False),not goal and phase=="COMPLETE")
