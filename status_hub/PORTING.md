# Factory OH · 장비 이식

처음에는 **bench**로 통신부터 확인한다. field는 현장 보정 후 사용하는 별도 묶음이다. bench와 field의 키가 다르며 각 묶음의 site.json에는 비공개 공유 키가 있다. 같은 묶음의 ZIP만 함께 쓰고 키와 ZIP은 공개 저장소에 올리지 않는다. 통신은 평문이며 키가 장비별 권한을 분리하지 않는다. 격리한 실습망에서만 사용하고 인터넷에 포트를 노출하지 않는다.

## 묶음 생성

Windows에서는 status_hub의 Make_Port_Kit.cmd를 더블클릭해 Pi LAN IP를 한 번 입력하면 된다. .local_model/Port_날짜_시각 아래에 01_bench와 02_field가 각각 만들어진다. 01_bench는 통신 시험용 경량 패키지다. 모델은 02_field의 jetson.zip에만 들어 있다. 현장 IP를 아직 모르면 127.0.0.1로 만든 로컬 세트에서 시작한다.

현재 제공한 ZIP은 한 PC에서 점검할 수 있도록 127.0.0.1로 설정했다. 여러 장비에서는 아래 예시 IP를 실제 Pi의 고정 LAN IPv4로 바꿔, 원본 프로젝트의 status_hub에서 새 폴더를 지정한다. 기존 ZIP의 site.json에서 pi 항목만 모두 동일하게 수정해도 된다. profile은 수동 변경하지 않는다.

```powershell
python build_kit.py --pi 192.168.0.20 --out ../.local_model/bench_lan
python build_kit.py --pi 192.168.0.20 --profile field --out ../.local_model/field_lan
```

전체 묶음은 .local_model/SO101_Orin_Super_FP16.zip 원본을 검사하고 두 모델을 jetson.zip에 포함한다. Git 복제본에 모델이 없으면 --code-only를 추가한다. 이때 벤치 통신은 가능하고 Jetson 추론을 위해서는 원본 ZIP 안의 status_hub/jetson_orin/models 폴더를 jetson_orin/models로 복사한다. 생성된 SHA256SUMS와 전달 후 SHA-256을 대조한다. 재생성할 때 새 키가 발급된다. 보정한 파일은 별도 백업하고 새 폴더에 복사한다.

## 현장 빠른 점검

Make_Port_Kit.cmd는 ZIP을 임시 폴더에 풀고 같은 PC에서 Pi 재시작, 모의 선별 배송, 배송 중 중단을 시험한다. ZIP TCP 1 COMPLETE와 ZIP abort OK 뒤에 출력되는 폴더를 사용한다. 이 시험은 장비 간 LAN 연결을 확인하지 않는다. 통신 버전 factory-field-2부터 구버전과 혼용할 수 없다. 다섯 ZIP을 함께 교체한다.

1. 각 ZIP을 별도 폴더에 풀고 그 안에서 `python setup_device.py`를 실행한다. Linux의 기본 명령은 `python3`이다. 127.0.0.1이면 같은 PC에서만 접속할 수 있다.
2. Pi에서 `python field.py server`를 실행한 뒤 각 폴더에서 `python setup_device.py --link`로 접속과 키, 현재 FSM, 장비 등록 상태를 확인한다. 연결 성공 후에도 run 전에는 offline이 정상이다. 먼저 bench에서 아래 순서대로 시험한다.
3. bench 프로그램을 모두 종료한 뒤 field 폴더에서 다시 점검한다. 아래 명령은 모터를 구동하지 않는다. field의 미보정 항목은 BLOCKED가 정상이다. 설치 성공 후에도 미보정이면 종료 코드 1을 반환한다.

| field 장비 | 준비 명령 | 점검 대상 |
|---|---|---|
| Pi | `python3 setup_device.py --install` | GPIO 중복과 극성, 서보 펄스, 시간, 기준 사진과 영역, 색상 범위 |
| Dobot USB | `python setup_device.py --install` | magician.json 및 연결된 포트 목록. 수동 투입만 쓰면 `python setup_device.py --manual-feed` |
| Jetson | 기존 jetson_ai에서 `python setup_device.py` | CUDA, 여유 RAM, VLM 포트, LeRobot, USB, 카메라 번호, 관절 범위, 두 모델의 SHA-256 |
| TurtleBot | ROS 2 환경을 불러온 뒤 `python3 setup_device.py` | 메시지 모듈과 실측한 지도 좌표 세 곳 |
| Windows | `python setup_device.py --link` | 관제 모듈 및 Pi 연결 |

--install은 Pi와 USB Dobot에서만 해당 폴더에 .venv를 만든다. Python venv와 pip 사용이 가능해야 한다. Pi에서는 OS 패키지도 참조한다. 이후 같은 폴더에서 Linux는 `source .venv/bin/activate`, Windows PowerShell은 `.\.venv\Scripts\Activate.ps1`로 활성화한다. 활성화 없이도 `.venv/bin/python` 또는 `.\.venv\Scripts\python.exe`로 실행할 수 있다.

