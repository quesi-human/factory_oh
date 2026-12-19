import base64
import json
import re
import shlex
import subprocess
from pathlib import Path

from agent import validate

COLORS = {"red":"빨간색","blue":"파란색","green":"초록색","yellow":"노란색"}
STATIONS = {"A":"창고 1 (A)","B":"창고 2 (B)"}
LIMIT = 16384

BRIDGE = """
import base64, contextlib, json, sys, tempfile
from pathlib import Path
from agent_main import RobotAgent
data = json.load(sys.stdin)
with contextlib.redirect_stdout(sys.stderr), tempfile.TemporaryDirectory() as folder:
    image = Path("test.jpg")
    if "jpeg" in data:
        image = Path(folder)/"frame.jpg"
        image.write_bytes(base64.b64decode(data["jpeg"],validate=True))
    plan = RobotAgent(str(image)).process(data["command"])
print(json.dumps(plan, allow_nan=False))
"""
REMOTE = ('cd "$HOME/ssafy_ws/vlm_ws" && PYTHONPATH=agent PYTHONUTF8=1 '
          '"$HOME/venvs/jetson_ai/bin/python" -B -c '+shlex.quote(BRIDGE))


def unique(pairs):
    result = {}
    for key,value in pairs:
        if key in result:
            raise ValueError("중복된 JSON 필드")
        result[key] = value
    return result


def decode(raw):
    if not raw or len(raw)>LIMIT:
        raise ValueError("계획 크기 오류")
    return json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique)


def from_file(path):
    with Path(path).open("rb") as stream:
        return decode(stream.read(LIMIT+1))


def request(host,command,jpeg=None):
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*@[a-zA-Z0-9][a-zA-Z0-9.-]*",host):
        raise ValueError("SSH 주소는 계정@호스트 형식으로 입력하세요.")
    if not command.strip() or len(command)>500:
        raise ValueError("명령은 1~500자로 입력하세요.")
    payload={"command":command}
    if jpeg is not None:
        if not (jpeg.startswith(b"\xff\xd8") and jpeg.endswith(b"\xff\xd9") and len(jpeg)<=2097152):
            raise ValueError("invalid JPEG or size above 2 MiB")
        payload["jpeg"]=base64.b64encode(jpeg).decode("ascii")
    proc = subprocess.run(["ssh","-T","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes",
                           "-o","ConnectTimeout=8",host,REMOTE],
                          input=json.dumps(payload).encode(),capture_output=True,
                          timeout=270,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if proc.returncode:
        if proc.returncode==255:
            raise ConnectionError("SSH 주소, 호스트 키 등록 및 키 인증을 확인하세요.")
        raise RuntimeError("Jetson의 vlm_ws, jetson_ai, test.jpg, llama-server를 확인하세요.")
    return decode(proc.stdout)


def fields(obj,*keys):
    if type(obj) is not dict or set(obj)!=set(keys):
        raise ValueError("팀원 계획 형식 불일치")


def color_name(color):
    if not isinstance(color,str) or color not in COLORS:
        raise ValueError("지원하지 않는 색상")
    return COLORS[color]


def dispatch(plan):
    if not isinstance(plan,dict) or plan.get("status")!="ready":
        raise ValueError("VLM이 실행 가능한 계획을 반환하지 않았습니다.")
    intent = plan.get("intent")
    if intent=="query":
        fields(plan,"status","intent","requires_approval","answer","steps")
        fields(plan["answer"],"color")
        if plan["requires_approval"] is not False or plan["steps"]!=[]:
            raise ValueError("조회에 실행 단계가 포함됐습니다.")
        return dict(reply="VLM 판별  ·  "+color_name(plan["answer"]["color"]),steps=[])
    fields(plan,"status","intent","requires_approval","steps")
    if intent!="deliver" or plan["requires_approval"] is not True:
        raise ValueError("승인 대상인 단일 블록 배송만 지원합니다.")
    steps = plan["steps"]
    if not isinstance(steps,list) or len(steps)!=3:
        raise ValueError("배송은 집기, 이동, 놓기 3단계가 필요합니다.")
    tools = [("pick_object",["color"]),("navigate",["destination"]),("place_object",[])]
    for index,(item,(tool,keys)) in enumerate(zip(steps,tools),1):
        fields(item,"step","tool","arguments")
        if type(item["step"]) is not int or item["step"]!=index or item["tool"]!=tool:
            raise ValueError("도구 또는 실행 순서 오류")
        fields(item["arguments"],*keys)
    color = steps[0]["arguments"]["color"]
    label = color_name(color)
    dest = steps[1]["arguments"]["destination"]
    if not isinstance(dest,str) or dest not in STATIONS:
        raise ValueError("모의 배송은 A와 B만 지원합니다.")
    result = dict(reply=f"모의 {label} 블록 1개 선별·집기 → {STATIONS[dest]} → 놓기 → 복귀",
                  steps=[dict(skill="select",target=color,destination=dest)])
    validate(result)
    return result
