"""Restricted Korean instruction grammar for the simulation."""
import argparse
import re
from client import Client


def parse(text):
    match = re.fullmatch(
        r"(빨간|빨간색|빨강|파란|파란색|파랑)\s*(블록|공)(?:을|를)?\s*"
        r"(?:집어서?\s*)?(?:작업대\s*)?([AB12])(?:번)?(?:으로|로|에)\s*"
        r"(?:옮겨|배송해|가져다줘|놓아줘|옮겨줘)[.!]?", text.strip())
    if not match:
        raise ValueError("예시 명령처럼 대상 하나와 배송지 하나를 지정하세요.")
    color, shape, station = match.groups()
    target = ("red" if color.startswith("빨") else "blue") + ("-block" if shape == "블록" else "-circle")
    return dict(mode="advanced", target=target, destination="A" if station in "A1" else "B")


def approve(client, text, ask=input):
    plan = parse(text)
    print(plan["target"], "→", plan["destination"], " | 정차 → 재검출 → 집기 → 배송 → 놓기 → 복귀")
    if ask("실행하려면 '승인'을 입력하세요. ").strip() != "승인":
        return None
    return client.request(op="start", approved=True, **plan)["fsm"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", help="basic 또는 '파란 공을 작업대 2로 옮겨'")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with Client("127.0.0.1", args.port) as hub:
        if args.command == "basic":
            print(hub.request(op="start", mode="basic")["fsm"])
        else:
            print(approve(hub, args.command) or "취소됨")
