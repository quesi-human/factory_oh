# Factory OH 첫날 실행 매뉴얼

2026년 12월 20일 이식·학습용 | Windows x64 · Raspberry Pi · Jetson Orin Nano Super 8GB · Magician USB · TurtleBot3

**첫 목표는 새 PC에서 배송 한 건을 직접 실행하고 각 상태가 바뀐 이유를 설명하는 것이다.** 장비를 사용할 수 없다면 1~3장을 마치고 4장에서 묶음 생성까지만 진행한다. 5~7장은 실제 장비와 담당자가 준비된 때 진행한다. 이 문서에서 PC는 Windows PowerShell, Pi·Jetson·TurtleBot은 각 장비의 Linux 터미널을 뜻한다.

| 구간 | 할 일 | 통과 표시 |
|---|---|---|
| 1~2 | 복사, 검사, 환경 구성 | Private files OK, PC ready, ZIP abort OK |
| 3 | 시뮬레이터 직접 조작, 코드 읽기 | 파랑 배출 → 빨강 A 배송 → HOME |
| 4 | 장비용 ZIP 생성과 분산 연결 | 5개 논리 장치가 online / ready |
| 5~6 | 보정, VLM 및 추론 시험 | 실측 기록, 개별 시험 로그 |
| 7~8 | 승인 후 1회 실기, 오류 대응 | 실물 대조, 작업 ID와 결과 기록 |

## 1. 다른 컴퓨터에 옮기기

**가장 간단한 방법** USB나 비공개 저장공간에 01_FactoryOH_Transfer.zip과 SHA256SUMS.txt를 가져간다. 02는 원본 정책 백업용이라 현장 실행에는 없어도 된다. ZIP을 열어 내부에서 바로 실행하지 않는다. 여유 공간은 PC 기준 15GB 이상을 권장한다.

| 파일 | 용도 |
|---|---|
| 01_FactoryOH_Transfer.zip | 소스 스냅샷, 문서, 영상, CAD, FP16 원본 묶음, VLM 묶음, Windows 설치 파일 |
| 02_SO101_Training_Backup.zip | Pick·Place 학습 결과의 원래 가중치, 전처리·후처리, 설정, 분할표. 재학습 데이터와 옵티마이저 상태는 포함하지 않음 |
| SHA256SUMS.txt | 전송 전후 파일의 SHA-256 비교용. 01만 가져왔다면 첫 번째 ZIP에 해당하는 줄만 비교 |

1. 새 PC에서 ZIP을 저장한 폴더를 열고 주소창에 powershell을 입력한다.
2. 다음 두 값을 대조한다. 해시의 영문 대소문자는 무관하다. 다르면 압축을 풀지 말고 다시 복사한다.

```powershell
Get-FileHash .\01_FactoryOH_Transfer.zip -Algorithm SHA256 | Format-List
Get-Content .\SHA256SUMS.txt
```

3. 탐색기에서 01의 **모두 압축 풀기**를 선택하고 짧은 경로에 푼다. 예를 들어 C:\work\FactoryOH 아래에 README.md, status_hub, .local_model, First_Run.cmd가 함께 보이면 맞다. ZIP 내부 최상위 폴더 이름은 FactoryOH다.
4. 이후에는 그 폴더에서 START_HERE.html을 브라우저로 연다. 예시 경로가 다르면 실제 경로로 바꾼다.

**Git을 계속 사용하는 경우** 아래 방법을 대신 사용한다. 압축을 푼 폴더와 별도의 빈 경로에 복제하고, 비공개 .local_model만 합친다. 새 복제 폴더에서 진행한다. GitHub만으로는 모의 실행이 가능하다. 배포용 학습 모델은 01에서 가져온다.

```powershell
cd C:\work
git clone https://github.com/quesi-human/factory_oh.git FactoryOH-git
Copy-Item -LiteralPath .\FactoryOH\.local_model -Destination .\FactoryOH-git\.local_model -Recurse
cd .\FactoryOH-git
git status -sb
```

