# 라즈베리 파이 장비 상태 서버

Python 3.9 이상, 외부 패키지 없음. status_hub 폴더에서 실행한다.
상태 공유 전용이며 장비 동작 명령은 보내지 않는다. 네 장비의 제어 프로그램이
각각 TCP 클라이언트 역할을 한다. USB나 GPIO 장비는 연결된 제어 컴퓨터에서
해당 장비용 클라이언트를 실행한다.

## PC 또는 Pi에서 모의 시험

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
- 상태는 idle(대기), ready(준비), busy(작업 중), done(완료), error(오류), stopped(정지)이다.
- 최초 보고가 장비 등록이다. 하나의 연결은 한 장비만 보고할 수 있다. 다른 연결에서 같은 장비로 보고하면 device_in_use 오류가 반환된다. 기존 연결이 끊기거나 stale이면 인계 가능하다.
- 조회는 보고 시각을 갱신하지 않는다. 마지막 보고 후 6초 이상이면 stale, 연결 종료 또는 미등록이면 offline이다. 60초간 요청이 없으면 연결을 닫는다.
- last_report는 과거 값일 수 있다. online이고 현재 job_id가 일치할 때만 해당 작업의 상태로 사용한다. 미등록 시 last_report와 age_ms는 null이다.
- 오류 응답 예시는 `{"ok":false,"request_id":"r4","error":"invalid_device"}`이다. 요청을 해석할 수 없으면 request_id는 null이다.
