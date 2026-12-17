import argparse
from copy import deepcopy
import json
import re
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
컨베이어에서 한 색만 남기거나 골라 배송할 때는 수량에 관계없이 select 하나로 표현한다. 반복은 실행기가 맡는다. target은 red, blue, green, yellow 중 하나다.
창고 1은 A, 창고 2는 B다. 상태 조회를 먼저 요청하면 status 다음에 select를 쓴다.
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
    selections = []
    for s in steps:
        if not isinstance(s,dict) or set(s)!={"skill","target","destination"}:
            raise ValueError("invalid_step")
        if s["skill"] == "select":
            if s["target"] not in COLORS or s["destination"] not in ("","A","B"):
                raise ValueError("invalid_selection")
            selections.append(s)
        elif s["skill"] == "deliver":
            if s["target"] not in TARGETS or s["destination"] not in ("A","B"):
                raise ValueError("unknown_goal")
        elif s["skill"] not in ("status","sort") or s["target"]!="" or s["destination"]!="":
            raise ValueError("unknown_skill")
    if selections:
        prefix = steps[:-len(selections)]
        if (steps[len(prefix):] != selections or [s["skill"] for s in prefix] not in ([],["status"])
                or any(s != selections[0] for s in selections)
                or len(selections)>1 and not selections[0]["destination"]):
            raise ValueError("invalid_selection_batch")
    return steps


def quantity(text):
    words = {"한":1,"하나":1,"두":2,"둘":2,"세":3,"셋":3,"네":4,"넷":4}
    found = re.findall(r"(\d+|하나|둘|셋|넷|[한두세네])\s*(?:개|건)",text)
    if len(found)>1 or re.search(r"(?:다섯|여섯|일곱|여덟|아홉|열|몇|여러)\s*(?:개|건)|전부|모두|[.~-]\s*\d+\s*개",text):
        return 0
    if not found:
        return 1
    return int(found[0]) if found[0].isdigit() else words[found[0]]


