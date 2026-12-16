# RD-AX 수동 서버 런처 1.1

Windows 서버 PC에서 기존 런처를 종료하고 새 EXE를 운영 폴더 밖에 둔다. 창이 열리면 기존 RD-AX-Production-Deploy 작업을 비활성화한다. 자동 배포 꺼짐 표시를 확인한다. 이미 시작된 배포는 강제로 종료하지 않는다. 권한 오류가 나면 작업을 등록한 Windows 계정으로 실행한다.

- [최신 서버 배포 및 켜기]를 누르면 RD-AX-Core-24H가 가리키는 agent_pj-v0.85의 환경과 저장소를 확인하고 검증된 GitHub production 커밋을 사용한다. 업데이트 시 서버가 잠시 중지된다. 작업이 없는 시간에 실행한다.
- 런처에 포함된 scripts/deploy_production.py가 첫 배포부터 줄바꿈을 검사한다. 추적 중인 일반 UTF-8 텍스트 파일의 줄바꿈 차이만 처리한다. 스테이징, 실제 내용 변경, 삭제, 미추적 파일 등은 보존하고 중단한다. 문제 파일명은 운영 logs/production-deploy.log에 기록된다.
- 서버 실행 확인 완료는 로컬 /health의 운영 상태 및 빌드 일치를 뜻한다. Slack이나 외부 연결은 별도 점검한다. RD-AX-Core-24H 장애 복구와 Connect 업데이트는 유지한다.
- GitHub의 CI와 production 브랜치 게시는 배포 후보를 준비한다. 구버전 PC에서는 새 런처를 열기 전까지 기존 자동 배포 작업이 남아 있을 수 있다. 기존 자동 배포 등록 스크립트와 예약 작업을 호출하는 과거 실행 파일은 더 이상 사용하지 않는다.

개발 PC의 agent_pj에서 scripts/launcher/build.ps1로 빌드한다. .NET Framework 4.8과 C# 컴파일러가 필요하다. 배포 코드 변경 시 내장 리소스도 다시 빌드해 EXE를 교체한다.
