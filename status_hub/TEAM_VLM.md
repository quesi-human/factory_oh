# 팀원 VLM과 Windows 모의 공정 연결

[팀원 에이전트](https://github.com/tuplet42/factory_oh-agent_vlm_part)의 RobotAgent.process() 반환값을 사용한다. 팀원 저장소와 Jetson 서버 설정은 변경하지 않는다. 기존 Start_AI_Drive.cmd는 로컬 Ollama 모드로 유지한다.

## PC 단독 시험

1. Start_Team_VLM.cmd를 실행한다. Python과 OpenCV 준비 방법은 [Windows 모의 시험](AI_DRIVE.md)을 참고한다. 이 모드는 Ollama가 필요 없다.
2. **예시 계획**을 누르거나 **계획 JSON 열기**로 team_delivery.json을 선택한다. 입력창의 문장을 해석하는 대신 파일에 저장된 계획을 읽는다.
3. 색상, 수량, 창고와 복귀 여부를 확인하고 **계획 승인 및 실행**을 누른다. 승인 전에는 장비 세션이 열리지 않는다.
4. 기본 예시는 파란 블록 하나를 배출하고 빨간 블록 하나를 A로 배송한다. 복귀 포함 모의 거리 4.60 m다. 취소 / 초기화로 후속 작업을 중단한다.

## Jetson에서 계획 받기

팀원 환경의 ~/ssafy_ws/vlm_ws 아래에 agent/agent_main.py와 test.jpg가 있어야 한다. ~/venvs/jetson_ai/bin/python을 사용한다. Jetson에서 다음 명령으로 팀원의 모델 서버를 실행해 둔다.

```bash
cd ~/ssafy_ws/vlm_ws
bash run_server.sh
```

Windows에서 Jetson 호스트 키를 확인해 등록하고 키 인증이 설정된 계정을 사용한다. 예시 주소는 실제 호스트 또는 IP로 바꾼다.

```powershell
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes cjw@cjw-desktop hostname
```

상단 SSH 칸에 계정@호스트를 입력하고 “빨간색 블록을 A 구역으로 옮겨줘”처럼 한 물체에 대해 요청한다. **Jetson에 계획 요청**을 누르면 SSH 표준 입력으로 명령 JSON을 전달한다. Jetson에서 팀원 코드가 test.jpg를 사용해 추론한다. 모델 서버는 127.0.0.1:8080으로 유지한다. SSH 제한 시간은 270초다. 실패 시 예시나 다른 모델로 자동 전환하지 않는다.

## 실행 범위

- query는 색상을 표시하고 실행 단계를 만들지 않는다.
- deliver는 ready 상태, requires_approval=true, 1~3번 순서의 pick_object → navigate → place_object만 허용한다. red, blue, green, yellow와 A, B를 지원한다. 승인값은 Windows 사용자가 직접 결정한다.
- 단독 pick, move, return_home과 P1, HOME 배송은 현재 모의 공정에 대응하는 독립 작업이 없어 거부한다. 미등록 도구와 추가 인자도 거부한다.
- 팀원 계획은 단일 물체 기준이다. 수량 반복은 로컬 모드에서만 지원한다. Jetson의 이미지 속 물체와 Windows 합성 장면의 블록은 색상으로 연결한다. 동일 물체의 실제 위치를 추적하지 않는다.
- 모의 실행기는 기존 select 공정을 사용하므로 집기 전 선별과 놓기 후 복귀를 추가해 승인 화면에 표시한다. 로봇팔·모터·ROS 명령은 전송하지 않는다.

## 검증 기록

팀원 Python 코드의 모델 호출에 고정 응답을 주고 실제 의도 검증, 색상 검증, 계획 생성을 실행했다. 반환 계획을 Windows 승인 창에 전달해 가상 TCP 공정의 A 왕복을 확인했다. 실기 SSH와 Jetson 추론은 별도 시험이 필요하다.

```powershell
python -m unittest test_team_dispatch test_drive_link -v
```
