# SO-101 · Jetson Orin Nano Super 8GB

Pick과 Place를 따로 실행한다. CUDA TorchScript로 영상 인코더와 디퓨전 네트워크의 가중치를 FP16으로 유지하고 DDIM 갱신은 FP32로 계산한다. 기본값은 10단계다.

## Jetson에서 시작하기

[JetPack 6.2](https://developer.nvidia.com/embedded/jetpack-sdk-62) 기준으로 [NVIDIA 호환표](https://docs.nvidia.com/deeplearning/frameworks/install-pytorch-jetson-platform-release-notes/pytorch-jetson-rel.html)에서 설치된 JetPack과 맞는 ARM64 CUDA PyTorch 환경을 선택한다. NumPy가 필요하다. 변환한 PC의 PyTorch는 2.7.1+cu126이다. Jetson에서의 직렬화 호환성 및 속도는 아래 검사로 확인한다.

실행 ZIP을 새 폴더에 풀고 그 안에서 실행한다. Git에는 가중치가 없으므로 Git에서 실행할 때는 ZIP의 models 폴더를 복사하거나 --bundle로 경로를 지정한다.

```bash
python3 status_hub/jetson_orin/run.py check
python3 status_hub/jetson_orin/run.py bench --steps 10 --count 30 --report jetson10.json
python3 status_hub/jetson_orin/run.py bench --steps 5 --count 30 --report jetson5.json
```

세 명령은 모터와 카메라를 열지 않는다. check와 bench는 두 모델의 SHA-256과 FP16을 검사하고 고정 입력에서 기준 명령과 최대 차이가 0.1을 넘으면 중단한다. 이 값은 변환 이상을 찾기 위한 기준이다. 보고서는 새 파일명으로 저장한다.

## 녹화 입력 추론

```bash
python3 status_hub/jetson_orin/run.py infer --stage pick --input sample.npz --steps 10 > actions.json
```

NPZ에는 과거부터 현재 순으로 state (2,6) float32, front와 wrist 각각 (2,480,640,3) uint8 RGB를 담는다. 상태는 학습 당시 단위의 shoulder_pan, shoulder_lift, elbow_flex, wrist_flex, wrist_roll, gripper 순이다. infer는 선택한 모델 하나만 읽고 8×6 명령을 JSON으로 출력한다. 놓기는 --stage place를 쓴다. 매번 새 노이즈를 사용한다.

## 실물 연동

live는 기존 so101.Follower와 so101_control.Controller를 사용한다. [장비 설정](../SO101.md)에 따른 LeRobot, OpenCV, 서보 환경과 실측 설정이 추가로 필요하다. Jetson용 PyTorch와 이 의존성들의 Python 버전 호환성은 별도 확인해야 한다. 예시 설정으로 실물을 구동하지 않는다.

live는 --enable-motion과 --config가 모두 필요하다. 서버는 --host와 --port로 지정한다. 사전 시험에서 한 번이라도 500ms 이상 걸리면 연결을 중단한다. 30Hz에서 8프레임은 약 267ms다. over_chunk는 이보다 오래 걸린 횟수다. 동기 추론이므로 이 값이 0이어도 새 명령을 계산하는 동안 제어 주기가 길어질 수 있다. 실제 카메라 지연, 발열, 관절 한계와 유지 동작을 별도로 검증한다.

## PC 검증 기록

RTX 3080에서 합성 입력으로 각 단계별 30회 측정했다. 시간은 8개 명령을 한 번에 생성하는 중앙값이다. 두 모델을 올린 PyTorch 최대 할당량은 1,119.2 MiB였다. OS와 카메라를 포함한 Jetson 전체 메모리는 별도 측정해야 한다.

| DDIM | Pick | Place | 기존 FP16 대비 평균 절대 차이 | 최대 차이 |
|---|---:|---:|---:|---:|
| 10 | 95.59 ms | 97.35 ms | 0.00689 | 0.05047 |
| 5 | 55.33 ms | 53.67 ms | 0.00699 | 0.04586 |

[측정 원본](rtx3080.json). 에피소드 162~167에서 들어 올리기, 운반, 놓기 구간을 단계 수별 288프레임씩 같은 난수로 비교했다. 차이는 관절 명령 단위이며 실제 작업 성공률은 측정하지 않았다.

## PC에서 재변환

전체 저장소의 기존 [FP16 환경](../SO101_FP16.md)에서 실행한다. 출력 경로는 새 이름을 사용한다. 비교 데이터 폴더는 obs.npy, test14_front.mp4, test14_wrist.mp4를 사용한다.

```bash
python status_hub/jetson_orin/export.py FP16_ROOT NEW_BUNDLE
python status_hub/jetson_orin/compare.py --source FP16_ROOT --bundle NEW_BUNDLE --data DATA_DIR --out comparison.json
```
