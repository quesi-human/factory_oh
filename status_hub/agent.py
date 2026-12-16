import argparse
from copy import deepcopy
import json
import time
import urllib.request
from client import Client
from fsm import ADVANCED, BASIC, COLORS

TARGETS = ["red-block", "red-circle", "blue-block", "blue-circle"]
SKILLS = {"status": [], "sort": [s for s,_ in BASIC], "deliver": [s for s,_ in ADVANCED]}
SKILLS["select"]=["FEED","TO_END","CLASSIFY","EJECT ↺ / KEEP"]
SCHEMA = {"type":"object","required":["reply","steps"],"properties":{
    "reply":{"type":"string"},
    "steps":{"type":"array","maxItems":4,"items":{"type":"object",
        "required":["skill","target","destination"],"additionalProperties":False,
        "properties":{"skill":{"enum":list(SKILLS)},"target":{"enum":[""]+TARGETS+list(COLORS)},
                      "destination":{"enum":["","A","B"]}}}}},"additionalProperties":False}
SYSTEM = """한국어 물류 모의실험 계획자. 실행했다고 말하지 말고 계획 또는 질문만 한국어로 답한다.
컨베이어에서 한 색만 남기거나 선별할 때는 select 하나만 쓴다. target은 red, blue, green, yellow 중 하나다.
목적지를 말하지 않으면 끝단 보관이므로 destination은 빈 문자열이다. 배송도 요청하면 목적지를 지정한다.
예시 '파란 블록만 남겨 줘' → {"reply":"선별","steps":[{"skill":"select","target":"blue","destination":""}]}
등록 기능 status는 상태 조회, sort는 기본 자동 색상 분류, deliver는 물체 한 개 배송이다.
status와 sort의 target과 destination은 빈 문자열이다. deliver는 두 값이 모두 필수다.
빨강 red, 파랑 blue, 블록 block, 공 circle. 1번/왼쪽 A, 2번/오른쪽 B.
지시 순서대로 steps를 작성한다. 불명확하거나 대상, 목적지, 지원 기능이 부족하면
steps를 비우고 질문한다. 없는 기능을 만들거나 물체를 추정하지 않는다.
직전 대화에서 명시한 값은 이어받고 변경 사항을 반영해 최종 계획만 출력한다.
사용자가 요청한 작업만 나열한다. 배송을 위해 임의로 status나 sort를 추가하지 않는다.
예시 1. '빨간 블록을 옮겨 줘' → {"reply":"어느 작업대로 옮길까요?","steps":[]}
예시 2. '파란 공을 2번에 배송해' → {"reply":"파란 공을 2번에 배송할까요?","steps":[{"skill":"deliver","target":"blue-circle","destination":"B"}]}
예시 3. '상태 확인하고 자동 분류해' → {"reply":"상태 조회 후 자동 분류할까요?","steps":[{"skill":"status","target":"","destination":""},{"skill":"sort","target":"","destination":""}]}"""


def validate(plan):
    if not isinstance(plan,dict) or set(plan) != {"steps","reply"} or not isinstance(plan["reply"],str):
        raise ValueError("invalid_plan")
    steps = plan["steps"]
    if not isinstance(steps,list) or len(steps)>4:
        raise ValueError("invalid_steps")
    for s in steps:
        if not isinstance(s,dict) or set(s)!={"skill","target","destination"}:
            raise ValueError("invalid_step")
        if s["skill"] == "select":
            if s["target"] not in COLORS or s["destination"] not in ("","A","B") or len(steps)!=1:
                raise ValueError("invalid_selection")
        elif s["skill"] == "deliver":
            if s["target"] not in TARGETS or s["destination"] not in ("A","B"):
                raise ValueError("unknown_goal")
        elif s["skill"] not in ("status","sort") or s["target"]!="" or s["destination"]!="":
            raise ValueError("unknown_skill")
    return steps


