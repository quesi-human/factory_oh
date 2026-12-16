# 컨베이어 끝단 색상 선별

예를 들어 “파란색만 남겨 줘”를 승인하면 서버가 select 작업을 시작한다. 선별기는 요청 색상을 직접 해석하지 않고 서버가 보낸 requested_color와 실제 관측을 대조한다. 한 번에 한 블록을 투입하며 목표 한 개를 남기면 종료한다.

## PC 시험

status_hub 폴더에서 실행한다. 첫 명령은 빨강과 노랑만 밀어내고 파랑을 유지한다. 두 번째는 분류할 수 없어 서보 동작 없이 FAULT로 끝난다.

```sh
python -m pip install -r requirements-vision.txt
python end_demo.py blue red yellow blue
python end_demo.py blue gray
python -m unittest test_end_sorter
```

합성 영상과 가상 구동기를 사용한다. gpiozero를 설치하면 모의 GPIO 핀 검사도 실행한다. 모의 핀과 시간은 실물 설정에 사용하지 않는다.

## 설치 구성

라즈베리 파이에서 카메라 한 대와 GPIO를 함께 관리한다. 탑 카메라 또는 OpenCV로 읽을 수 있는 RGB-D 카메라의 컬러 스트림을 사용한다. 깊이 정보와 전용 SDK는 사용하지 않는다. 카메라가 Jetson에만 연결되어 있으면 별도의 영상 전달이 필요하다.

서버에는 한 프로세스가 conveyor와 jetson 역할로 각각 연결한다. 동일 역할의 기존 클라이언트를 동시에 실행하지 않는다. 이 프로그램은 select 전용이다. 기존 장비 다섯 개의 준비 상태가 모두 필요하다. Dobot, TurtleBot3, SO-101은 별도 연결한다.

- 벨트는 저속이 미리 설정된 드라이버의 운전 허용 신호만 켜고 끈다. 속도 설정이나 방향 전환은 포함하지 않는다.
- 위치 제어형 서보의 패들에 대비가 큰 표식을 붙인다. 원위치의 표식 영역은 블록 이동 경로 밖에 둔다. 표식이 사라진 뒤 복귀하고 끝단이 비어야 배출 성공이다.
- 벨트 정지는 출력 해제와 화면 안정성, 서보 원위치는 기준 영상과의 일치로 추정한다. 엔코더나 원점 스위치의 독립 확인은 없다. 가림, 그림자, 카메라 이동 또는 정지 화면으로 오판할 수 있다.

## 현장 보정

카메라를 고정하고 조명과 노출을 일정하게 맞춘다. 벨트 구동을 분리한 상태에서 빈 끝단과 원위치 표식을 촬영한다. 예시 설정은 복사해서 수정한다. 아래 예시는 별도 작업 폴더에 설정과 사진을 보관한다.

```sh
mkdir -p ~/sorter
cp end_sorter.example.json ~/sorter/setup.json
python end_camera.py snapshot ~/sorter/setup.json ~/sorter/empty.png
python end_camera.py snapshot ~/sorter/setup.json ~/sorter/red.png
python end_camera.py overlay ~/sorter/setup.json ~/sorter/red.png
```

red.png 촬영 전 빨강을 정지 지점에 놓는다. red-regions.png에서 영역을 확인하고 setup.json을 조정한다. 좌표는 원본 영상 왼쪽 위를 기준으로 [x, y, 폭, 높이] 픽셀이다.

| 항목 | 맞추는 기준 |
|---|---|
| camera, size | 카메라 번호와 실제 출력 해상도 |
| roi | 정지 후 블록 전체와 약간의 여백이 보이는 영역 |
| trigger | 블록 앞부분이 통과할 작은 영역. 절반 이상 변하면 벨트를 끈다. 관성 이동을 고려해 위치를 조정한다 |
| marker | 서보의 원위치 표식이 차지하는 영역. roi와 겹치지 않게 둔다 |
| change | 빈 기준 사진 대비 BGR 채널의 최대 차이 임계값 |
| empty, occupied | roi의 변화 픽셀 비율로 판정할 빈 상태 상한과 물체 감지 하한 |
| marker_home, marker_away | 표식 영역 변화 비율의 원위치 상한과 이탈 하한 |
| min_area, jitter_px | 최소 색상 면적 비율과 허용 중심점 이동량 |

같은 위치에 파랑, 초록, 노랑을 하나씩 놓고 snapshot으로 blue.png, green.png, yellow.png도 저장한다. 아래 patch 수치는 예시다. 네 사진에서 모두 블록 내부인 작은 사각형을 선택한다.

```sh
python end_camera.py calibrate ~/sorter/setup.json ~/sorter --patch 300 220 30 30
python end_camera.py check ~/sorter/calibrated.json ~/sorter/test.mp4
```

calibrate는 4색 HSV 범위를 계산하고 각 사진과 영역이 일치하면 calibrated.json을 생성한다. 다시 실행하면 그 파일을 덮어쓴다. check는 별도로 녹화한 영상에서 5프레임씩 판정한다. 정지 사진으로는 시간에 따른 안정성을 확인할 수 없다.

## GPIO 연결 전 확인

calibrated.json의 나머지 null을 실측값으로 채운다. belt_pin과 servo_pin은 BCM 번호, active_high는 드라이버의 운전 허용 극성이다. home_ms와 push_ms는 서보 원위치와 배출 위치의 PWM 펄스 폭을 밀리초로 지정한다. travel_timeout은 이송 제한, stroke_min은 편도 최소 동작 시간, stroke_timeout은 편도 제한이며 단위는 초다. 서버의 단계별 기본 제한은 30초다.

```sh
python -m pip install gpiozero==2.0.1
python server.py --fsm
```

서버와 다른 터미널에서 실행한다. 실제 출력이 활성화되는 명령이다. 드라이버의 정지 상태, 서보 가동 범위, 전원 및 별도 비상 정지 수단을 먼저 확인한다. GPIO Zero의 [출력 장치 문서](https://gpiozero.readthedocs.io/en/stable/api_output.html)와 사용 중인 보드 및 드라이버 사양을 따른다.

```sh
python end_sorter.py ~/sorter/calibrated.json --enable-motion
```

시작 시 끝단이 비고 표식이 원위치에 있어야 한다. TO_END에서 감지 후 벨트를 끈다. CLASSIFY에서 5프레임을 확인하고 EJECT 또는 KEEP 직전에 5프레임을 다시 확인한다. 대상이 달라지거나 미확정이면 정지한다. KEEP 후 목적지가 없으면 끝단에서 물체를 제거하고 빈 상태와 원위치가 5프레임 유지될 때 clear_end를 전송한다.

장애 시에는 벨트 운전 출력을 끄고 서보 PWM을 해제한다. PWM 해제가 서보의 원위치 복귀를 보장하지 않는다. 자동 재시도는 없다. 장치를 확인하고 끝단과 표식을 복원한 뒤 서버의 해당 작업을 reset하고 다시 연결한다.