실기 run은 접속 대기 전에 로컬 점검을 다시 한다. 점검 통과는 카메라 영상, 실제 통신, 파지력, 주행 경로 또는 정지 성능을 보증하지 않는다. 장비별로 먼저 확인한다. 모든 장비가 최근 1.5초 안에 ready를 보고해야 시작할 수 있다. 시작 승인 번호는 작업 시작, 초기화 및 서버 재시작 시 바뀐다. 전송 결과가 불명확하면 재전송 전에 현물과 작업 ID를 확인한다.

TurtleBot과 odom 발행기의 시계를 동기화한다. 수신 시점보다 0.4초 이상 오래된 값, 0.05초 넘게 미래인 값, 반복되거나 역순인 시각은 정차 근거로 쓰지 않는다. 주행 요청 외의 공정 중 정차 확인 또는 Nav2 연결이 끊기면 작업을 중단한다.

## bench 순서

각 ZIP을 독립 폴더에 풀고 해당 폴더에서 실행한다. Python 3.10 이상, Linux에서는 python 대신 python3을 사용할 수 있다. bench는 외부 Python 패키지가 필요 없다. Pi에서 지정한 TCP 포트만 실습 장비에 허용한다.

| 폴더 | 명령 | 역할 |
|---|---|---|
| pi | python field.py server | 상태 서버 및 FSM |
| pi, 두 번째 터미널 | python field.py run | conveyor 및 jetson 카메라 ID |
| jetson | python field.py run | so101 ID |
| dobot | python field.py run | dobot ID |
| turtlebot | python field.py run | turtlebot3 ID |
| windows | python field.py dashboard | Pi 실시간 표, 읽기 전용 |
| windows | python field.py dashboard --enable-motion | 별도 전송 허용 창. bench에서는 가상 장비만 작동 |

어느 폴더에서나 python field.py check로 연결과 장비 5대의 상태를 확인한다. 첫 네 장비 폴더의 run을 모두 시작한 후 표에 online/ready 5개가 나타나야 한다. Windows 전송 창에 team_delivery.json의 내용을 붙여넣고 계획 검증, 확인 후 전송을 누른다. 파란 블록 배출 후 빨강을 A로 배송하는 모의 순서다. bench는 가상 신호로만 실행하며 실제 카메라와 GPU를 열지 않는다.

Windows에서 Ollama와 qwen3.5:2b를 실행 중이면 전송 허용 창에서 자연어 입력 후 Qwen 계획 요청을 사용할 수 있다. 예시 문장은 “빨간 블록 한 개만 골라서 창고 1로 보내 줘”다. 외부 Pi 전송은 단일 선별 배송만 허용한다. 계획 검증 결과와 작업 범위를 확인한 뒤 별도로 전송해야 한다.

## field 준비

실기 전용 묶음에서는 서버 및 관제 실행 방법이 같다. **전송 허용 창은 실제 동작 요청을 보낸다.** 먼저 읽기 전용으로 확인한다. 모의 좌표를 사용하지 않는다. 실물 비상정지, 독립 정지 수단, 전원, 케이블, 간섭과 정차 확인을 장비 담당자와 먼저 점검한다. 각 run 명령은 해당 장비가 보정되어 있고 동작 범위가 확보됐을 때만 --enable-motion을 붙인다.

- Pi에서 python -m pip install -r requirements.txt 또는 OS 제공 OpenCV·gpiozero를 사용한다. END_SORTER.md에 따라 end_sorter.json과 빈 벨트 기준 영상을 준비한다. Pi의 끝단 카메라가 기존 규약상 jetson ID를 소유한다. 다른 Jetson 분류 클라이언트를 중복 등록하지 않는다. 실제 선별기는 select만 처리한다.
- Jetson에서 JetPack 호환 CUDA PyTorch와 NumPy 환경을 사용한다. 실물 SO-101은 SO101.md의 LeRobot, 서보 및 카메라 의존성과 so101.json 실측 설정이 추가로 필요하다. PC용 torch를 JetPack에 덮어쓰지 않는다. Python과 LeRobot의 버전 호환성은 현장 확인한다.
- Dobot은 아래 Magician USB 절차를 따른다. 자동 제어 전에는 python field.py run --manual-feed --enable-motion으로 작업자가 정지한 벨트에 한 개를 투입하고 화면에 나타나는 일회성 코드를 입력해 확인할 수 있다. 이 모드는 USB 명령을 보내지 않는다.
- TurtleBot은 ROS 2 환경을 source한 셸에서 Nav2, 위치 추정, 실제 지도를 먼저 기동한다. rclpy, nav2_msgs, geometry_msgs, nav_msgs, action_msgs가 필요하다. stations.json에 map 기준 HOME, A, B를 각각 [x 미터, y 미터, yaw 라디안]으로 실측 입력하고 measured를 true로 바꾼다. DOCK과 RETURN은 HOME, DELIVER는 A/B다. navigate_to_pose 액션 성공 후 odom에서 최소 0.5초간 정지를 확인한다. 기준은 0.01 m/s 및 0.02 rad/s 미만이며 실차에서 검증해야 한다. SLAM 지도 생성과 Nav2 설정은 포함하지 않는다.
- 준비가 끝나면 각 장비에서 python field.py run --enable-motion을 실행한다. 서버와 대시보드는 위 순서대로 실행한다. 단일 블록의 A/B 배송만 지원한다. 작업 전송은 자동 재시도하지 않는다.