class Conversation:
    def __init__(self, model):
        self.model, self.history = model, []
        self.pending = False

    def propose(self,text):
        turn = {"role":"user","content":text}
        schema=deepcopy(SCHEMA)
        if any(w in text for w in ("남겨","남기","골라","치워","선별","만 두")):
            spec=schema["properties"]["steps"]
            spec["maxItems"]=1
            spec["items"]["properties"]["skill"]={"enum":["select"]}
            spec["items"]["properties"]["target"]={"enum":list(COLORS)}
            if not any(w in text for w in ("배송","옮겨","배달","보내","작업대","1번","2번")):
                spec["items"]["properties"]["destination"]={"enum":[""]}
        body = {"model":self.model, "messages":[{"role":"system","content":SYSTEM}]+self.history[-8:]+[turn],
                "format":schema,"think":False,"stream":False,
                "options":{"temperature":0,"num_ctx":4096,"num_predict":500}}
        req=urllib.request.Request("http://127.0.0.1:11434/api/chat",json.dumps(body).encode(),
                                   {"Content-Type":"application/json"})
        with urllib.request.urlopen(req,timeout=120) as response:
            content=json.load(response)["message"]["content"]
        plan=json.loads(content)
        steps=validate(plan)
        def mentions(words):
            return any(w in text for w in words)
        delivery = self.pending or mentions(("옮","배송","가져","배달","운반","보내","이동","놔","놓아"))
        destinations = {d for d,words in (("A",("왼쪽","왼편","1번","작업대 1","작업대1","A")),
                                         ("B",("오른쪽","오른편","2번","작업대 2","작업대2","B")))
                        if mentions(words)}
        moves=[s for s in steps if s["skill"]=="deliver"]
        if any(s["skill"]=="select" for s in steps) or mentions(("남겨","남기","골라","치워","선별","만 두")):
            colors={"red":("빨","붉","적색","red"),"blue":("파란","파랑","청색","파랗","blue"),
                    "green":("초록","녹색","green"),"yellow":("노랑","노란","황색","yellow")}
            specified=[c for c,words in colors.items() if mentions(words)]
            s=steps[0] if steps else {}
            if (s.get("skill")!="select" or specified!=[s["target"]] or
                    destinations!=({s["destination"]} if s["destination"] else set()) or
                    (mentions(("배송","옮겨","배달","보내")) and not destinations)):
                plan={"reply":"남길 색상 하나와 배송 여부를 다시 알려주세요.","steps":[]}
            else:
                end=s["destination"]+" 배송" if s["destination"] else "끝단 보관"
                plan["reply"]=s["target"]+" 한 개 선별 → "+end
        elif delivery and not destinations:
            plan={"reply":"어느 작업대로 옮길까요? 왼쪽은 1번, 오른쪽은 2번입니다.","steps":[]}
        elif (delivery and not moves or any(s["destination"] not in destinations for s in moves)
              or any(s["skill"]=="sort" for s in steps) and not mentions(("분류","선별","정렬"))
              or any(s["skill"]=="status" for s in steps) and not mentions(("상태","현황","준비","조회"))):
            plan={"reply":"대상과 작업을 확인할 수 없습니다. 원하는 작업을 다시 알려주세요.","steps":[]}
        elif steps:
            labels={"status":"상태 조회","sort":"기본 색상 분류"}
            names={"red-block":"빨간 블록","blue-block":"파란 블록","red-circle":"빨간 공","blue-circle":"파란 공"}
            plan["reply"]=" → ".join(labels[s["skill"]] if s["skill"] in labels else
                names[s["target"]]+" 배송 ("+s["destination"]+")" for s in steps)
        self.pending=delivery and not plan["steps"]
        self.history.extend([turn,{"role":"assistant","content":json.dumps(plan,ensure_ascii=False)}])
        return plan


def execute(plan,hub,ask=input):
    steps=validate(plan)
    for i,s in enumerate(steps,1):
        print(i,s["skill"],s["target"],s["destination"]," → ".join(SKILLS[s["skill"]]))
    if any(s["skill"]!="status" for s in steps) and ask("모의 실행은 '승인' 입력 > ").strip()!="승인":
        return []
    results=[]
    for s in steps:
        if s["skill"]=="status":
            results.append(hub.table())
            continue
        limit=time.monotonic()+8
        while True:
            info=hub.table()
            if info["fsm"]["phase"] not in ("IDLE","COMPLETE"):
                raise ValueError("controller_not_idle")
            if all(r["state"] in ("ready","idle") for r in info["message"]):
                break
            if time.monotonic() > limit:
                raise TimeoutError("devices_not_ready")
            time.sleep(.1)
        args={"mode":"basic"} if s["skill"]=="sort" else dict(mode="advanced",
            approved=True,target=s["target"],destination=s["destination"])
        if s["skill"]=="select":
            args=dict(mode="select",approved=True,color=s["target"],destination=s["destination"] or None)
        current=hub.request(op="start",**args)["fsm"]
        job=current["job_id"]
        limit=time.monotonic()+310
        while current["phase"] not in ("FAULT","COMPLETE"):
            if time.monotonic()>limit:
                raise TimeoutError("job_timeout")
            time.sleep(.1)
            current=hub.request(op="status")["fsm"]
            if current["job_id"]!=job:
                raise ValueError("job_changed")
        results.append(current)
        if current["phase"]=="FAULT":
            break
    return results


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--model",default="qwen3.5:2b")
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--simulate",action="store_true",help="allow approved local mock requests")
    args=parser.parse_args()
    chat=Conversation(args.model)
    while True:
        text=input("명령 (종료 / 초기화) > ").strip()
        if text=="종료":
            break
        if text=="초기화":
            chat.history.clear()
            chat.pending=False
            continue
        try:
            plan=chat.propose(text)
            print(plan["reply"])
            if args.simulate and plan["steps"]:
                with Client("127.0.0.1",args.port) as hub:
                    print(execute(plan,hub))
            else:
                print(plan["steps"])
        except (OSError,ValueError,KeyError) as exc:
            print("진행 중단",exc)
