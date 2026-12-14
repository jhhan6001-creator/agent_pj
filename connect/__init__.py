"""RD-AX Connect 독립 데스크톱 클라이언트 — Windows 설치 · 시스템 트레이 · 바로가기 패키지.

공동 개발 기준서(PROJECT_CONTEXT.md) 원칙:
- 웹 대시보드는 가입·회사 로그인·관리자 승인·권한 판정·Connect 설치 파일 배포의 출발점이다.
- 개인 AI 인증은 웹 서버가 아니라 각 팀원 PC(Connect)에서 관리한다.
- Connect는 기본 브라우저로 웹 대시보드를 열며, 크롬 확장은 제외한다.
- 이 패키지(`connect/`)는 기존 `worker/`(eztem-worker)나 서버 호스팅 웹 연결과 완전히 분리된
  독립 설치형 Windows 프로그램(`RD-AX-Connect-Setup.exe`)용 트레이·바로가기·설치기 모듈이다.
"""
from __future__ import annotations

CONNECT_APP_NAME = "RD-AX Connect"
CONNECT_VERSION = "0.5.0"
