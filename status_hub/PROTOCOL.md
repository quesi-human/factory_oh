# 장비 통신 규약 · 2026-12-19

## 현장 프로필과 제품 이력

아래 기본 서버 예시와 달리 field.py는 factory-field-2 핸드셰이크, 동일 묶음 키와 프로필을 요구한다. start는 table에서 받은 최신 ticket과 목적지 A 또는 B가 있는 승인된 select만 받는다. 모든 장비가 1.5초 안에 ready를 보고해야 한다. DOCK과 RETURN은 station="HOME", DELIVER는 승인된 목적지와 같은 station이 필수다. 불일치나 누락은 station_mismatch로 정지한다.

select에서 FEED 확인 시 fsm.context.object_id에 작업 ID와 3자리 투입 순번을 하이픈으로 이어 부여한다. 다음 투입 전에는 활성 ID가 없을 수 있다. table 응답의 선택 필드 objects는 현재 작업의 투입 순서별 목록이다. 각 항목에는 object_id, color(판정 전 null), state가 있다. 상태는 fed → at_end → classified → ejected 또는 retained → holding → at_destination → placed로 바뀐다. 배송 없는 모의 작업에서 직접 치우면 removed, 미완료 물체에 오류가 나면 check_required다. placed는 놓기 보고가 수락됐다는 뜻이다. 복귀 완료는 별도로 COMPLETE를 확인한다.

다음 작업 시작, reset, 서버 재시작 시 이전 목록은 사라진다. 작업 단위 메모리 기록이며 물리적 신원이나 동시 투입 대기열을 보장하지 않는다. 위치가 불명확할 때는 재투입 전에 실물을 대조한다.

## 끝단 색상 선별

[탑 카메라 보정, GPIO 서보 연결 및 PC 모의 시험](END_SORTER.md)

한 번에 블록 한 개를 저속으로 보낸다. 끝단 도착과 벨트 정지가 확인된 뒤 판정한다. 선별 기준은 요청 색상이며 목적지와 독립적이다. 기존 basic은 이전 시연과의 호환용이다.

```json
{"op":"start","request_id":"s1","mode":"select","color":"blue","approved":true,"max_blocks":10}
```

| 단계 | 담당 | success=true와 함께 필요한 result |
|---|---|---|
| FEED | dobot | fed=true |
| TO_END | conveyor | arrived=true, belt_stopped=true |
| CLASSIFY | jetson | confirmed=true, color는 red, blue, green, yellow 중 하나 |
| EJECT | conveyor | cleared=true, motor_home=true |
| KEEP | conveyor | retained=true, belt_stopped=true |

다른 색은 EJECT에서 밀어낸 후 끝단이 비고 모터가 원위치에 돌아왔을 때만 다시 FEED로 간다. 미확정 색상은 배출하지 않고 FAULT 처리한다. 최대 검사 개수는 기본 10개, 설정 범위 1~50개다. 마지막 블록까지 불일치하면 target_not_found로 중단한다.

일치하면 모터를 작동하지 않는다. destination을 생략하면 KEEP 후 한 개를 남기고 완료한다. 다음 투입 전 컨베이어 연결에서 실제 빈 상태 확인 후 아래와 같이 보고한다. J는 해당 작업 ID로 대체한다. 모의 단독 시험은 매번 독립 서버에서 실행한다.

```json
{"op":"clear_end","request_id":"s2","job_id":"J","empty":true}
```

destination에 A 또는 B가 있으면 KEEP 후 DOCK부터 배송을 계속한다. 실측 전 모터 구동 시간과 벨트 속도 수치는 지정하지 않는다. 색상 범위와 정지·원점 신호는 모의 시험값이다.

서버는 장비의 최근 상태와 한 번에 한 작업의 진행 단계를 관리한다. 장비가 서버를 조회하고 자기 단계만 실행한다. v1.1에서는 기존 PICK·PLACE 클라이언트도 holding·released를 추가해야 한다. 기존 조회 형식은 유지한다.

## 1. PC에서 먼저 확인하기

status_hub에서 Python 3.9 이상으로 실행한다. 새 가상환경을 권장한다.

```sh
python -m pip install -r requirements-vision.txt
python -m unittest -v
python trial.py --sample red
python trial.py --sample blue
python trial.py --sample mixed
```

