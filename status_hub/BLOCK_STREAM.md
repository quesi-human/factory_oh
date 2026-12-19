# 카메라 연동과 컨베이어 블록 판별

저장소의 status_hub 폴더에서 `python -m pip install -r requirements-vision.txt`로 영상 처리 환경을 준비한다.

## 카메라와 Jetson

`python team_drive.py`에서 PC 카메라 번호를 입력하고 카메라 전송을 선택한다. SSH 대상과 화면에 개인정보가 없는지 확인하고 계획 요청을 누르면 새 JPEG 한 장을 보내고, 처리 후 Jetson 임시 파일을 정리한다. 선택을 해제하면 기존 test.jpg를 사용한다. 촬영 실패 시 요청을 중단한다. Jetson의 팀원 VLM 환경과 SSH 키 등록이 필요하다. 작업 계획은 모의 배송에만 사용한다.

```sh
python block_stream.py --camera 0
python block_stream.py --camera 0 --jetson user@host
python block_stream.py --video belt.mp4 --seconds 1.5 --jetson user@host
```

첫 명령은 OpenCV로 연속 판별하며 색상 상태가 바뀔 때 출력한다. 나머지는 한 장을 대상으로 Jetson에 질문한다. 모델이 명령의 의도에 따라 이미지 추론을 생략할 수도 있다. 지연 중 블록이 움직일 수 있어 응답을 모터 제어에 연결하지 않았다.

## 공개 영상 시험 · 2026-12-19

[University of Rhode Island 실험실의 Colored Blocks Sorting Machine](https://www.youtube.com/watch?v=1twQpC8uYu4) 영상에서 1280×720, 26.79초, 803프레임을 사용했다. 원본 영상은 저장소에 포함하지 않는다.

```sh
python block_stream.py --video belt.mp4 --roi 530 323 310 107
python check_sort_video.py belt.mp4
```

ROI는 왼쪽, 위, 너비, 높이 순서의 픽셀 값이다. 이 영상에서 벨트 주변의 빨간 설비와 파란 반사광을 줄이기 위해 검사 영역과 HSV 범위를 조정했다. 후보가 하나이고 블록 형태이며 같은 색이 3프레임 연속 검출되고 중심 이동이 32픽셀 이내일 때만 색을 출력한다. 현장에서는 조명과 해상도에 맞게 재보정한다.

| 시점(초) | 벨트 영역 육안 판독 | 기존 전체 화면 분류 | 영역 및 연속 판정 적용 |
|---|---|---|---|
| 1.5 | 초록 | 미확정 | 초록 |
| 4.5, 6.5 | 없음 | 미확정 | 미확정 |
| 8.8 | 파랑 | 미확정 | 파랑 |
| 12.5, 21.5, 23.5 | 없음 | 빨강 | 미확정 |
| 25.2 | 빨강 | 빨강 | 빨강 |

빈 영역에서 미확정을 일치로 세면 기존 3/8, 변경 후 8/8이다. 같은 영상으로 조정한 뒤 고른 시점의 비교이며 독립 평가가 아니다. 전체 프레임 중 초록 44, 파랑 41, 빨강 27, 미확정 691이다. 미확정에는 빈 벨트와 가림, 놓친 대상이 함께 포함된다. 한 블록이 여러 구간에서 검출될 수 있어 개수 집계에는 사용할 수 없다. 노랑은 이 영상에서 검증하지 못했다.

PC에서 OpenCV 판별을 실행했다. JPEG 전달 및 임시 파일 삭제는 모의 에이전트로 확인했다. 실제 Jetson의 VLM 응답과 현장 카메라 성능은 별도 측정이 필요하다.
