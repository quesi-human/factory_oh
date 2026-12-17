import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from team_dispatch import decode, dispatch, from_file, request


class TeamTests(unittest.TestCase):
    def plan(self):
        return from_file(Path(__file__).with_name("team_delivery.json"))

    def test_delivery(self):
        for color in ("red","green","blue","yellow"):
            for station in ("A","B"):
                plan=self.plan()
                plan["steps"][0]["arguments"]["color"]=color
                plan["steps"][1]["arguments"]["destination"]=station
                self.assertEqual(dispatch(plan)["steps"],
                                 [dict(skill="select",target=color,destination=station)])

    def test_query(self):
        data=dict(status="ready",intent="query",requires_approval=False,answer={"color":"blue"},steps=[])
        self.assertEqual(dispatch(data)["steps"],[])
        data["steps"]=self.plan()["steps"]
        with self.assertRaises(ValueError):
            dispatch(data)

    def test_reject(self):
        for key,value in (("status","rejected"),("intent","pick"),("intent","move"),
                          ("intent","return_home"),("requires_approval",False),
                          ("requires_approval",1),("steps",[]),("approved",True)):
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                dispatch(dict(self.plan(),**{key:value}))

    def test_step_contract(self):
        for i,key,value in [(0,"step",True),(2,"step",1),(1,"tool","shell"),
                            (0,"arguments",dict(color="orange")),
                            (1,"arguments",dict(destination="P1")),
                            (1,"arguments",dict(destination="HOME")),
                            (2,"arguments",dict(x=1))]:
            data=self.plan()
            data["steps"][i][key]=value
            with self.assertRaises(ValueError):
                dispatch(data)

    def test_invalid_json(self):
        for raw in (b'{"status":1,"status":2}',b'a'*16385,b'{}{}'):
            with self.assertRaises(ValueError):
                decode(raw)

    @patch("team_dispatch.subprocess.run")
    def test_transport(self,run):
        command="빨간 블록을 A로 옮겨줘 ' & $HOME"
        output=json.dumps(self.plan()).encode()
        run.return_value=subprocess.CompletedProcess([],0,stdout=output)
        self.assertEqual(request("cjw@cjw-desktop",command),self.plan())
        self.assertNotIn(command,str(run.call_args.args))
        self.assertEqual(json.loads(run.call_args.kwargs["input"]),{"command":command})
        with self.assertRaises(ValueError):
            request("-p@bad",command)
        self.assertEqual(run.call_count,1)
        run.return_value=subprocess.CompletedProcess([],255,stdout=output)
        with self.assertRaises(ConnectionError):
            request("cjw@cjw-desktop",command)