trial.py는 별도 임시 포트에서 가상 장비 5대와 서버를 실행한다. 빨강은 A, 파랑은 B에서 기본·도전 공정이 COMPLETE가 된다. mixed와 empty는 CLASSIFY에서 FAULT가 되고 종료 코드 1을 반환한다. 도전 공정 승인은 이 격리 시험 안에서만 자동 입력한다.

개별 실행 시 아래 첫 6줄은 각각 다른 터미널에서 계속 켜 둔다. 모의 장비는 같은 PC의 시험 전용 서버에서만 사용한다.

```sh
python server.py --fsm
python mock_device.py dobot
python mock_device.py conveyor
python mock_device.py jetson --sample blue
python mock_device.py turtlebot3
python mock_device.py so101
```

추가 터미널에서 순서대로 실행한다. 기본 공정이 끝나고 모두 ready로 돌아온 뒤 마지막 명령을 실행한다. 화면에서 계획을 확인하고 승인이라고 입력해야 전송된다.

```sh
python client.py 127.0.0.1
python plan.py basic
python client.py 127.0.0.1 --json
python plan.py "파란 공을 작업대 2로 옮겨"
```

## 2. 공통 규칙

- TCP 8765, UTF-8 JSON 객체 하나마다 LF 한 개. 요청 본문 최대 4096바이트. 한 번의 recv가 메시지 하나라는 보장이 없으므로 LF까지 버퍼링한다.
- 서버 기본 주소는 127.0.0.1이다. Pi에서는 전용망 IP를 지정해 `python3 server.py --fsm --host <Pi의 IP>`로 실행한다. 인증·암호화·권한 분리가 없어 인터넷에 노출하지 않는다.
- 제어기별 TCP 연결 하나를 유지한다. 한 연결은 한 장비만 등록하며 같은 장비의 동시 등록을 거절한다. 첫 report가 등록이다. 소켓 한 개에는 한 번에 하나의 요청만 보낸다.
- request_id는 매 요청마다 새로 생성하는 1~64자 문자열이다. 응답에서 같은 ID와 ok를 확인한다. job_id는 서버가 start 때 발급하고 step_id는 단계마다 새로 발급한다. 둘을 임의로 만들지 않는다.
- 상태가 바뀔 때와 2초마다 report한다. 긴 동작 중에도 통신 루프를 유지한다. 마지막 보고 후 6초 이상이면 stale, 연결 종료 시 offline이다. 조회는 보고 시각을 갱신하지 않는다. 60초 동안 요청이 없으면 연결을 닫는다.
- 모터와 센서는 각 제어기가 담당한다. 서버의 FAULT는 후속 공정 발행을 막는다. 장비 정지나 파지 유지 자체를 보장하지 않는다.

## 3. 요청 목록

모든 요청에 op와 request_id가 필요하다. 모든 정상 응답은 ok=true와 request_id를 포함하며 FSM 모드에서는 fsm도 포함한다.

| op | 추가 요청 필드 | 응답과 조건 |
|---|---|---|
| report | device, state, 작업 중 job_id | devices에 해당 장비의 마지막 보고 |
| get | device 생략 가능 | devices에 단일 또는 전체 상태와 직전 보고 |
| table | message에 장비 ID 배열, 전체는 [] | message에 행 배열, FSM 모드에서 jetson 포함 |
| status | 없음 | fsm만 조회 |
| start | mode=basic 또는 advanced | 전 장비 online 및 idle/ready일 때만 시작 |
| finish | device, job_id, step_id, result | 해당 장비의 busy 보고와 일치해야 전이 |
| abort | job_id | 진행 중인 작업을 FAULT로 전환 |
| reset | job_id | FAULT 해제, IDLE로 복귀. 1차부터 재검증 |

table의 각 행은 device, connection, state, job_id, age_ms로 구성된다. connection이 online이 아니면 state와 job_id는 null이다. fsm은 phase, device, job_id, step_id, context, reason을 갖는다. context에서 목적지 destination과 색상 color 등을 읽는다.

## 4. 담당 장비와 완료 조건

각 담당자는 fsm.device가 자신이고 새 step_id인지 확인한 뒤 busy를 보고한다. 동일 단계의 물리 동작은 한 번만 실행한다. 모든 성공 result에 success=true가 필요하다.

