# 코어 PR 1 오류 차단 · 판정기

기준 커밋(8f087df, 실제 작업은 main 2230652)에서 다음 결함이 재현되었다. 빈 회로에 STM32G474 · EPC2051 등 기본 부품과 'ZVS Switching' · '≤ 42.0°C' 프로브가 들어갔다(H01). 12개 노드 중 10개만 남고 9개의 합성 체인 배선이 생기며 실제 연결 N10→N11이 사라졌다(H02). 충전 제어 과제에도 기본 RF 파라미터로 RF 파형이 그려졌다(H03). RD-AX가 만든 시험표에 G7:I7을 입력해 다시 올리면 측정값이 하나도 복원되지 않았다(T01). 필수 열이 없어도 PASS가 났다(T02).

결정
- 회로도: 노드 수 절단, 기본 토폴로지 치환, 합성 배선, 기본 프로브 · 접지 레일을 없앤다. 예시는 `demo_mode=True` 에서만 쓴다. 배치는 `nx.topological_generations` 계층과 2회 barycenter 정렬, 직교 배선을 쓴다. 순환 엣지는 계층 계산에서만 빼고 그림에는 남긴다. 노드가 12개를 넘으면 시트를 나누고 시트 경계 연결은 양쪽에 Off-Sheet Connector로 표기한다. 결과에 `structure_status`(complete · partial · incomplete) · `needs` · `dangling_edges` 를 돌려준다.
- 물리 모델: 새 `core/physics_models.py` 레지스트리(MODEL_RF_GAN_HB_V1, MODEL_THERMAL_FOSTER_V1, MODEL_RC_DEBOUNCE_V1, MODEL_LOAD_CUTOFF_V1, MODEL_NGSPICE_TRAN_V1)로만 그림을 만든다. 도메인 불일치 · 필수 입력 누락 · 단위 차원 불일치 · 미등록 종류이면 `not_generated` 와 누락 목록을 돌려준다. 그림에 `figure_kind` 와 모델 ID를 표기한다. 목표 효율선 · 온도 상한선은 사양에 명시된 경우에만 그린다. 근거 없는 피부 온도 추정 곡선은 뺐다.
- 시험표: 숨김 · 보호 시트 `_RDAX_META` 에 행별 원본 셀 주소 · 반복 열 · 상하한 · 최소 반복수 · 승인 여부와 기준 지문(`limit_sha256`)을 남긴다. 재업로드 시 서버가 원자료로 다시 판정하며, 기준 미승인 · 상하한 변경 · 입력칸 수식은 INDETERMINATE 로 둔다. 시트 수식은 개별 표본 기준(MIN/MAX)과 3회 미만 '반복부족'을 표시하며 H4의 열 범위 오타를 고쳤다.
- 판정기: 새 `core/lab_judge.py` 는 개별 표본 규칙과 Kleene 결합(필수 FAIL → FAIL, 그 외 미판정 · 누락 · 필수 0건 → INDETERMINATE, 전부 PASS → PASS, 기준 없는 항목은 INFO)을 쓴다. 새 `core/units.py` 는 Decimal로 단위를 바꾸고 차원이 다르면 변환하지 않는다. 채널은 완전 일치 · 정규화 일치(유일할 때) · 명시 별칭만 인정한다. TP-A/B/C 히스테리시스 에지로 FW 논리 확인과 출력 차단 실증을 분리하며, 그래프는 Min-Max envelope로 스파이크를 보존한다.

대안: 기본값을 유지하고 '예시' 표기만 붙이는 방안은 PPT · 보고서로 옮겨지면 표기가 사라지므로 제외했다. Excel 수식 결과를 그대로 신뢰하는 방안은 수식 변조 · 캐시 미갱신을 막지 못해 제외했다.

영향: 버전 번호는 바꾸지 않는다. 모의(mock) hw_eng 출력과 벤치마크 채점은 명시 파라미터 · 등록 모델 생성 여부 기준으로 맞췄다(비-RF 과제는 열 모델 사용). 외부 호출과 팀 공용 API 비용 증가는 없다. ngspice 실행은 툴체인 설치를 다루는 PR 3에서 연결한다(현재는 미설치 시 `tool_required`).

재검토 조건: 실제 시험표 재업로드에서 메타 불일치 오탐이 잦거나, 시트 분할 배치가 실제 회로에서 읽기 어렵다는 의견이 나오면 재검토한다.
