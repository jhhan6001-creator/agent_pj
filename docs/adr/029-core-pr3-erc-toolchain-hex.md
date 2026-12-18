# ADR 029 · 하이퍼그래프 ERC · 오픈 툴체인 관리자 · GD32F310 검증 · IAR/ARM GCC 이중 .hex (코어 PR 3)

상태: 시험 적용 (병합 전)

## 결정

1. **하이퍼그래프 ERC와 독립 차단 증명** (`core/circuit_erc.py`)
   - topology v2(부품 · 핀 · 넷 이분 그래프) 하나에서 `net_signals.csv` · `pinmap.csv` · `probes.csv` · `bom_review.xlsx` · `topology*.svg` 를 함께 만든다.
   - ERC: 출력 경합, 떠 있는 입력, 전압 도메인 교차, HW 극성 · FW 활성 레벨 · 시험 트리거 불일치, 미확인 넷 표시.
   - `independent_hw_cutoff` 요구가 있으면 MCU 를 뺀 그래프에서 SIG-CHG-PRESENT → SIG-DRV-EN 경로를 찾는다. 없으면 `ERC_ERROR_NO_INDEPENDENT_CUTOFF` 로 막고, 노드 분할 최대 유량으로 최소 정점 절단을 함께 보고한다. 이는 구조적 필요조건이며 극성 · 타이밍은 실기 확인 대상이다.
   - 레이아웃: Kahn 계층 + 2회 무게중심 교차 최소화. 노드 12개 초과 시 블록별 시트로 나누고, 시트 경계 넷은 양방향 Off-Sheet Connector 로 남겨 연결 수를 보존한다. 미확인 연결은 점선과 `? 미확인` 으로만 그린다.
   - 외부 그래프 라이브러리는 추가하지 않았다.
2. **3단계 회로 모음집 파서** (`core/schematic_pdf.py`)
   - Tier 0: KiCad `.net` · IPC-D-356 · BOM(csv · xlsx) 결정적 파싱, 신뢰도 1.0.
   - Tier 1: PyMuPDF 벡터 선분. 교차점 반경 2.5pt 안에 채워진 접속점이 있을 때만 접속으로 본다. RefDes · 넷 라벨은 가장 가까운 선분 끝점에 붙이며 결과는 `extracted`(0.75~0.90)다.
   - Tier 2: 벡터가 없는 페이지는 300 DPI 국소 판독 요청만 만든다. 판독 결과는 `unconfirmed` 이며 핀 바인딩에 쓰지 않는다. Vision 호출은 이 모듈에 없다.
3. **오픈 툴체인 관리자** (`core/toolchain_manager.py`, `core/toolchain_manifest.json`)
   - 매니페스트에 있는 오픈 라이선스 툴만 설치한다. IAR 9.2 는 감지만 한다. 보드 플래시 도구는 설치 · 실행 대상에서 영구 제외한다.
   - 설치 조건: 팀장 [설치] 또는 자동 설치 정책 허용 + https 허용 호스트 + 고정 SHA256 일치. 불일치 시 받은 파일과 임시 폴더를 지우고 중단한다.
   - 매니페스트의 url · sha256 은 비워 두었다. 공식 값을 확인하지 못한 상태에서 해시를 지어내지 않기 위해서다. 팀장이 관리 화면에서 공식 주소와 해시를 고정한다.
   - 설치 위치는 `<data>/toolchains/tools/<tool_id>/<version>/` 뿐이며 전역 PATH · 레지스트리를 바꾸지 않는다. Zip-slip · 심볼릭 링크 · 장치 파일은 거부한다.
   - 툴이 없으면 가짜 성공 없이 `tool_required` 를 돌려준다.
