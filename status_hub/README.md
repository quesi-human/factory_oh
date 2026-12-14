# 라즈베리 파이 장비 상태 서버

**[팀 통신 규약과 실행 예제](PROTOCOL.md)** · [모의 배치 설정](layout.json)

서버와 기본 데모는 표준 라이브러리만 사용한다. OpenCV 모의 통합은
`python -m pip install -r requirements-vision.txt` 후 `python trial.py`로 실행한다.

Python 3.9 이상, 외부 패키지 없음. status_hub 폴더에서 실행한다.
기본 모드는 상태 공유 전용이다. 선택적으로 아래 FSM 모드를 사용할 수 있다. 네 장비의 제어 프로그램이
각각 TCP 클라이언트 역할을 한다. USB나 GPIO 장비는 연결된 제어 컴퓨터에서
해당 장비용 클라이언트를 실행한다.

## 공정 FSM 모의 시험

PPT 5~8쪽과 10쪽을 기준으로 한다. `python3 demo_fsm.py`는 임시 로컬 TCP 서버와
가상 장비 5개를 생성해 기본 공정과 승인된 도전 공정을 순서대로 시연하고 종료한다.
자동 검증은 `python3 -m unittest -v`로 실행한다.

별도 실행 시 `python3 server.py --fsm`으로 서버를 열고 다른 터미널에서
`python3 client.py 127.0.0.1 --json`으로 조회한다. 기존 message 배열에 jetson 행이
추가되고 최상위 fsm에 phase, device, job_id, step_id, context, reason이 담긴다.
기존 demo.py는 상태 공유만 시험하며 FSM을 시작하지 않는다.

| 단계 | 담당 | 성공 외 추가 완료 조건 |
|---|---|---|
| FEED | dobot | 투입 완료 |
| TO_CAMERA | conveyor | 촬영 위치 센서 arrived=true |
| CLASSIFY | jetson | confirmed=true 및 color가 red 또는 blue |
| SORT | conveyor | 분기 후 인계 위치 센서 arrived=true |
| DOCK | turtlebot3 | 인계 위치 arrived=true, stationary=true |
| PICK | so101 | holding=true로 파지 확인 |
| DELIVER | turtlebot3 | 배송 위치 arrived=true, stationary=true |
| PLACE | so101 | released=true로 놓기 확인 |
| RETURN | turtlebot3 | 출발점 arrived=true, stationary=true |

### 장비 프로그램 연동

1. 다섯 클라이언트가 각각 연결을 유지하고 idle 또는 ready를 보고한다. 전체 공정 중
   대기 중인 장비도 2초마다 상태를 갱신한다. 조회만 해서는 갱신되지 않는다.
2. 운영 클라이언트가 `hub.request(op="start", mode="basic")`을 호출한다.
3. 각 장비가 `step = hub.table()["fsm"]`을 조회한다. 자기 device와 일치하는 새 step_id만
   한 번 처리한다. 로봇팔 클라이언트는 TurtleBot에서 실행하는 SO-101 어댑터를 가정한다.
4. 같은 연결에서 `hub.report(step["device"], "busy", step["job_id"])`를 보고한다.
   성공을 확인한 뒤 `hub.finish(step, success=True, arrived=True)`처럼 위 표에 맞는 필드를
   전달한다. 실패하면 success=False 또는 error를 보고한다. 단순 done 보고는 전이시키지 않는다.
   finish 응답의 phase를 확인한다. 요청 처리 성공과 공정 성공은 별개다.
5. 복귀 후 COMPLETE가 된다. 재시작 전 각 장비는 준비 상태를 다시 보고한다.

2차는 같은 서버에서 기본 공정이 완료된 뒤 외부 작업자 승인 화면에서 확인한 계획으로만
`hub.request(op="start", mode="advanced", approved=True, target="box-1", destination="B")`를
보낸다. DOCK → REDETECT → PICK → DELIVER → PLACE → RETURN 순서다. Jetson의 REDETECT 결과에
success=True, detected=True, 동일 target, 좌표계 frame, 유한한 숫자 3개의 xyz가 필요하다.
승인 여부는 송신자가 제공한다. 사용자 인증이나 영상 분석, 실제 좌표 보정, 주행 제어는 포함하지 않는다.

### 실패와 복구

보고 만료(6초), 연결 종료, error/stopped, 단계 제한(30초), 판정·위치 미확정 시 FAULT로
다음 단계 발행을 차단한다. `hub.request(op="abort", job_id=job)`으로도 중단할 수 있다.
물리적 정지 기능은 장비 제어기가 담당한다. 장비 정지와 원인 해소를 확인한 뒤
`hub.request(op="reset", job_id=job)`으로 초기화한다. job은 해당 작업 ID이다.
초기화·재시작 후에는 1차부터 재검증한다. 적색 A, 청색 B와 30초는 모의 시험값이다.
실기 적용 전 fsm.py의 ROUTES, Process의 timeout과 장비별 판정 기준을 확인한다.

## PC 또는 Pi에서 상태 공유 모의 시험