class Conversation:
    def __init__(self, model):
        self.model, self.history = model, []
        self.pending = False
        self.followup = ""

    def reset(self):
        self.history.clear()
        self.pending = False
        self.followup = ""

    def propose(self,text):
        text=text.strip()
        if text in ("취소","초기화","그만"):
            self.reset()
            return {"reply":"대기 중인 계획을 취소했습니다.","steps":[]}
        if not text or re.search(r"하지\s*마|보내지|취소|중단|금지|말고|빼고|제외|않",text):
            self.reset()
            return {"reply":"실행하지 않았습니다. 원하는 작업을 다시 말씀해 주세요.","steps":[]}
        if self.followup and re.fullmatch(r"(?:창고|작업대)?\s*(?:[12]번?|[AB]|왼쪽|오른쪽)(?:으로|로|에|이야|요)?[.!]?",text):
            text=self.followup+" "+text
        elif self.followup:
            self.reset()
        self.followup=""
        count=quantity(text)
        if not 1<=count<=4:
            return {"reply":"한 번에 1~4개까지 가능합니다. 수량을 하나로 지정해 주세요.","steps":[]}
        turn = {"role":"user","content":text}
        schema=deepcopy(SCHEMA)
        selection=any(w in text for w in ("남겨","남기","골라","치워","선별","만 두","고른","추려"))
        status=any(w in text for w in ("상태","현황","준비","조회"))
        if selection:
            if status:
                prefix=re.match(r"^(?:장비\s*)?(?:상태|현황)\s*(?:를\s*)?(?:확인|조회)(?:하고|한 뒤|한 후|해 주고)\s*",text)
                if not prefix:
                    return {"reply":"상태 조회를 먼저 할지 따로 알려주세요.","steps":[]}
                turn["content"]=text[prefix.end():]
            turn["content"]=re.sub(r"(?:\d+|[한두세네])\s*개만?", "만",turn["content"])
            turn["content"]=re.sub(r"창고\s*([12])번?",r"\1번 작업대",turn["content"])
            spec=schema["properties"]["steps"]
            spec["maxItems"]=1
            spec["items"]["properties"]["skill"]={"enum":["select"]}
            spec["items"]["properties"]["target"]={"enum":list(COLORS)}
            if not any(w in text for w in ("배송","옮겨","배달","보내","작업대","창고","가져","1번","2번","왼쪽","오른쪽","A","B")):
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
        if any(s["skill"]=="select" for s in steps) and len(steps)!=1:
            raise ValueError("unexpected_model_batch")
        if selection and status and steps:
            steps.insert(0,dict(skill="status",target="",destination=""))
            validate(plan)
        def mentions(words):
            return any(w in text for w in words)
        delivery = self.pending or mentions(("옮","배송","가져","배달","운반","보내","이동","놔","놓아"))
        destinations = {d for d,words in (("A",("왼쪽","왼편","1번","작업대 1","작업대1","창고 1","창고1","A")),
                                         ("B",("오른쪽","오른편","2번","작업대 2","작업대2","창고 2","창고2","B")))
                        if mentions(words)}
        moves=[s for s in steps if s["skill"]=="deliver"]
        if re.search(r"(?:창고|작업대)\s*(?![12](?!\d))\d+|(?:[03-9]|\d{2,})번",text) or len(destinations)>1 and selection:
            plan={"reply":"창고는 1번 또는 2번을 지정해 주세요.","steps":[]}
        elif any(s["skill"]=="select" for s in steps) or selection:
            colors={"red":("빨","붉","적색","red"),"blue":("파란","파랑","청색","파랗","blue"),
                    "green":("초록","녹색","green"),"yellow":("노랑","노란","황색","yellow")}
            specified=[c for c,words in colors.items() if mentions(words)]
            s=steps[-1] if steps else {}
            if count+int(status)>4:
                plan={"reply":"상태 조회가 포함되면 최대 3개까지 배송할 수 있습니다.","steps":[]}
            elif re.search(r"공(?=\s|을|만|$)|원형",text):
                plan={"reply":"컨베이어 선별은 블록만 지원합니다.","steps":[]}
            elif len(specified)==1 and delivery and not destinations:
                self.followup=text
                plan={"reply":"몇 번 창고로 배송할까요? 1번 또는 2번을 알려주세요.","steps":[]}
            elif count>1 and not destinations:
                plan={"reply":"끝단에는 한 개만 보관할 수 있습니다. 배송할 창고를 알려주세요.","steps":[]}
                self.followup=text
            elif (s.get("skill")!="select" or specified!=[s["target"]] or
                    destinations!=({s["destination"]} if s["destination"] else set()) or
                    [x["skill"] for x in steps] != (["status"] if status else [])+["select"]):
                plan={"reply":"남길 색상 하나와 배송 여부를 다시 알려주세요.","steps":[]}
            else:
                end={"A":"창고 1 배송","B":"창고 2 배송","":"끝단 보관"}[s["destination"]]
                plan["steps"].extend(s.copy() for _ in range(count-1))
                plan["reply"]=("상태 조회 → " if status else "")+f"{s['target']} 블록 {count}개 선별 → "+end
        elif count>1:
            plan={"reply":"여러 개 배송은 색상 선별과 창고를 함께 지정해 주세요.","steps":[]}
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
        self.pending=delivery and not destinations and not plan["steps"]
        turn["content"]=text
        self.history.extend([turn,{"role":"assistant","content":json.dumps(plan,ensure_ascii=False)}])
        return plan


def execute(plan,hub,ask=input,cancel=None):
    steps=validate(plan)
    for i,s in enumerate(steps,1):
        phases=SKILLS[s["skill"]]
        if s["skill"]=="select" and s["destination"]:
            phases=phases+[phase for phase,_ in BASIC[4:]]
        print(i,s["skill"],s["target"],s["destination"]," → ".join(phases))
    if any(s["skill"]!="status" for s in steps) and ask("모의 실행은 '승인' 입력 > ").strip()!="승인":
        return []
    results=[]
    for s in steps:
        if cancel and cancel.is_set():
            break
        if s["skill"]=="status":
            results.append(hub.table())
            continue
        limit=time.monotonic()+8
        while True:
            info=hub.table()
            if cancel and cancel.is_set():
                return results
            if info["fsm"]["phase"] not in ("IDLE","COMPLETE"):
                raise ValueError("controller_not_idle")
            if all(r["state"] in ("ready","idle") and r.get("connection")=="online" for r in info["message"]):
                break
            if time.monotonic() > limit:
                raise TimeoutError("devices_not_ready")
            time.sleep(.1)
        args={"mode":"basic"} if s["skill"]=="sort" else dict(mode="advanced",
            approved=True,target=s["target"],destination=s["destination"])
        if s["skill"]=="select":
            args=dict(mode="select",approved=True,color=s["target"],destination=s["destination"] or None)
        if cancel and cancel.is_set():
            return results
        current=hub.request(op="start",**args)["fsm"]
        job=current["job_id"]
        limit=time.monotonic()+310
        while current["phase"] not in ("FAULT","COMPLETE"):
            if cancel and cancel.is_set():
                current=hub.request(op="abort",job_id=job)["fsm"]
                break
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
            chat.reset()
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
