# Factory OH

**처음 시작할 때** [다른 컴퓨터에서 설치하고 공정 이해하기](START_HERE.md) · [장비 담당자별 실행 순서](START_HERE.md#5-장비별-실기-준비)

[프로젝트 통합 점검 보고서 · 2026년 12월 19일](reports/PROJECT_REVIEW.md) · [현장 이식 절차](status_hub/PORTING.md)

무작위 색상의 블록을 컨베이어로 한 개씩 보냅니다. 끝단에서 요청한 색상만 남기고 나머지는 모터로 치웁니다. 배송을 요청하면 SO-101을 장착한 TurtleBot3 Waffle Pi가 지정 작업대까지 운반합니다.

## Jetson VLM 배송 시뮬레이션

“파란색 블록을 B 구역으로 배송해 줘”라고 입력하면 Jetson Orin Nano Super 8GB에서 실행한 VLM이 고정 이미지와 명령을 바탕으로 작업 계획을 만듭니다. 계획을 승인하면 PC의 가상 장비가 TCP로 상태를 주고받으며 블록을 선별하고 배송합니다.

[![파란 블록 배송 명령을 받은 TurtleBot3가 장애물을 우회해 B 구역에 도착한 뒤 HOME으로 복귀하는 모습](docs/media/jetson-vlm-delivery.gif)](https://github.com/quesi-human/factory_oh/raw/refs/heads/main/docs/media/jetson-vlm-delivery.mp4)

[전체 영상 보기 · 3분 33초 (MP4)](https://github.com/quesi-human/factory_oh/raw/refs/heads/main/docs/media/jetson-vlm-delivery.mp4) · [시뮬레이터 코드](status_hub/team_drive.py)

| 영상 위치 | 확인할 장면 |
| --- | --- |
| 00:20 | 파란 블록을 배출하고 빨간 블록을 창고 A로 배송합니다. |
| 00:44 | 파란 블록 배송을 요청합니다. TurtleBot3가 장애물을 우회해 창고 B에 도착한 뒤 출발점으로 돌아옵니다. |
| 01:29 | 노란 블록을 요청하면 앞선 블록 3개를 배출하고 네 번째 블록을 선택합니다. |
| 01:39 | 통로가 막히면 정지합니다. 경로를 확인하고 주행을 재개해 창고 B까지 왕복합니다. |
| 02:26 이후 | 색상 질문에 대한 VLM 응답과 실행 가능한 배송 계획이 없을 때 표시되는 오류를 확인할 수 있습니다. |

영상 속 주행은 2 m × 2 m 가상 작업장에서 5배속으로 재생했습니다. 실제 로봇의 주행 시간과 SO-101의 파지 성능은 별도 검증이 필요합니다.

현재 `python team_drive.py`에서는 카메라 전송을 선택해 요청할 때마다 PC에서 촬영한 한 장을 Jetson으로 보낼 수 있습니다. [블록 영상 시험 결과와 실행 방법](status_hub/BLOCK_STREAM.md)

## PC에서 실행

Python 3.9 이상이 필요합니다. 아래 명령은 저장소 루트에서 시작합니다.

```sh
cd status_hub
python demo_fsm.py
```

임시 TCP 서버와 가상 장비 5대가 실행됩니다. 기본 공정과 작업자 승인 과정을 모사한 배송 공정이 각각 `COMPLETE`로 끝나면 정상입니다.

### 색상 분류와 배송

아래 모의 시험에서는 파란 블록만 남기거나 초록 블록을 B로 배송합니다. 순서를 생략하면 색상이 무작위로 생성됩니다.

```sh
python -m pip install -r requirements-vision.txt
python sort_trial.py blue --sequence red,yellow,green,blue
python sort_trial.py green --sequence blue,green --destination B
```

대화 모드에서 “파란 블록만 남겨 줘”처럼 요청합니다. 가상 Jetson은 `python mock_device.py jetson --sample random`으로 실행합니다. 다음은 기존 색상별 배송 시험입니다.

```sh
python -m pip install -r requirements-vision.txt
python trial.py --sample red
python trial.py --sample blue
python trial.py --sample mixed
python -m unittest -v
```

`mixed`는 두 물체가 동시에 보이는 상황입니다. 이때는 컨베이어 분기를 보류하고 `CLASSIFY/unknown_color`로 종료합니다. 종료 코드 1이 예상 결과입니다.

### 한국어 명령

Ollama가 실행 중인 PC에서 다음 명령을 사용합니다.

```sh
ollama pull qwen3.5:2b
python agent.py
```

“파란 공 좀 옮겨줄래?”라고 입력한 뒤 “오른쪽 작업대에 부탁해”, “아니 왼쪽으로 바꿔 줘”처럼 목적지를 정하거나 변경할 수 있습니다. 기본 실행에서는 계획만 표시합니다.

`python agent_trial.py`는 상태 조회, 기본 분류, 파란 공 배송을 순서대로 시험합니다. 모델의 응답이 정해진 시험 조건과 일치할 때만 격리된 가상 서버에서 실행합니다. 직접 승인하며 시험하려면 [가상 장비 실행 순서](status_hub/PROTOCOL.md)를 따라 서버와 클라이언트를 먼저 띄운 뒤 `python agent.py --simulate`를 실행합니다.

## 장비 간 통신

장비는 TCP 연결을 유지하면서 상태를 보고합니다. 서버는 작업 ID와 단계 ID를 대조한 후 다음 동작을 배정합니다.

| 장비 | 역할 |
| --- | --- |
| Dobot | 컨베이어에 물체 투입 |
| 컨베이어 | 촬영 위치 정지, 분류 후 인계 |
| Jetson | VLM 작업 계획 생성, SO-101 집기·놓기 모델 추론 |
| SO-101 | 집기, 운반 중 파지 유지, 내려놓기 |
| TurtleBot3 | 인계 위치 정차, 배송, 복귀 |

배송 중 SO-101의 파지 보고가 끊기거나 장비 연결이 만료되면 서버는 후속 동작을 차단합니다. 물리적인 정지와 파지 유지는 각 장비 제어기가 담당합니다.

## 디지털 트윈

<img src="digital_twin/Mobile/Preview.png" width="460" alt="SO-101과 TurtleBot3 Waffle Pi 조립 모델">

2 m × 2 m 가상 작업장에서 A·B 배송과 장애물 우회를 시험합니다. [조립 STEP](digital_twin/Mobile/Waffle_SO101.step)과 [RoboDK 스테이션](digital_twin/Mobile/Delivery.rdk)을 각각 열 수 있습니다. RoboDK가 설치된 Windows PC에서는 저장소 루트에서 다음 명령으로 왕복 경로를 재생합니다.

```sh
python digital_twin/replay.py --show
```

RoboDK 재생은 위 영상의 Jetson 연동 TCP 시뮬레이션과 별도로 실행됩니다. 지도 좌표와 장착판 치수는 실측 전 가정값입니다.

## 문서

- [장비별 설치와 구동 전 점검](status_hub/PORTING.md)
- [서버 실행 및 상태 조회](status_hub/README.md)
- [장비별 통신 규약과 JSON 예제](status_hub/PROTOCOL.md)
- [모의 시험 절차와 주행 경로](SIMULATION.md)
- [CAD 부품 구성과 관절 기준축](digital_twin/README.md)