서로 다른 터미널에서 순서대로 실행한다. Windows에서는 python3 대신 python을 사용할 수 있다.

1. `python3 server.py` (기본값 127.0.0.1, TCP 8765)
2. `python3 demo.py` (네 가상 장비가 2초마다 상태를 등록하고 다른 장비를 조회)
3. `python3 client.py 127.0.0.1` 또는 `python3 client.py 127.0.0.1 so101`

두 번째 터미널에서 Ctrl+C 후 다시 조회하면 네 장비가 offline으로 바뀐다.
자동 테스트는 `python3 -m unittest -v`로 실행한다. 실장비 서버에서 demo.py를 실행하지 않는다.

## Pi에 배포

status_hub 폴더를 Pi로 복사한다. Pi에서 `hostname -I`로 장비망 주소를 확인하고
아래 예시 IP를 실제 주소로 바꾼다. 인증과 암호화가 없으므로 신뢰하는 전용망에서만
사용하고 외부에 포트를 공개하지 않는다.

```sh
cd ~/status_hub
python3 server.py --host 192.168.0.20 --port 8765
```

다른 장비에서 `python3 client.py 192.168.0.20`으로 연결을 확인한다.
서버는 포그라운드에서 실행된다. 재시작하면 모든 상태가 초기화된다.

## 장비 제어 프로그램에 연결

client.py를 제어 프로그램과 같은 폴더에 둔다. 장비마다 연결 하나를 유지하며
상태가 바뀔 때와 최소 2초마다 실제 상태를 다시 보고한다. 아래는 한 연결의 예다.

```python
from client import Client

with Client("192.168.0.20") as hub:
    hub.report("dobot", "ready", "job-001")
    belt = hub.get("conveyor")["conveyor"]
    print(belt["connection"], belt["last_report"])
    print(hub.get())  # 전체 조회
```

예시가 끝나면 연결이 닫힌다. 실제 프로그램은 with 안에서 보고와 조회를 반복한다.
통신 실패 시 기존 연결을 닫고 다시 연결해 현재 상태를 재등록한다.
동일 연결에서 여러 스레드가 동시에 요청하지 않는다.

## 통신 규격

### 표 조회

`python3 client.py 127.0.0.1`은 전체 표를 출력한다. IP 뒤에 `dobot conveyor`처럼
장비 ID를 나열하면 해당 행만 표시한다. `--json`을 붙이면 서버 응답 원문을 들여쓰기해 출력한다.
Python에서는 `hub.table()["message"]`로 전체 행을 받는다. 기존 `hub.get()`은 그대로 사용 가능하다.

```json
{"op":"table","request_id":"t1","message":[]}
{"op":"table","request_id":"t2","message":["dobot"]}
```

빈 배열은 전체 장비를 뜻한다. 다음은 두 번째 요청의 응답 예시다.

```json
{"ok":true,"request_id":"t2","message":[{"device":"dobot","connection":"online","state":"busy","job_id":"job-001","age_ms":125}]}
```

age_ms는 마지막 보고 이후 경과한 밀리초다. stale 또는 offline이면 state와 job_id는 null로 표시한다.
이전 보고 내용은 get으로 확인한다.

### 상태 보고와 기존 조회

UTF-8 JSON 한 줄에 요청 하나, 끝에 LF(\\n). 요청 본문은 최대 4096바이트.
request_id는 요청마다 지정하고 job_id는 같은 공정에서 공유한다. 두 ID는 1~64자 문자열.
job_id 생략 시 null이다. 아래는 한 연결에서 보내는 세 가지 요청이다.

```json
{"op":"report","request_id":"r1","device":"dobot","state":"done","job_id":"job-001"}
{"op":"get","request_id":"r2","device":"dobot"}
{"op":"get","request_id":"r3"}
```

단일 조회 응답 예시

```json
{"ok":true,"request_id":"r2","devices":{"dobot":{"connection":"online","age_ms":28,"last_report":{"state":"done","job_id":"job-001"}}}}
```

- 장비 ID는 so101, dobot, conveyor, turtlebot3이다.
- 상태는 idle(대기), ready(준비), busy(작업 중), holding(SO-101 파지 유지), done(완료), error(오류), stopped(정지)이다.
- 최초 보고가 장비 등록이다. 하나의 연결은 한 장비만 보고할 수 있다. 다른 연결에서 같은 장비로 보고하면 device_in_use 오류가 반환된다. 기존 연결이 끊기거나 stale이면 인계 가능하다.
- 조회는 보고 시각을 갱신하지 않는다. 마지막 보고 후 6초 이상이면 stale, 연결 종료 또는 미등록이면 offline이다. 60초간 요청이 없으면 연결을 닫는다.
- last_report는 과거 값일 수 있다. online이고 현재 job_id가 일치할 때만 해당 작업의 상태로 사용한다. 미등록 시 last_report와 age_ms는 null이다.
- 오류 응답 예시는 `{"ok":false,"request_id":"r4","error":"invalid_device"}`이다. 요청을 해석할 수 없으면 request_id는 null이다.
