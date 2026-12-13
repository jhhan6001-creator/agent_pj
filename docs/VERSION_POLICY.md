# RD-AX 버전 관리

한 저장소와 배포 파이프라인을 유지한다. [버전 원본](../core/versions.toml)은 Python 패키지에도 포함한다. 변경 영역별로 MAJOR.MINOR.PATCH를 관리한다.

| 변경 대상 | 버전 및 이력 |
|---|---|
| 대시보드, Slack 사용 흐름, 계정 연결, 운영 도구 | [Platform](CHANGELOG_PLATFORM.md) |
| 프롬프트, 라우팅, 모델 선택, 기술 검토, 지식 전달 | [AX Engine](CHANGELOG_ENGINE.md) |
| 엔진 기능과 전용 화면을 함께 추가 | 양쪽 |
| Windows 설치·기기 등록 클라이언트 | [Connect](CHANGELOG_CONNECT.md) |
| 문서·테스트만 수정 | 유지 |

1. 사용자에게 미치는 영향을 기준으로 호환성 파괴는 major, 호환 기능 추가는 minor, 오류 수정은 patch를 올린다. 하위 숫자는 0으로 초기화한다. 동일 릴리스의 작업은 한 항목으로 묶는다.
2. Platform 변경 시 pyproject.toml, dashboard/package.json과 package-lock.json의 루트 버전도 맞춘다. 기존 API의 version은 Platform을 뜻한다. Engine 단독 변경 시 패키지 버전은 유지한다.
3. PR에 변경 영역, 변경 전후 버전, 목적, 영향, 자동 및 실사용 검증 결과, 미검증 사항을 기록한다. 엔진 품질 변화는 [평가 기준](ENGINE_BENCHMARK.md)을 따른다.
4. 루트에서 python -m pytest -q를 실행한다. dashboard에서 npm ci 및 npm run build 후 dist도 함께 반영한다. 기존 CI가 패키지 버전과 번들 일치를 검사한다.

## 운영 확인

대시보드와 Slack의 봇 멘션 ‘버전’으로 실행 버전을 확인한다. /health와 /api/health는 platform_version, engine_version, build를 제공한다. build는 프로세스 시작 시 읽은 Git HEAD다. 미커밋 변경은 식별하지 못하며 Git이 없으면 null이다.

새 프로젝트와 산출물의 release 메타데이터는 최초 등록 시점에 고정한다. 외부 파일은 등록 당시 시스템 버전이며 원본 생성 도구는 author_model로 구분한다. 과거 기록에는 버전을 소급 부여하지 않는다. 산출물 자체의 수정 번호는 별도로 유지한다.
