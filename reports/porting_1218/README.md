# 장비 이식 준비 검증 · 2026-12-18

[현장 이식 절차](../../status_hub/PORTING.md) · [Windows 패키지 생성](../../status_hub/Make_Port_Kit.cmd)

| 항목 | 확인 결과 |
|---|---|
| 묶음 생성 | Windows 입력창에서 Pi 주소 127.0.0.1로 bench와 field 생성 |
| 무결성 | 역할별 ZIP 10개의 SHA-256과 생성 목록 일치 |
| 독립 실행 | 01_bench ZIP을 각각 풀고 별도 프로세스에서 Pi 서버와 가상 장비 5대 기동 |
| 재접속 | 작업 대기 중 서버 종료 후 같은 포트에서 서버 재시작, 5대 모두 ready 복귀 |
| 반복 배송 | 같은 서버에서 빨강 A 배송 10회 완료. 매회 다른 색 1개 배출 확인 |
| 중단 | 다음 배송의 DELIVER 단계에서 abort 전송 후 DELIVER/aborted 확인 |
| 관제 | Edge에서 장비 5대 ready 확인, 팀원 JSON 검증, 승인, COMPLETE / red / A 확인 |
| 실기 구동 제한 | 별도 02_field의 Pi·Jetson·Dobot·TurtleBot 모두 --enable-motion 없이 run 거부 |
| Jetson 모델 | 포장된 모델을 Windows RTX 3080으로 check. 두 기준 출력 최대 편차 0, PyTorch 최대 할당량 1,119.2 MiB |
| Magician | 모의 USB 응답으로 명령 순서와 자세 대조, 오류 프레임 거부 확인 |

## 현장에 남은 확인

통신 검증은 한 PC 내부의 루프백 시험이다. 물리 LAN 차단·복구, 실제 Magician 펌웨어와 흡착·그리퍼 동작, GPIO 출력 및 카메라 보정, SO-101 파지 유지, Jetson의 Linux GPU 잠금과 메모리, ROS 2 액션과 실제 정차 오차는 검증하지 않았다. 실물 로봇에 명령을 전송하지 않았다. 10회 시험으로 장시간 운용 안정성을 판단할 수 없다.

## 재실행

status_hub에서 python -m unittest test_field -v를 실행하면 임시 폴더에서 새 모의 패키지를 생성하고 상태 점검, 재접속, 배송 및 중단을 검사한다. 기존 배포 폴더의 파일과 키는 변경하지 않는다.
