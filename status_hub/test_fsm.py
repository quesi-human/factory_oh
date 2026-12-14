import asyncio
import unittest
from demo_fsm import run
from fsm import Process
from server import Registry


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.p = Process()
        self.hub = Registry(process=self.p)
        self.sessions = {d: object() for d in self.hub.devices}
        self.control = object()
        for d in self.sessions:
            self.report(d, "ready")

    def report(self, device, state):
        self.hub.dispatch(self.sessions[device], dict(op="report", device=device,
                          state=state, job_id=self.p.job_id))

    def begin(self):
        self.hub.dispatch(self.control, {"op": "start"})

    def finish(self, **result):
        result.setdefault("success", True)
        d = self.p.device
        self.report(d, "busy")
        msg = dict(op="finish", device=d, job_id=self.p.job_id,
                   step_id=self.p.step_id, result=result)
        self.hub.dispatch(self.sessions[d], msg)
        return msg

    def test_tcp_cycles(self):
        history = asyncio.run(run(lambda *args: None))
        self.assertEqual(history, ("FEED TO_CAMERA CLASSIFY SORT DOCK PICK DELIVER PLACE RETURN "
                                   "COMPLETE DOCK REDETECT PICK DELIVER PLACE RETURN COMPLETE").split())

    def test_unconfirmed(self):
        self.begin()
        self.finish()
        self.finish(arrived=True)
        self.finish(color="red", confirmed=False)
        self.assertEqual(self.p.reason, "CLASSIFY/unknown_color")
        with self.assertRaises(ValueError):
            self.begin()
        self.hub.dispatch(self.control, dict(op="reset", job_id=self.p.job_id))
        self.assertEqual(self.hub.process.phase, "IDLE")

    def test_failed_action(self):
        self.begin()
        self.finish(success=False)
        self.assertEqual(self.p.reason, "FEED/action_failed")

    def test_missing_arrival(self):
        self.begin()
        self.finish()
        self.finish()
        self.assertEqual(self.p.reason, "TO_CAMERA/arrival_unconfirmed")

    def test_no_pick_without_stop(self):
        self.begin()
        self.finish()
        self.finish(arrived=True)
        self.finish(color="blue", confirmed=True)
        self.assertEqual(self.p.context["destination"], "B")
        self.finish(arrived=True)
        self.finish(arrived=True, stationary=False)
        self.assertEqual(self.p.reason, "DOCK/position_unconfirmed")

    def test_stale_or_foreign_completion(self):
        self.begin()
        self.report("dobot", "done")
        self.assertEqual(self.p.phase, "FEED")
        self.report("dobot", "busy")
        msg = dict(op="finish", device="dobot", job_id=self.p.job_id, step_id=self.p.step_id)
        for key in ("job_id", "step_id"):
            with self.assertRaisesRegex(ValueError, "unexpected_completion"):
                self.hub.dispatch(self.sessions["dobot"], dict(msg, **{key: "old"}))
        with self.assertRaisesRegex(ValueError, "not_device_owner"):
            self.hub.dispatch(self.control, msg)
        self.assertEqual(self.p.phase, "FEED")

    def test_advanced_gates(self):
        msg = dict(op="start", mode="advanced", approved=True, target="box", destination="A")
        with self.assertRaises(ValueError):
            self.hub.dispatch(self.control, msg)
        self.p.basic_passed = True
        with self.assertRaises(ValueError):
            self.hub.dispatch(self.control, dict(msg, approved=False))
        self.hub.dispatch(self.control, msg)
        self.finish(arrived=True, stationary=True)
        self.finish(target="other", detected=True, frame="cam", xyz=[1, 2, 3])
        self.assertEqual(self.p.reason, "REDETECT/target_unconfirmed")

    def test_timeout(self):
        self.begin()
        self.p.deadline = 0
        self.hub.tick()
        self.assertEqual(self.p.reason, "FEED/timeout")

    def reach_pick(self):
        self.begin()
        self.finish()
        self.finish(arrived=True)
        self.finish(color="red", confirmed=True)
        self.finish(arrived=True)
        self.finish(arrived=True, stationary=True)

    def test_pick_requires_hold(self):
        self.reach_pick()
        self.finish()
        self.assertEqual(self.p.reason, "PICK/grip_unconfirmed")

    def test_hold_loss(self):
        self.reach_pick()
        self.finish(holding=True)
        self.assertEqual(self.hub.table(["so101"])[0]["state"], "holding")
        self.report("so101", "idle")
        self.assertEqual(self.p.reason, "DELIVER/hold_lost")

    def test_hold_other_job(self):
        self.reach_pick()
        self.finish(holding=True)
        self.hub.dispatch(self.sessions["so101"], dict(op="report", device="so101",
                                                       state="holding", job_id="other"))
        self.assertEqual(self.p.reason, "DELIVER/hold_lost")

    def test_unconfirmed_release(self):
        self.reach_pick()
        self.finish(holding=True)
        self.finish(arrived=True, stationary=True)
        self.finish()
        self.assertEqual(self.p.reason, "PLACE/release_unconfirmed")

    def test_stale_before_refresh(self):
        self.begin()
        self.hub.ttl = 0
        self.report("dobot", "ready")
        self.assertEqual(self.p.phase, "FAULT")

    def test_disconnect(self):
        self.begin()
        self.hub.disconnect(self.sessions["jetson"])
        self.assertEqual(self.p.reason, "FEED/jetson/offline")

    def test_device_error(self):
        self.begin()
        self.report("so101", "error")
        self.assertEqual(self.p.reason, "FEED/so101/error")

    def test_abort(self):
        self.begin()
        self.hub.dispatch(self.control, dict(op="abort", job_id=self.p.job_id))
        self.assertEqual(self.p.reason, "FEED/aborted")