기존 복제본에 보정값이 있으면 덮어쓰지 않는다. ZIP 사본에는 .git, 개인 SSH 키, 로그인 토큰, 기존 세션 키, 기존 가상환경이 없다. 새로 생성되는 site.json과 장비 ZIP은 팀 내부에서만 공유한다.

## 2. Windows 설치와 자체 검사

1. PowerShell에서 `py -3.12 -V`를 확인한다. 없으면 .local_model\offline\windows\python-3.12.10-amd64.exe를 실행한다. Python Software Foundation 서명을 확인하고 Python Launcher, pip, Tcl/Tk, PATH 추가를 선택한다. 설치 후 터미널을 다시 연다.
2. 프로젝트 루트의 **First_Run.cmd**를 더블클릭한다. 개인 모델 무결성을 확인하고 .venv를 만들며 동봉된 Windows x64용 NumPy 2.2.6, OpenCV headless 4.12.0.88, pySerial 3.5를 설치한다. Git 단독 모드에서는 PC 라이브러리를 인터넷에서 설치한다.
3. 아래 결과를 확인한다. 모의 서버가 대기 중 재시작되고, 배송 중 의도적으로 한 번 중단된다. 이 과정은 실물 모터를 열지 않는다.

```text
Private files OK
{"jobs": 100, "objects": 300, "ejected": 200, "placed": 100}
PC ready
ZIP TCP 1 COMPLETE
ZIP abort OK
READY
```

자동 실행에 실패하면 아래를 프로젝트 루트에서 한 줄씩 실행한다. 실패한 단계부터 오류를 읽는다. Git 단독이면 verify는 생략한다. 활성화 스크립트 없이도 아래 Python 경로로 실행할 수 있다.

```powershell
py -3.12 -B status_hub\transfer.py verify
py -3.12 -B status_hub\transfer.py pc
py -3.12 -B status_hub\transfer.py bench
```

**환경 범위** PC 설치 파일은 Windows x64와 Python 3.12용이다. 장비의 OS, JetPack, CUDA, ROS 2, Nav2, 보드 드라이버, LeRobot용 하드웨어 환경과 실측값은 별도다. OpenCV headless는 영상 분석용이며 GUI는 Tk를 사용한다. 장비별 설치에는 현장 네트워크나 기존 환경이 필요할 수 있다.

## 3. 공정 이해와 첫 배송

프로젝트 루트에서 순서대로 실행한다. 앞 프로그램이 종료된 후 다음 명령을 실행한다.

```powershell
.\.venv\Scripts\python.exe status_hub\demo_fsm.py
.\.venv\Scripts\python.exe status_hub\sort_trial.py red --sequence green,green,red --destination A
.\.venv\Scripts\python.exe status_hub\team_drive.py
```

1. demo_fsm에서 기본·확장 공정이 COMPLETE로 끝나는지 본다.
2. sort_trial에서 초록 두 개를 각각 배출하고 빨강 하나를 A로 보낸다. 마지막 rejected는 2이고 object_id는 -003으로 끝난다.
3. 창에서 **예시 계획**을 누른다. 예시는 저장된 JSON을 사용한다. Jetson이나 Ollama를 켜지 않아도 된다. 빨간 블록 1개와 창고 1(A)을 확인하고 **계획 승인 및 실행**을 누른다.
4. 지도에서 HOME 출발, 정차, 내려놓기, 복귀를 따라간다. 우회 시험과 통로 차단도 각각 초기화 후 확인한다. 차단 시 화면의 경로와 정지 상태를 확인한 뒤 재개한다.
5. 창을 닫고 [어제 시연 장면](docs/media/jetson-vlm-delivery.mp4) 및 [통합 점검 보고서](reports/PROJECT_REVIEW.html)를 비교한다. 시연 화면은 배속이 적용된 가상 주행이다.

### 코드 읽는 순서

