# SO-101 이식 및 무동작 시험

기존 jetson_ai 환경에서 실행한다. SDK 패치, CUDA, PyTorch, VLM 파일은 변경하지 않는다. 처음에는 edge_test.py와 다른 GPU 작업을 종료하고 Jetson에 약 2.5 GiB의 디스크 여유를 확보한다.

## Windows에서 전송

바탕화면 final_pjt에서 PowerShell을 연다. 아래 호스트 이름으로 접속되지 않으면 Jetson에서 hostname -I로 확인한 LAN 주소를 사용한다. SSH 서버와 Windows OpenSSH 클라이언트가 필요하다.

```powershell
.\status_hub\jetson_orin\send.ps1 -Target cjw@cjw-desktop
```

로컬 .local_model/SO101_Orin_Super_FP16.zip의 해시를 검사하고 Jetson의 ~/ssafy_ws/so101_고유번호 폴더로 ZIP과 install_orin.py를 복사한다. 포트 변경은 -Port 옵션을 사용한다. USB로 옮길 때도 두 파일을 같은 새 폴더에 놓는다. 이 설치기는 2026-12-17에 만든 원본 ZIP 전용이다.

## Jetson에서 시험

jetson_ai를 활성화한 터미널에서 전송 마지막 줄에 출력된 cd 명령과 Python 명령을 실행한다. USB를 썼다면 두 파일이 있는 폴더에서 다음을 실행한다.

```bash
python -u install_orin.py
```

- environment.log에 Python 경로, L4T 릴리스 파일, GPU, PyTorch, CUDA, cuDNN, NumPy, 메모리와 FP16 연산 검사 결과를 기록한다. 로그 파일 이름으로 SDK 버전을 추정하지 않는다.
- 자식 프로세스에서만 PYTORCH_NO_CUDA_MEMORY_CACHING과 PYTHONPATH 설정을 해제한다. 현재 Python 환경에 설치된 패키지를 사용한다.
- ZIP을 검증하고 so101_fp16_v1에 푼다. 같은 폴더에서 재실행하면 기존 파일과 원본 내용을 대조한다. 변경된 파일은 덮어쓰지 않는다.
- DDIM 10과 5의 기준 출력을 검사한 뒤 각각 Pick과 Place를 30회 측정한다. 빠른 검사는 --check-only, 반복 횟수 변경은 --count 10을 쓴다.
- 각 시험 시작 전 Linux MemAvailable이 2048 MiB 미만이면 중단한다. 이 값은 보수적으로 설정한 하한이다. 실행 중 메모리 부족을 완전히 예방할 수는 없다.

## 결과 확인

results 아래 실행별 폴더에 environment.log, check10.json, check5.json, bench10.json, bench5.json과 로그가 남는다. 성공 시 summary.json에 실행한 항목을 모은다. 실패하면 해당 단계 로그를 확인한다. CUDA 검사 실패 시 environment.log와 활성 Python 경로부터 확인한다. 모델 로드 오류가 발생하면 PyTorch 빌드 및 TorchScript 호환성을 확인한다.

기존 VLM 시험은 BF16에서 37토큰 생성에 13.025초, CUDA 최대 4.039 GiB였다. 이식 시험에서는 VLM을 로드하지 않는다. 두 프로세스의 동시 운용 여부는 별도로 측정한다. over_500ms가 양수이면 기존 제어기의 제한 시간에 걸린다. 합성 입력으로 측정한 결과만으로 실물 구동을 승인하지 않는다.

[추론 입력 형식과 실물 연동 안내](README.md)
