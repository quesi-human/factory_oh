import unittest
from unittest.mock import Mock
from cell import route, HOME, GOALS, BLOCK, DeviceTwin, free, replan
from agent import validate, execute


class CellTests(unittest.TestCase):
    def test_paths(self):
        for goal in GOALS.values():
            for obs in ((),(BLOCK,)):
                for start,end in ((HOME,goal),(goal,HOME)):
                    path=route(start,end,obs)
                    self.assertEqual((path[0],path[-1]),(start,end))
                    for (x,y),(u,v) in zip(path,path[1:]):
                        self.assertEqual(abs(x-u)+abs(y-v),50)
                        for i in range(51):
                            self.assertTrue(free((x+(u-x)*i/50,y+(v-y)*i/50),obs))
        self.assertGreater(len(route(HOME,GOALS["B"],(BLOCK,))),len(route(HOME,GOALS["B"])))

    def test_blocked(self):
        twin=DeviceTwin(((0,1000,2000,1100),))
        result=twin.act(dict(job_id="1",step_id="1",phase="DELIVER",context={"destination":"B"}))
        self.assertFalse(result["arrived"])
        self.assertEqual(twin.position,HOME)

    def test_in_motion(self):
        path=route(HOME,GOALS["B"])
        state, new=replan(path,4,(BLOCK,))
        self.assertEqual((state,new[0],new[-1]),("DETOUR",path[4],GOALS["B"]))
        self.assertEqual(replan(path,4,((0,1000,2000,1100),)),("STOP",[path[4]]))

    def test_job(self):
        twin=DeviceTwin()
        step=dict(job_id="1",step_id="1",phase="PICK",context={})
        self.assertTrue(twin.act(step)["holding"])
        with self.assertRaises(ValueError):
            twin.act(step)
        self.assertFalse(twin.act(dict(step,phase="PLACE",job_id="2",step_id="2"))["released"])

    def test_no_action(self):
        hub=Mock()
        plan={"reply":"확인","steps":[{"skill":"deliver","target":"blue-circle","destination":"A"}]}
        self.assertEqual(execute(plan,hub,lambda _:"취소"),[])
        self.assertEqual(hub.mock_calls,[])
        for key,value in (("skill","shell"),("target","unknown"),("destination","Z"),("extra",1)):
            with self.assertRaises(ValueError):
                validate(dict(plan,steps=[dict(plan["steps"][0],**{key:value})]))