| 순서 | 열어 볼 파일 | 설명할 수 있어야 하는 것 |
|---|---|---|
| 1 | [예시 요청](status_hub/team_delivery.json) · [계획 검사](status_hub/team_dispatch.py) | 색상과 목적지는 어디에 있고 어떤 명령이 거절되는가 |
| 2 | [통신](status_hub/client.py) · [상태 서버](status_hub/server.py) | table 조회, report 상태 갱신, finish 완료 보고의 차이 |
| 3 | [FSM](status_hub/fsm.py) | start → FEED → TO_END → CLASSIFY → EJECT 또는 KEEP |
| 4 | [끝단 처리](status_hub/end_sorter.py) | 빈 배경, 정지 위치, 재판정, 배출 후 원위치의 근거 |
| 5 | [주행](status_hub/field_nav.py) · [팔](status_hub/so101_control.py) | DOCK → PICK → DELIVER → PLACE → RETURN 순서와 정차·파지 조건 |
| 6 | [현장 실행](status_hub/field.py) · [관제](status_hub/field_panel.py) | 작업 승인, 실행 주체, 오류 정지와 재시작 |

**직접 설명해 보기** job_id는 배송 요청 하나, step_id는 단계 실행 한 번, object_id는 투입 확인된 개체 하나를 뜻한다. 같은 색을 두 번 배출해도 순번은 다르다. 제품이 실제로 뒤섞이면 이 번호만으로 복원할 수 없다. objects는 새 작업·초기화·서버 재시작 시 사라지므로 기록을 먼저 남긴다.

## 4. 장비에 모의 환경부터 이식

### 4.1 배포 묶음 생성

Pi에서 `hostname -I`를 실행한다. 팀 장비가 같은 실습망에서 접근할 수 있는 IPv4를 선택한다. 공용망에 8765 포트를 공개하지 않는다. 실습망에서만 사용한다. 통신은 평문이며 키를 공유한다.

```powershell
$Pi = Read-Host "Pi LAN IPv4"
.\.venv\Scripts\python.exe status_hub\transfer.py pack --pi $Pi
```

성공하면 Private packages 뒤의 .local_model\Port_날짜_시간 폴더를 연다. 01_bench는 가상 장치용, 02_field는 실기용이다. 각 묶음의 SHA256SUMS와 전달 후 ZIP의 해시를 비교한다. 새로 만들 때마다 키가 변한다. **다섯 ZIP 모두 같은 생성 폴더와 같은 프로필을 쓴다.** 127.0.0.1은 한 컴퓨터 안에서만 사용한다.

| 전달 대상 | 보낼 ZIP | 등록되는 장치 |
|---|---|---|
| Raspberry Pi | pi.zip | conveyor와 jetson. 후자는 Pi 카메라의 논리 이름 |
| Jetson | jetson.zip | so101. 02_field에는 Pick·Place FP16이 포함됨 |
| Dobot USB 연결 PC | dobot.zip | dobot |
| ROS 2 환경 | turtlebot.zip | turtlebot3 |
| 관제 PC | windows.zip | 상태 조회와 승인 |

### 4.2 같은 위치에 덮어쓰지 않고 풀기

Linux 예시는 Downloads에 자기 역할 ZIP 하나를 둔 경우다. Pi 예시의 pi를 각 역할명으로 바꾼다. 재시도 시 기존 폴더를 보존하고 새 이름을 쓴다.

```bash
mkdir -p ~/factory/bench
cd ~/factory/bench
python3 -m zipfile -e ~/Downloads/pi.zip pi
cd pi
python3 setup_device.py
```

Windows는 windows.zip을 별도 폴더에 모두 풀고 field.py와 site.json이 있는 폴더에서 PowerShell을 연다. Windows에서 아래 python3 대신 py -3.12를 사용한다.

### 4.3 터미널별 순서

