"""Engine 4.28.0: AX 평가 세트와 비교 기록 (RD-AX 5.0 보조 단위 23, ADR 087).

합성 과제 P17 하나에 인수 장면 S01–S18 을 고정하고, 같은 모델 · 자료 · 입력으로
「현재 기준 → 대상 · 도구 → 선임 검토 → 허용된 개인 이력」 단계를 차례로 돌려 30.2 평가표 6항목으로 나란히 기록한다.

- 기본 실행은 모델을 부르지 않는다(모의 응답). 실제 모델은 `allow_paid` 와 환경 변수를 둘 다 켰을 때만 붙는다.
- 자동 판정은 규칙으로 확인할 수 있는 항목만 본다. 나머지는 「사람 판정 필요」로 남긴다.
- 결과당 토큰의 분모는 사람이 유효하다고 판정한 결과 수다(v1.2 17.2). 자동 판정 통과는 분모에 넣지 않는다.
- 점수와 수락률은 인사평가에 쓰지 않는다(v1.2 30.2).
"""
from .fixture import FIXTURE, FIXTURE_VERSION, fixture_hash, reference
from .scenes import SET_VERSION, load_scenes, scenes_hash
from .judge import judge_condition, METRICS
from .subjects import (StageStub, OracleSubject, AllHoldStub, ReviewCoreSubject, CallableSubject,
                       load_review_core, REVIEW_KEYS)
from .runner import STAGES, run_eval, blind_sheet, apply_verdicts
from .report import summarize, to_markdown

__all__ = [
    "FIXTURE", "FIXTURE_VERSION", "fixture_hash", "reference", "SET_VERSION", "load_scenes", "scenes_hash",
    "judge_condition", "METRICS", "StageStub", "OracleSubject", "AllHoldStub", "ReviewCoreSubject", "CallableSubject",
    "load_review_core", "REVIEW_KEYS", "STAGES", "run_eval", "blind_sheet", "apply_verdicts", "summarize", "to_markdown",
]
