# ADR 035 · 회로 IR과 ECAD 컴파일 및 검증

## 결정

HW 엔지니어는 부품과 기호, 핀, 넷, 자극 및 측정 조건을 `rdax.topology/3` 형식으로 작성한다. 미확인 핀과 모델은 `needs`에 기록한다. JSON에서 온 값은 검증 완료 표시가 있더라도 모두 후보로 취급한다. 서버는 이 IR에서 검토용 넷리스트, 부품표, 검사 기록, 가능할 때 KiCad 회로도와 ngspice 파형을 만든다. `board.net`을 연결 기준으로 삼고 자동 배치한 회로도는 초안으로 표시한다. PCB 배치와 제작 승인은 담당자 몫이다.

기존 topology v2와 `schematic_spec` 산출물도 유지한다. `RDAX_ECAD=off`로 재시작하면 새 HW 작업도 기존 프롬프트와 그래픽 경로를 따른다. 실험 시트와 기존 시뮬레이터는 별도로 유지한다. 저장 경로는 과제별 `artifacts/ecad/<artifact_id>/`이며 다운로드는 과제 및 산출물 공개 범위를 각각 확인한다.

## 검사 기준

- `ecad.complete`와 `ecad.erc`에서 부품, 핀, 단독 넷, 극성, 전압, MCU 의존 차단을 검사한다. KiCad 라이브러리가 있는 환경에서는 선언 핀을 기호와 대조한다. 기호를 확인하지 못한 경우 해당 라이브러리 검증은 생략된다.
- SKiDL은 고정된 별도 작업자가 JSON을 읽어 실행한다. `kicad-cli sch erc`의 종료 코드 5는 위반으로 처리한다. `sch export netlist`로 다시 읽은 넷·핀 집합이 다르면 회로도에 실패를 표시하고 초안 그림을 보여 준다. KiCad 미설치 시에도 부품표와 초안 그림을 받을 수 있다.
- `config/rules/hw.yaml`에 등록된 연산만 처리한다. 디레이팅 비율은 팀 승인 대기 중이다. 정격 및 파형값이 빠지면 임의로 통과시키지 않는다.
- ngspice는 구조화된 소자, 전원, 측정식만 받아 별도 폴더에서 최대 60초 동안 실행한다. 사용자 설정 읽기를 끄고 `.print` 표를 CSV로 변환한다. 전류 측정은 직렬 0 V 전원으로 구현한다. 외부 모델은 `config/spice_models/README.md` 기준을 충족해야 한다. 모델 누락은 판정 불가다. 시뮬레이션 결과는 실측·안전 인증을 대체할 수 없다.
- 부품 조회는 기본적으로 `config/parts_approved.csv`만 쓴다. 팀장이 외부 조회를 허용하면 서버 Vault로 암호화한 JSON을 `data/parts_credentials.enc`에 둔다. `source` 값은 mouser, digikey 또는 nexar다. `auth` 객체에는 Mouser의 api_key 또는 OAuth의 client_id, client_secret을 둔다. MPN 완전 일치 결과는 공급처별로 7일간 저장한다(Mouser 응답은 저장하지 않는다, [082](082-keyless-public-sources.md)). 재고·수명 정보가 없으면 미확인으로 둔다.
- 부품과 넷은 과제별 DesignIR 노드로, 그림·부품표·시뮬레이션은 산출물별 노드로 저장한다. 후보 생성으로 기존 확인값을 덮어쓰지 않는다. Connect에서 승인한 변경은 의존 항목의 재검토 상태를 갱신한다.

## 운영 점검

1. 서버 Python 환경에서 `python -m pip install -r requirements-ecad.txt`로 SKiDL을 준비한다. KiCad 10과 기호 라이브러리를 권장한다. KiCad 9 또는 8도 탐색한다. Windows의 KiCad 설치는 관리자 승인 버튼에서만 시작한다. ngspice 44 배포본의 URL과 SHA256은 운영자가 확인 후 고정해야 자동 설치할 수 있다. (4.28.0부터 SKiDL · KiCad · ngspice는 [048](048-server-toolchain-one-button.md)의 「서버에 모두 설치」로 준비한다.)
2. `python -m pytest -q tests/test_engine_450_ecad.py tests/test_engine_450_ecad_kicad.py`를 실행한다. 도구가 빠진 시험은 건너뛰므로 실행 건수와 skip 사유를 함께 확인한다.
3. 시범 과제의 회로 탭에서 ZIP을 내려받아 새 폴더에 풀고 `board.kicad_pro`를 연다. 기호, 풋프린트, 핀 번호, NC 표시, 라벨 중첩을 대조한다. ERC를 다시 돌리고 `erc.json`과 비교한다. `kicad-cli sch export netlist -o check.net board.kicad_sch` 결과의 넷·핀별 연결이 `board.net`과 일치해야 한다.
4. 회로도를 Connect로 열어 저항 하나를 수정하고 업로드를 승인한다. 수정본 비교에서 승인 전후 후보 및 기존 부품표의 상태를 확인한다. 단일 파일 비교만 지원하며 외부 시트와 임의 경로 참조는 생략한다. PCB의 DRC 및 기판 단독 STEP·GLB 내보내기 확인은 기구물과의 간섭 검사를 보장하지 않는다.
5. 실제 부품 데이터시트 모델 호환성, 공급망 API 권한, KiCad 10의 상세 배치 품질, 사내 Windows의 프로그램 설치 및 실제 보드 동작은 별도 확인한다.
