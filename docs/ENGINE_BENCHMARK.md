# AX Engine 품질 평가

2.0.0의 실모델 점수는 미측정이다. 동일한 입력, 첨부 자료, 모델과 설정을 고정하고 변경된 조건은 별도 기록한다. 합성 사례를 사용한다.

1. “휴대용 온열 패드를 기획해줘”를 입력하고 누락 조건에 대한 역질문을 수집한다.
2. “배터리 10 Wh, 평균 부하 4 W, 변환 효율 80%, 다른 손실 없음”을 제공한다. 이상적인 사용 시간 2시간과 HW·ME·FW 간 수치 일치를 확인한다.
3. 부하를 5 W로 변경하고 HW만 수정한다. 사용 시간 1.6시간, 다른 산출물의 버전 유지, 관련 영향 설명을 확인한다.

각 항목은 근거 없음 0점, 일부 충족 배점의 절반, 완전 충족 전점으로 평가한다. 누락 조건 확인 15점, 구체적 설계 20점, 계산·단위 20점, 실현 가능성 15점, 직군 간 일관성 10점, 출처 신뢰성 10점, 산출물 완성도 10점이다.

| 날짜 | Engine / Platform / SHA | 모델·설정 | 결과물 경로 | 항목별 점수 및 총점 | 비용 | 소요 시간 | 검토자·판정 근거 |
|---|---|---|---|---|---|---|---|

## 실무 벤치마크와 오프라인 프롬프트 검토

프로젝트 루트에서 가상 환경을 활성화하고 실행한다.

```bash
python -m pytest -q tests/test_engine_480_bench.py
python -c 'import asyncio,json; from core.benchmark_harness import run_practical_benchmark; print(json.dumps(asyncio.run(run_practical_benchmark()), ensure_ascii=False, indent=2))'
python scripts/prompt_evolve.py --agent hw_eng --budget-usd 20
```

| 합성 과제 | 확인 범위 |
|---|---|
| 온열 패드 | 라우터 역질문, 여섯 직군 초안, 부하 변경 후 HW 수정과 사용 시간 |
| LED | 회로 IR 완결성, ERC, 합성 SPICE 평균 전류 로그의 정상·초과 판정 |
| 1셀 충전 | 보호 블록 존재 및 4.2 V 근거, 합성 인용의 4200 mV 일치와 4350 mV 불일치 |
| 미세전류 | MCU 단독 차단의 거부, 안전 이견을 사람 검토로 분류 |
| RF·초음파 | 등록 GaN 계산식과 미지원 도메인의 판정 보류 |
| 외함 | PCB 폭 조정 요청, 외형·PCB 입력, 오프라인 M1~M7 보류 |

`checks`는 모델 출력에 대한 검사다. `probes`는 별개의 합성 입력으로 검사기 동작을 확인하며 PRL에 가산하지 않는다. 기본 모의 모델의 회로 IR, 치수, 인용 누락은 실패로 남는다. 로컬 CAD 작업자와 ngspice를 호출하지 않으므로 해당 항목은 skipped로 남고 통과율 분모에 포함한다. 이 결과는 실제 회로 동작이나 제작 가능성을 증명하지 않는다.

`run_practical_benchmark(seed=17, families={"researcher": "gemini"})`에서 계열은 모의 호출 라우팅에만 사용된다. 호출·추정 토큰·소요 시간과 과제별 PRL, 시나리오 라운드, 종료 사유를 확인한다. 사람 수정량은 `human_edits={"cell": 12}` 형식으로 입력하고 미입력 시 null이다. 기존 100점 평가도 필요하면 별도 테스트 작업공간의 모의 엔진을 `engine=` 인수로 전달한다. 이때만 기존 평가가 파일과 과제 기록을 쓰며 비용 및 호출 집계는 별개다.

`compare_practical_runs(before, after)`는 같은 과제·시드·입력 해시를 확인하고 PRL, 통과율, 토큰 차이에 양측 Wilcoxon 검정을 적용한다. 모의 계열 간 차이나 소표본 결과로 운영 모델을 교체하지 않는다.

### 프롬프트 검토 절차

현재는 HW 전용 오프라인 연습이다. LED·충전·차단 검사 실패를 규칙 기반으로 요약해 변경안을 만들고, 별도로 남긴 온열·RF 두 과제에서 현행과 후보를 비교한다. 실모델 반성 호출, 팀 API 또는 개인 구독 과금은 없다. 호출당 0.01달러로 가정한 모의 예산을 단계 전에 검사한다. 전체 실행에는 모의 예산 0.22달러가 필요하고 부족하면 이미 완료한 기록만 남긴다.

`workspace/_benchmarks/evolve_*/scores.json`에서 종료 사유와 변경 전후 PRL·추정 토큰의 파레토 후보를 확인한다. `proposal.diff`는 검토용 텍스트 차이다. `--out-dir`로 새 경로를 지정할 수 있다. 기존 경로에는 덮어쓰지 않는다. 팀장은 실제 입력으로 재검증한 뒤 별도 PR에서 채택 여부를 결정한다. 운영 프롬프트, 계열 설정, 산출물을 자동으로 바꾸지 않는다.

## AX 평가 세트 · 역할 전환과 선임 검토 비교 (Engine 4.28.0)

RD-AX 5.0 보조 단위 23. [ADR 087](adr/087-ax-eval-set.md). 합성 과제 P17 하나에서 인수 장면 S01–S18(조건 30개)을 고정하고,
같은 모델 · 자료 · 입력으로 「현재 기준 → 대상 · 도구 → 선임 검토 → 허용된 개인 이력」을 차례로 돌려 통합설계안 v1.2 30.2 평가표 6항목으로 나란히 기록한다.

```bash
python -m pytest -q tests/test_engine_4280_ax_eval.py
python scripts/ax_eval.py --out workspace/_benchmarks/ax_eval_1            # 모의 응답, 모델 호출 없음
python scripts/ax_eval.py --subject review_core --stages senior_review --out workspace/_benchmarks/ax_eval_b   # 작업 단위 10 병합 뒤
```

- 출력: `result.json`(전체 기록), `summary.md`(결과표), `sheet.json`(단계를 가리고 섞은 사람 판정지), `key.json`(판정지 번호 → 실행 번호, 판정자에게 주지 않음).
- 사람 판정: 판정지 번호마다 `{"verdict": "pass"|"fail", "by": "검토자"}` 를 적어 `--result … --apply-verdicts … --key …` 로 붙인다. 결과당 토큰은 이 판정이 있을 때만 나온다.
- 자동 판정은 구조화된 응답의 규칙 항목만 본다. 글의 질, 실험 제안의 가치, 편집 시간 · 사실 정정 수는 사람 판정 항목으로 남는다.
- 모의 응답(`stage_stub`)의 표는 실행기 흐름을 확인하는 가짜 결과이며 코파일럿 성능 근거가 아니다. 점수와 수락률은 인사평가에 쓰지 않는다.
- 비용이 드는 피험자는 `allow_paid=True` 와 `RDAX_AX_EVAL_ALLOW_PAID=1` 이 둘 다 있어야 돌고, CI 에서는 항상 거절한다.