4. **GD32F310 핀 CSP와 호스트 BMC** (`core/fw_verifier.py`, `core/mcu_catalog/gd32f310.json`)
   - 카탈로그: GD32F310xx 데이터시트 Rev1.1 기준 형번별 Flash · SRAM · 패키지 핀, 비 5V 내성 핀, SWD 핀. AF 매핑표는 수록하지 않았으며 자원 바인딩에는 `AF_MAP_UNVERIFIED` 경고를 단다. 상태는 `reference` 다.
   - 핀 CSP: 선택 패키지 밖 핀, 이중 사용, EXTI 라인 충돌, 자원 이중 사용, 비 5V 내성 핀 과전압, 미확정 핀.
   - REQ-07 상태기계 생성: SIG-CHG-PRESENT(외부 전원)만 구동 차단을 결정하고 CHG_STAT 은 판정에 쓰지 않는다. `auto_resume_policy` 가 `auto` 로 확정되기 전에는 재시작 요청이 있어야 재구동한다.
   - 호스트 BMC: 입력 32조합 × 디바운스 1~8 전 상태 BFS. P1 외부 전원 확인 시 구동 금지, P2 CHG_STAT 비간섭(비트만 뒤집은 한 걸음 결과 동일), P3 센서 고장 시 구동 금지, P4 자동 재개 금지(수동 · 미확정 정책). 위반 시 최단 반례를 낸다. UBSan 을 켜고 컴파일한다.
   - CEGAR: 반례만 수정 제안자에게 넘기며 2회 실패하면 `needs_human`.
   - 검증 배지 5단계(소스 · 핀 CSP · 호스트 BMC · 타깃 링크 · 실기)는 서로를 대신하지 않는다. 실기 항목은 실측 등록 기능 전까지 항상 false 다.
5. **이중 .hex 빌더** (`core/iar_assembler.py`, `core/arm_gcc_builder.py`)
   - 핀 · 극성 · 형번이 `verified` 가 아니면 생산 .hex 생성을 막는다(`blocked_unconfirmed_pin`).
   - 빌드는 `검증 빌드/<run_id>/` 격리 복사본에서 하며 옛 출력 폴더 · .hex · .map · .o 와 심볼릭 링크를 지운다.
   - IAR: `.ewp` 를 외부 엔티티 · 네트워크를 끈 lxml 로 읽고, 빌드 훅은 ielftool 만 허용한다. `iarbuild` → `ielftool --ihex`. 배지 「IAR 9.2 링크 성공 · 실기 미검증」.
   - ARM GCC: 카탈로그로 링커 스크립트를 만들고, 벤더 startup 이 없으면 코어 벡터 16개만 있는 최소 startup 을 쓴다. 배지 「오픈라이선스 ARM GCC 빌드 (.hex) · IAR 링크 미확인 · 실기 미검증」.
6. **Codex fw_implement 고정 경로** (`core/fw_implement.py`, `core/connect_jobs.py`)
   - FW 코드 구현은 Codex 로만 보낸다. Codex 가 로그인 · 한도 · 허용 상태가 아니면 대기하며 다른 모델로 자동 전환하지 않는다.
   - C 소스는 최상위 함수 · 형 단위로 잘라 보낸다. 응답은 키 6개 계약(path · base_sha256 · hunks · requirement_ids · tests · assumptions)을 엄격 검사하고, 프로젝트 밖 경로 · 허용 외 확장자 · 기준 해시 불일치 · 모호한 변경 위치는 거부한다.
7. **관리 화면 · API**: 관리자 콘솔 「공학 툴체인」(팀장 전용, 서버는 `role == lead` 와 `manage_users_permissions` 를 함께 확인). 상태 · 버전 확인 · 주소 고정 · 설치 · 자동 설치 정책 · 합성 소스 빌드 점검.

## 배경

마스터 프롬프트 5장의 PR 3 범위다. 실기 지적 4건(F01 다른 패키지 핀 노출, F02 빌드 훅 실행, F03 FW 구현 모델 혼용, F04 옛 산출물 혼입)과 TC01~TC04, REQ-07 합성 End-to-End 를 시험으로 고정했다.

## 대안

- networkx 사용: 신규 의존성 추가를 피하려고 직접 구현했다.
- 매니페스트에 Arm 배포 해시 수록: 시험 환경에서 공식 사이트 접근이 막혀 값을 확인하지 못했으므로 비워 두었다.
- 형식 검증기(CBMC 등): 설치 부담과 라이선스 검토가 필요하여, 상태 공간이 작은 REQ-07 에는 호스트 C 전수 탐색을 택했다.

## 영향

- 공용 API 호출 증가 없음. Codex 경로는 개인 구독(Connect)만 쓴다.
- 신규 Python 의존성 없음. 버전 표기 변경 없음.
- 시험: `tests/test_core_pr3_erc_toolchain_hex.py`. ARM GCC · 호스트 GCC 가 없는 환경에서는 실빌드 시험만 건너뛴다.

## 재검토 조건

- 실제 IAR 9.2 PC 에서 빌드 · .map 비교가 끝났을 때.
- GD32F310 AF 매핑표와 벤더 startup · 표준 라이브러리를 연결할 때.
- 실기 계측 결과를 등록하는 기능이 생길 때(실기 배지 해제 조건).