## Magician USB

1. DobotStudio 등 같은 포트를 여는 프로그램을 종료하고 python -m pip install -r requirements.txt 후 python dobot_driver.py로 포트를 찾는다.
2. python dobot_driver.py --pose COM3 또는 python3 dobot_driver.py --pose /dev/ttyUSB0으로 현재 자세만 읽는다. 실제 포트명으로 바꾼다. 115200 baud, Magician 직렬 프로토콜 기준이다.
3. magician.json의 port와 실제 부착 도구를 지정한다. tool은 suction 또는 gripper다. low, high는 실측한 허용 범위, park는 투입 전후 대기 자세다. above_pick, pick, above_drop, drop은 모두 [X mm,Y mm,Z mm,R 도]다. 위쪽 접근점은 같은 X/Y/R, 더 높은 Z로 정한다. 작업자가 전체 직선 이동 구간과 회전을 확인해야 한다. 범위 검사만으로 충돌을 판정할 수 없다.
4. ratio는 속도와 가속도 비율로 1~20 범위의 정수를 지정한다. 경로와 도구를 확인한 뒤 measured를 true로 설정하고 python dobot_driver.py --validate로 형식을 확인한다. 검증은 포트를 열지 않는다.
5. park에서 시작하며 명령을 하나씩 큐에 넣고 인덱스와 자세를 확인한다. 전용 장비의 기존 큐를 정지·비운다. 다른 작업과 공유하지 않는다. fed는 로봇 동작 시퀀스 완료이며 실제 파지 센서 확인이 아니다. 벨트 끝단 검출은 별도다. 펌웨어별 응답 길이, 큐 동작과 도구 극성은 실측 검증해야 한다.

## Jetson 8GB

- python field.py gpu는 Linux 가용 RAM과 로컬 8080 사용 여부를 확인한다. python field.py benchmark는 두 모델의 무동작 기준 검사 후 DDIM 10단계 시험을 수행한다. site.json의 steps는 5 또는 10이다.
- python field.py vlm은 팀원의 ~/ssafy_ws/vlm_ws/run_server.sh를 실행한다. 모델과 팀원 저장소는 별도 준비한다. 동일 Linux 계정에서 이 실행기를 사용한 경우만 파일 잠금이 적용된다. memory.jsonl에 1초마다 시스템 RAM을 기록한다. GPU별 점유량은 별도 측정한다.
- 동시 상주의 안정성은 확인되지 않아 기본은 교대 실행이다. 팀원 VLM의 계획 JSON을 먼저 확보하고 VLM을 종료한 뒤 8080 해제와 메모리를 확인하고 SO-101 추론을 시작한다. 또는 Windows에서 계획을 준비한다. 파지 중 모델을 교체하지 않는다. 가용 RAM 기준은 VLM 5000 MiB, Diffusion 2048 MiB로 둔 시험용 초기값이다. 메모리 부족 방지를 보장하지 않는다.

## 장애와 복구

연결이 끊기면 Pi 관제는 재접속한다. bench, Magician, Nav2는 대기 상태에서 재접속한다. 작업 중 장비 이탈 시 FSM은 FAULT로 바뀐다. 실기 팔과 벨트는 내부 제어 루프가 실패한 경우 자동 재기동하지 않는다. 작업 중단은 서버의 후속 단계 차단이다. 장비의 즉시 정지를 보장하지 않는다. 멈추지 않으면 현장에서 독립 정지 수단을 사용한다.

정지, 잔류 블록, 파지와 실제 위치를 확인한다. 서버 상태와 작업 ID를 기록하고 Pi에서 python field.py reset --job 작업ID를 실행한다. 종료된 클라이언트는 직접 재기동한다. 이전 명령을 재전송하지 말고 장비 5대가 준비된 후 새 계획을 승인한다. 기본 단계 제한은 30초다.

참조: [Nav2 액션 구현](https://api.nav2.org/nav2-humble/html/robot__navigator_8py_source.html), [Magician 통신 명령](https://github.com/luismesas/pydobot/blob/master/pydobot/enums/CommunicationProtocolIDs.py), [Magician 데이터 형식](https://github.com/luismesas/pydobot/blob/master/pydobot/dobot.py).