| 순서 | 장소 | 실행 | 확인 |
|---|---|---|---|
| 1 | Pi 터미널 1 | `python3 field.py server` | TCP, Pi 주소, 포트, bench. 계속 열어 둔다 |
| 2 | Windows 관제 | `py -3.12 setup_device.py --link` | Pi TCP와 프로필 확인. run 전 offline은 정상 |
| 3 | Pi 터미널 2 | `python3 field.py run` | 벨트와 분류기 두 역할 |
| 4 | Jetson, Dobot, TurtleBot 각각 | `python3 field.py run` | 각자 해당 ZIP 폴더에서 실행 |
| 5 | Windows 관제 | `py -3.12 field.py dashboard` | 5개가 모두 online / ready인지 확인 |
| 6 | Windows 별도 터미널 | `py -3.12 field.py dashboard --enable-motion` | 화면 상단이 모의일 때만 다음 실습 실행 |

windows 폴더의 team_delivery.json 내용을 복사해 입력하고 **JSON 검증 → 확인 후 전송**을 누른다. 예상 결과는 001 파랑 ejected, 002 빨강 placed, COMPLETE다. 서버는 시작 직전 1.5초 안에 장치 5개의 ready를 요구한다. 다음 시험 전 각 터미널에서 Ctrl+C로 bench를 종료한다.

## 5. 장비별 실기 준비

**전환 전** 02_field의 ZIP을 장비별 새 field 폴더에 푼다. 01_bench의 site.json을 복사하지 않는다. 이 장은 환경 검사와 보정 순서다. 실행 승인은 7장에서 별도로 다룬다. 보정 전 BLOCKED는 정상이다. 전달한 설정에는 실측 전 좌표, GPIO 극성, 서보 펄스와 장비 식별자를 채워 넣지 않았다.

### 5.1 Raspberry Pi

Pi의 field/pi 폴더에서 실행한다. 첫 명령은 OS 패키지 설치가 필요한 경우만 사용한다. Pi OS의 OpenCV·gpiozero를 사용할 수 있으면 먼저 기본 Python에서 점검하고 누락된 패키지만 보완한다.

```bash
sudo apt install python3-venv python3-opencv python3-numpy python3-gpiozero
python3 setup_device.py
python3 setup_device.py --install
source .venv/bin/activate
```

--install은 시스템 패키지를 참조하는 별도 환경을 만든다. GPIO·카메라 설정이 비어 있으면 의존성 설치 후에도 종료 코드 1이 나온다. 어떤 모듈이 실패했는지 출력에서 구분한다.

1. end_sorter.json의 camera와 size를 확인한다. belt_pin, servo_pin, active_high, home_ms, push_ms, travel_timeout, stroke_min, stroke_timeout을 담당자와 확인한다. 핀과 시간을 추측해서 채우지 않는다.
2. 빈 벨트와 서보 원위치를 기준으로 촬영한다. 멈춘 벨트의 동일 위치에 블록을 한 색씩 올리고 다음 명령을 각각 실행한다.

```bash
python3 end_camera.py snapshot end_sorter.json empty.png
python3 end_camera.py snapshot end_sorter.json red.png
python3 end_camera.py snapshot end_sorter.json green.png
python3 end_camera.py snapshot end_sorter.json blue.png
python3 end_camera.py snapshot end_sorter.json yellow.png
python3 end_camera.py overlay end_sorter.json red.png
```

3. red-regions.png에서 블록 전체를 감싸는 roi, 그 안의 trigger, 별도 원위치 표시인 marker를 확인한다. 설정을 바꾸면 overlay를 다시 실행한다. 네 색 모두 블록 내부에 들어가는 작은 영역을 픽셀 단위로 정한다.

```bash
read -p "patch x y width height: " X Y W H
python3 end_camera.py calibrate end_sorter.json . --patch "$X" "$Y" "$W" "$H"
```

4. 성공 시 calibrated.json이 생긴다. **field.py는 end_sorter.json만 읽는다.** 새 파일의 bands, reference와 장비별 설정을 비교하고 기존 설정의 별도 백업을 만든 뒤 적용한다.