| 순서 | 단계 | device | 추가 성공 필드와 의미 |
|---|---|---|---|
| 1 | FEED | dobot | 투입 완료 시 성공 |
| 2 | TO_CAMERA | conveyor | arrived=true, 촬영 센서 도착 |
| 3 | CLASSIFY | jetson | confirmed=true, color=red 또는 blue |
| 4 | SORT | conveyor | arrived=true, 지정 인계부 도착 |
| 5 | DOCK | turtlebot3 | arrived=true, stationary=true |
| 6 | PICK | so101 | holding=true, 파지 확인 |
| 7 | DELIVER | turtlebot3 | arrived=true, stationary=true, 배송지 정차 |
| 8 | PLACE | so101 | released=true, 물체 놓기 확인 |
| 9 | RETURN | turtlebot3 | arrived=true, stationary=true, 원점 복귀 |

PICK 성공 직후 서버가 so101을 holding으로 기록한다. 배송 중에는 SO-101이 같은 job_id로 holding을 계속 보고한다. PLACE 전까지 임의로 그리퍼를 열지 않는다. 물체를 놓치면 즉시 error를 보고한다. PLACE가 배정되면 busy로 전환하고 놓기 완료 후 finish한다. done 보고만으로는 다음 단계가 열리지 않는다.

## 5. 메시지 예시

아래 ID는 설명용이다. 실제로는 status 응답에서 받은 값을 쓴다. 각 줄은 해당 시점의 별도 요청이다.

```json
{"op":"table","request_id":"1","message":[]}
{"op":"report","request_id":"2","device":"so101","state":"ready"}
{"op":"start","request_id":"3","mode":"basic"}
{"op":"status","request_id":"4"}
{"op":"report","request_id":"5","device":"so101","state":"busy","job_id":"J"}
{"op":"finish","request_id":"6","device":"so101","job_id":"J","step_id":"P","result":{"success":true,"holding":true}}
{"op":"report","request_id":"7","device":"so101","state":"holding","job_id":"J"}
```

오류 예시

```json
{"ok":false,"request_id":"6","error":"unexpected_completion"}
```

ok=true는 요청이 처리됐다는 뜻이다. 동작 실패 시에도 fsm.phase가 FAULT일 수 있으므로 reason을 확인한다. 장비 오등록은 not_device_owner, busy 누락은 busy_report_required, 이전 단계 응답은 unexpected_completion이다. 응답 유실 시 다시 조회하고 동작을 무조건 반복하지 않는다. 작업 중 연결 단절, 보고 만료, error/stopped, 30초 초과, 파지 상실은 FAULT로 처리한다. 원인 해소와 현장 확인 후 reset한다.

## 6. 도전 공정과 영상 검증

같은 서버에서 기본 공정이 완료된 뒤 외부 승인 결과를 보낸다. 서버는 승인 값 자체만 검사하므로 승인자 인증은 별도다.

```json
{"op":"start","request_id":"8","mode":"advanced","approved":true,"target":"blue-circle","destination":"B"}
```

DOCK → REDETECT → PICK → DELIVER → PLACE → RETURN 순이다. REDETECT는 jetson이 success, detected, 동일 target, 좌표계 frame, 숫자 세 개의 xyz를 반환한다. 실기 좌표계·단위·보정은 아직 미확정이다. mock_only 좌표는 통신 시험용 상수이며 실제 장비에 전달하면 안 된다.

- `python vision.py`로 합성 예제를 실행한다. `python vision.py sample.mp4 --roi 0 0 320 240`은 영상의 지정 영역을 프레임별로 분류한다. PNG/JPEG도 지원한다.
- `python mock_device.py jetson --fixed fixed.png --top top.png`로 두 시점의 정지 영상을 넣을 수 있다. 색상·모양 후보가 각 시점에 하나씩 있을 때만 일치로 본다. center_px는 픽셀 중심이며 로봇 좌표가 아니다. coverage는 관심 영역 대비 검출 면적 비율이다.
- HSV 임계값과 원형도는 합성 시험용이다. 실제 조명과 고정 카메라 샘플로 재조정한다. 현재 한국어 파서는 빨강·파랑, 공·블록과 A·B 한 곳을 지정하는 문장만 처리한다. 모호하거나 여러 배송을 요구하는 문장은 실행하지 않는다.
