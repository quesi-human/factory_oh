import asyncio
import io
import json
import unittest
from unittest.mock import Mock, patch

from agent import Conversation, execute, validate
from agent_demo import simulate


def selection(color="red", dest="A"):
    return dict(skill="select",target=color,destination=dest)


def proposal(chat,text,*steps):
    content=json.dumps(dict(reply="",steps=list(steps)))
    response=io.BytesIO(json.dumps({"message":{"content":content}}).encode())
    with patch("agent.urllib.request.urlopen",return_value=response):
        return chat.propose(text)


def batch():
    return proposal(Conversation("test"),"상태 확인하고 빨간 블록 두 개만 골라서 창고 1로 보내 줘",selection())


class BatchTests(unittest.TestCase):
    def test_two_jobs(self):
        plan=batch()
        self.assertEqual([s["skill"] for s in plan["steps"]],["status","select","select"])
        status,first,second=asyncio.run(simulate(plan,lambda _: '승인'))
        self.assertIn("message",status)
        self.assertNotEqual(first["job_id"],second["job_id"])
        for job in (first,second):
            self.assertEqual(job["phase"],"COMPLETE")
            self.assertEqual(job["context"]["destination"],"A")
            self.assertEqual(job["context"]["rejected"],1)

    def test_clarify(self):
        chat=Conversation("test")
        self.assertFalse(proposal(chat,"파란 블록 두 개만 골라서 배송해 줘")["steps"])
        step=selection("blue","B")
        self.assertEqual(proposal(chat,"2번",step)["steps"],[step,step])

    def test_block(self):
        for text in ("빨간 블록 두 개만 남겨","파란색만 골라 창고 1로 보내",
                     "빨간색만 골라 창고 10으로 보내","빨간 블록 5개 골라서 창고 1로 보내",
                     "빨간색만 골라 창고 1로 보내지 마","빨간색만 골라 1번이나 2번으로 보내"):
            self.assertFalse(proposal(Conversation("test"),text,selection())["steps"],text)
        with self.assertRaises(ValueError):
            validate(dict(reply="",steps=[selection(dest="")]*2))
        with self.assertRaises(ValueError):
            proposal(Conversation("test"),"빨간 블록 골라서 창고 1로 배송",selection(),selection())

    def test_cancel(self):
        hub=Mock()
        self.assertEqual(execute(batch(),hub,lambda _: "취소"),[])
        self.assertFalse(hub.mock_calls)

    def test_fault(self):
        hub=Mock()
        hub.table.return_value=dict(fsm=dict(phase="IDLE"),message=[dict(state="ready",connection="online")])
        hub.request.return_value=dict(fsm=dict(phase="FAULT",job_id="one"))
        result=execute(batch(),hub,lambda _: "승인")
        self.assertEqual(result[-1]["phase"],"FAULT")
        self.assertEqual(hub.request.call_count,1)