```bash
cp end_sorter.json "end_sorter.before-$(date +%Y%m%d_%H%M%S).json"
cp calibrated.json end_sorter.json
python3 setup_device.py
```

5. [끝단 상세 절차](status_hub/END_SORTER.md)로 실제 영상에서 빈 상태·혼합색·가림을 확인한다. 보정 사진으로 통과한 결과만으로 운전을 승인하지 않는다.

### 5.2 Dobot Magician USB

DobotStudio 등 USB 포트를 점유한 앱을 닫는다. Windows에서 dobot.zip을 푼 폴더 기준이다. 온라인에서 자동 설치하거나, 인터넷이 없으면 2장의 PC용 .venv Python과 설치된 pySerial을 사용한다.

```powershell
py -3.12 setup_device.py --install
.\.venv\Scripts\python.exe dobot_driver.py
$port = Read-Host "Dobot COM port"
.\.venv\Scripts\python.exe dobot_driver.py --pose $port
```

- magician.json의 port, tool(suction 또는 gripper), 속도·가속도 비율 ratio, low/high 범위를 설정한다.
- park, above_pick, pick, above_drop, drop은 [X mm, Y mm, Z mm, R 도] 순서다. 접근점은 대상과 같은 X·Y·R, 더 높은 Z다. 좌표는 승인된 티칭 환경에서 기록한다.
- 실제 경로와 도구를 확인한 뒤 measured를 true로 바꾼다. `.\.venv\Scripts\python.exe dobot_driver.py --validate`와 `.\.venv\Scripts\python.exe setup_device.py`로 검사한다. 구동 시 기존 장비 큐를 비우므로 다른 작업과 공유하지 않는다.
- 첫 통합에서 자동 투입을 제외하려면 7장의 수동 투입 경로를 쓴다. 이 경우 Dobot USB 구동은 시험되지 않는다.

### 5.3 TurtleBot3 Waffle Pi

ROS 2와 Nav2가 설치된 PC 또는 로봇의 field/turtlebot 폴더에서 실행한다. 기존 팀의 로봇 bringup, 지도와 위치 추정, Nav2를 먼저 구동한다. 아래 첫 줄은 Humble 설치 예시다. 다른 배포판은 실제 설치 경로를 쓴다.

```bash
source /opt/ros/humble/setup.bash
ros2 action list
ros2 topic hz /odom
```

/navigate_to_pose 액션을 확인하고 odom 발행률을 본 뒤 Ctrl+C로 조회만 종료한다. ROS_DOMAIN_ID, 네임스페이스, 센서 시계와 지도의 map 기준을 맞춘다. RViz에서 인계점 HOME, 왼쪽 A, 오른쪽 B를 확인한다. stations.json에 각 위치를 [x 미터, y 미터, yaw 라디안]으로 기록하고 실측 후 measured를 true로 변경한다. `python3 setup_device.py`로 검사한다. 화면의 mm 좌표는 복사하지 않는다.

SLAM 지도, 로봇 드라이버, 실제 환경의 Nav2 파라미터는 이식본에 포함되지 않는다. HOME·A·B를 반복 주행하고 정차 오차를 기록한 뒤 팔과 결합한다.

### 5.4 Jetson과 SO-101

02_field/jetson.zip을 풀면 jetson_orin/models 안에 pick.pt와 place.pt가 있다. PC의 원본 FP16 ZIP을 두 번 펼칠 필요가 없다. VLM과 확산 모델은 교대로 실행한다.

```bash
cat /etc/nv_tegra_release
python3 -V
free -h
python3 field.py gpu
```

기존 JetPack 호환 CUDA PyTorch, NumPy, OpenCV, LeRobot SO101Follower, Feetech, pySerial이 설치된 환경을 활성화한다. 아래 경로는 기존 팀 환경의 예시다. 환경에 requests만 있다면 확산 모델용 환경을 별도로 준비한다. PC용 requirements-so101.txt로 Jetson의 torch를 일괄 교체하지 않는다.

```bash
source ~/venvs/jetson_ai/bin/activate
python -c "import torch; print(torch.__version__,torch.version.cuda,torch.cuda.is_available())"
python -c "from lerobot.robots.so_follower import SO101Follower; import cv2, serial"
python field.py benchmark
python setup_device.py
```

1. CUDA가 True이고 8080 서버가 꺼져 있어야 한다. benchmark는 모터 구동 없이 기준 출력과 지연을 검사한다. bench_*.json과 memory.jsonl을 보관한다.
2. so101.json의 id, port, front, wrist, use_degrees를 기존 보정과 맞춘다. 양쪽 카메라가 서로 다른 장치인지 확인한다. 기존 LeRobot 보정 데이터는 해당 로봇의 기존 컴퓨터에서 확보한다.
3. 팔 지지 및 독립 정지 수단을 확인하고 다른 제어 앱을 종료한다. `python record_pose.py --connect`로 연결한다. 연결 자체는 SDK를 초기화한다. 토크가 걸린 관절을 손으로 밀지 않는다.
4. 담당자가 확인한 정지 자세에서 home, hold, drop을 각각 입력하고 q로 종료한다. pose_samples.jsonl의 자세와 그리퍼를 검토한다. low/high/delta, tolerance, grip 등은 [팔 설정 문서](status_hub/SO101.md)에 따라 실측 후 입력한다.
5. setup_device.py를 다시 실행한다. 무부하 시험과 파지 유지 시험을 통과하기 전에는 배송을 요청하지 않는다.

## 6. Jetson VLM 선택 실습

**기존 환경 우선** 팀원 VLM이 정상 구동되는 Jetson이면 폴더를 덮어쓰지 않는다. 01의 .local_model/offline/jetson에 있는 prepare_vlm.py와 vlm_bundle.zip을 Jetson의 별도 폴더로 옮긴다. 이 두 파일이 있는 폴더에서 실행한다.

### 환경이 이미 있을 때

```bash
python3 prepare_vlm.py --check
```

모델 체크섬과 소스, 서버 바이너리, 에이전트 가져오기를 검사한다. 기존 구조가 다르면 누락 경로부터 확인한다. 정상 환경을 지우거나 재설치하지 않는다.

### 새 Jetson일 때만

기존 팀 설정은 CUDA 12.6, Orin 아키텍처 87, Python 3.10 계열을 전제로 한다. NVIDIA 드라이버와 CUDA 도구가 준비된 환경에서 진행한다. VLM 묶음에는 Qwen3-VL 2B Q4_K_M과 비전 프로젝터, 팀원 agent 및 test.jpg, llama.cpp 소스, requests 계열 설치 파일이 들어 있다. 빌드 도구와 OS는 별도다.

```bash
sudo apt install build-essential cmake pkg-config libssl-dev libcurl4-openssl-dev python3-venv python3-dev
python3 prepare_vlm.py --extract vlm_bundle.zip
python3 prepare_vlm.py --build
python3 prepare_vlm.py --check
```

--extract는 ~/ssafy_ws/vlm_ws가 이미 있으면 중단한다. --build는 ~/venvs/jetson_ai가 없을 때만 만들고 현지 GPU용 서버를 빌드한다. CUDA 위치가 다르면 실제 호환 설치를 확인하고 --cuda 경로를 지정한다. 이 과정은 SO-101용 PyTorch나 LeRobot을 설치하지 않는다.

### 계획 한 번 받아 보기

1. Jetson의 field/jetson 폴더로 이동한다. 기존 VLM 프로세스가 없는 상태에서 `python3 field.py vlm`을 실행한다. 별도 터미널에서 `curl -fsS http://127.0.0.1:8080/health`를 확인한다.
2. PC에 SSH 클라이언트를 준비한다. Jetson 담당자와 호스트 지문을 확인해 등록하고 **새 PC의 공개 키**를 계정에 등록한다. 개인 키는 다른 장비에 복사하지 않는다.

```powershell
$Jetson = Read-Host "user@Jetson-IP"
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes $Jetson hostname
.\.venv\Scripts\python.exe status_hub\team_drive.py
```

3. SSH 입력란을 실제 계정과 IP로 변경한다. 고정 이미지로 먼저 “빨간색 블록을 A 구역으로 옮겨줘”를 요청한다. 그다음 카메라 전송을 선택하면 요청 시점에 PC에서 새로 촬영한 한 장을 전송한다. 촬영 범위에 개인정보가 없는지 확인한다.
4. team_drive는 가상 배송용이다. field_panel의 자연어 버튼은 PC Ollama와 qwen3.5:2b를 별도로 사용한다. 첫 실기에서는 검증된 team_delivery.json을 이용하면 둘 다 필요 없다.
5. VLM 터미널에서 Ctrl+C로 종료한다. `python3 field.py gpu`로 vlm_port_open이 false이고 여유 메모리가 회복됐는지 확인한 다음에만 확산 모델을 시작한다.

**버전 근거** [팀원 코드 cafa30d](https://github.com/tuplet42/factory_oh-agent_vlm_part/tree/cafa30d7954f231692ed20bb33e2cc9380de0cd0) · [llama.cpp 0da2b84](https://github.com/ggml-org/llama.cpp/tree/0da2b846c5ab3a009f8ee022e065c95a3c4f4ac4) · [Qwen 모델 52d6c8f](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF/tree/52d6c8ffea26cc873ac5ad116f8631268d7eb503)

## 7. 첫 실물 통합 실행

**중단 조건** 각 장비 담당자, 독립 정지 수단, 원점·정차 확인, 전원과 케이블 점검, 작업 공간 확보, 보정 기록 중 하나라도 준비되지 않았으면 4장의 모의시험으로 돌아간다. --enable-motion은 실제 동작을 허용한다. 시작 명령을 보내기 전에도 SDK나 GPIO가 초기화될 수 있다.

각 장비에서 02_field의 자기 역할 폴더를 연다. Pi는 두 터미널을 열고 장비별 환경을 활성화한다. 먼저 서버와 읽기 전용 관제를 켠다.

| 순서 | 터미널 | 실행 명령 |
|---|---|---|
| 1 | Pi 서버 | `python3 field.py server` |
| 2 | Windows 읽기 전용 | `py -3.12 field.py dashboard` |
| 3 | 각 장비 | `python3 setup_device.py --link` 또는 해당 환경의 Python 사용 |
| 4 | Pi 벨트·영상 | `python3 field.py run --enable-motion` |
| 5 | TurtleBot | `python3 field.py run --enable-motion` |
| 6 | Jetson 확산 추론 | `python field.py run --enable-motion` |
| 7 | Dobot 담당자 수동 투입 | `py -3.12 field.py run --manual-feed --enable-motion` |
| 8 | Windows 전송용 별도 창 | `py -3.12 field.py dashboard --enable-motion` |

수동 투입은 3번에서 Dobot에만 --manual-feed를 함께 붙인다. 7번을 자동 투입으로 바꿀 때는 수동 프로세스를 먼저 종료하고 실제 USB 시험을 마친 뒤 `.\.venv\Scripts\python.exe field.py run --enable-motion`으로 대체한다. 두 모드를 동시에 켜지 않는다.

1. 화면의 실기 표시, 대상 장비 5개 ready, 빈 벨트, 서보 복귀, HOME을 확인한다. 한 번에 한 개만 다룬다.
2. team_delivery.json을 열어 빨강과 A가 현장 계획과 일치하는지 확인한다. 첫 시험은 목표 블록 한 개로 진행한다. 검증 결과를 담당자와 읽고 한 번만 승인한다.
3. 수동 모드에서는 FEED 요청이 뜬 뒤 정지한 벨트에 한 개를 투입하고 작업구역에서 손을 뺀 다음 화면의 일회성 코드를 입력한다. 요청 전에 미리 올리지 않는다.
4. 정지·판정·집기·파지·A 도착·놓기·복귀를 현물과 대조한다. 실제 입고와 COMPLETE 둘 다 확인한다. 다음 시험에서 비목표색 한 개를 먼저 투입한다. 배출과 원위치 확인 후 새 FEED가 떠야 다음 블록을 투입한다.
5. 새 작업 전에 아래 명령으로 Windows 폴더에 상태를 남긴다. 상태표는 새 작업 또는 초기화 시 교체된다. 로그는 공유 전 내부 식별자를 확인한다.

```powershell
py -3.12 field.py check | Out-File -Encoding utf8 ("run-" + (Get-Date -Format yyyyMMdd-HHmmss) + ".txt")
```

## 8. 문제 해결과 종료

| 증상 | 확인할 순서 |
|---|---|
| Python을 찾지 못함 | 3.12 x64, 런처, PATH 확인 → 새 터미널 실행 |
| 모델 누락 또는 해시 불일치 | 01 원본 SHA 비교 → 새 경로에 다시 풀기 → verify 재실행 |
| Pi 연결 실패 | Pi 주소, 같은 네트워크, TCP 8765와 서버 터미널 확인. Windows에서 `Test-NetConnection $Pi -Port 8765` |
| field_key_or_profile_mismatch | 다섯 ZIP의 생성 폴더와 bench/field 확인. 키를 복사해서 섞지 않는다 |
| devices_not_ready | 상태표에서 offline·stopped·보고 지연 확인. ROS 시계와 카메라, USB 점검 |
| BLOCKED | FAIL 줄의 파일명과 누락값 수정. 임의 숫자로 통과시키지 않는다 |
| 8080 점유·CUDA 오류 | VLM 종료 확인 → 메모리·CUDA와 활성 Python 재확인 |
| unknown_color / eject_unconfirmed | 벨트와 서보 정지 확인 → 반사, 혼합색, 마커, 잔류 블록 확인 |
| station_mismatch / hold_lost | 실제 위치, 파지 상태, odom, 지도와 팔 설정 대조. 재전송 금지 |
| 승인 후 응답 불명 | 작업 ID와 실물 상태 확인. 같은 명령을 다시 누르지 않는다 |

**중단과 복구** 위험 상황에서는 현장의 독립 정지 수단을 사용한다. 관제 중단은 후속 단계 차단이며 즉시 물리 정지를 보증하지 않는다. 팔과 물체를 지지하고 남은 동작과 실제 정지를 확인한다. 마지막 상태와 ID를 저장하고 원인을 해결한 뒤 FAULT일 때만 Pi의 별도 터미널에서 다음을 실행한다.

```bash
python3 field.py check
read -p "FAULT job_id: " JOB
python3 field.py reset --job "$JOB"
```

종료된 장치 프로그램을 개별 재기동하고 5개 ready와 빈 벨트를 다시 대조한다. 정상 종료는 작업 완료 후 담당자가 하중과 장비를 정리하고 클라이언트, 관제, 서버 순으로 종료한다. 프로그램 종료만으로 토크가 풀린다고 가정하지 않는다.

### 내일 남길 기록

| 구분 | 기록할 내용 |
|---|---|
| 환경 | PC·Pi·Jetson OS, Python, CUDA, ROS 버전, 사용한 ZIP 생성 폴더 |
| 보정 | 카메라 번호·ROI, GPIO, COM, HOME/A/B, 팔 자세 파일 보관 위치 |
| 시험 | 시각, 작업 ID, 요청색, 실제 투입 순서, 배출 수, 입고 여부, 복귀 |
| 실패 | 마지막 단계, 오류 메시지, 원인, 조치, 재시험 결과 |
| 인수 | 완료한 항목, 미검증 장비, 다음 담당자 |

[시스템 전체 점검](reports/PROJECT_REVIEW.md) · [장비 이식 세부 사항](status_hub/PORTING.md) · [통신 규약](status_hub/PROTOCOL.md) · [현장 확인표](reports/rehearsal_1218/FIELD.md)
