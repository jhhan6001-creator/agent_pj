"""Engine 4.29.0 · 개인비서(A) · 선임 연구원(B) · 자율 연구원(C) 자동 전환 (RD-AX 5.0 작업 단위 10, ADR 090).

통합설계안 v1.2 27.2 의 우선순위 표를 규칙으로 옮겼다. 모델을 부르지 않는다(27.1: 세 역할 모두 모델 0회로 끝날 수 있다).

- 화면은 자료 범위를, 역할은 「지금 누구의 어떤 판단 · 작업이 필요한가」를 정한다. 과제 화면에서도 일정만 물으면 A 다.
- 역할은 계정의 직급 · 열람 권한을 바꾸지 않는다. 판정은 전송 때만 한다(입력 · 탭 이동 · 재선택은 판정하지 않는다).
- 수동 선택(정리만 · 깊이 검토 · 작업 맡기기)은 이번 요청에만 적용한다. 「이 방에서 유지」는 화면이 명시적으로 보낸다.
- 역할 이유는 근거 문장으로 보이고 내부 점수는 없다.
- 「알아봐야겠네」 같은 메모는 실행 지시가 아니다. C 로 바꾸지 않는다.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any, Optional

ROLE_LABEL = {"A": "개인비서", "B": "선임 연구원", "C": "자율 연구원"}
MODE_LABEL = {"auto": "자동", "A": "정리만", "B": "깊이 검토", "C": "작업 맡기기"}


@dataclass
class RoleDecision:
    role: str                 # A | B | C
    reason: str               # 사용자에게 보일 근거 문장
    rule: int                 # 27.2 우선순위(1–6). 0 = 사용자가 직접 고름
    manual: bool = False
    hold: bool = False        # 규칙 1 · 3: 영향받는 결론을 보류한다
    personal: bool = True     # 개인 맥락(최근 작업 · 개인 기억)을 근거 묶음에 넣는가 (S08)
    depth: str = "basic"      # basic | deep — 「깊이 검토」

    @property
    def label(self) -> str:
        return ROLE_LABEL[self.role]

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "label": self.label}


# 2 · 의도가 분명함
_ONLY_SUMMARY = re.compile(r"(요약만|정리만|한\s*줄로|짧게\s*정리|간단히\s*요약)")
_COUNTER = re.compile(r"(반례|허점|약점|반대\s*가설|틀린\s*(?:곳|점|부분)|놓친\s*(?:조건|것)|검증해\s*줘|따져\s*봐)")
_MAKE = re.compile(r"(비교표|표로\s*(?:만들|정리|작성)|표\s*하나|두\s*(?:파일|로그|자료)[^\n]{0,12}비교|"
                   r"(?:파일|로그|자료)\s*(?:두|세|2|3)\s*(?:개|건)[^\n]{0,8}비교|"
                   r"(?:만들어|작성해|정리해|계산해|뽑아)\s*(?:줘|주세요|줄래)|초안\s*(?:써|만들|작성))")
# 3 · 확정 직전
_FINALIZE = re.compile(r"(이대로\s*(?:진행|제출|가도|보내)|진행해도\s*(?:돼|될까|되나)|확정해도|제출해도|동결해도|승인해도)")
# 5 · 판단 · 비교 · 원인 · 대안
_JUDGE = re.compile(r"(되겠지|될까|되나요?|괜찮(?:을까|나|아)|타당|충분(?:해|할까|한가)|맞(?:아|나|을까)\s*\?|원인|왜\s|왜\?|대안|"
                    r"가능할까|갈까|버틸까|견딜까|어느\s*(?:쪽|안)이|뭐가\s*나아|판단|검토해|어떻게\s*보)")
# 6 · 조회 · 안내 · 복귀
_LOOKUP = re.compile(r"(어디(?:서|까지)|멈췄|뭐였지|하던|언제|일정|마감|몇\s*(?:개|건)|현황|알려\s*줘|찾아|어디에|보여\s*줘|열어)")
_SCHEDULE = re.compile(r"(오늘|내일|이번\s*주|다음\s*주)[^\n]{0,10}(일정|회의|약속|뭐\s*있)|일정\s*(?:알려|뭐|확인)")
_CONCEPT = re.compile(r"(?:(?:이|가|은|는)?\s*(?:무슨\s*)?뜻(?:이야|이에요|은|이|\?|$)|(?:이|가)\s*뭐(?:야|예요|지)\s*\?*$|란\s*(?:무엇|뭐)|정의(?:가|를)?\s*(?:뭐|알려))")
_MEMO = re.compile(r"(알아봐야겠|해\s*봐야겠|봐야겠네|나중에\s*(?:보자|확인))")


def decide(message: str, *, route: str = "", tab: str = "", mode: str = "auto", target: Optional[dict[str, Any]] = None,
           stop: str = "") -> RoleDecision:
    """27.2 의 순서대로 먼저 처리할 책임을 정한다.

    stop: 규칙 1 의 관측(권한 만료 · 중지 · 대상 불일치 · 원본 판 변경). 호출한 쪽이 관측한 사실만 넣는다.
    target: copilot_target.resolve 의 결과(선택 대상). changed=True 이면 원본 판이 바뀐 것이다.
    """
    m = (message or "").strip()
    target = target or {}
    concept = bool(_CONCEPT.search(m)) and not target.get("id")
    # 0 · 사용자가 직접 고른 역할 (이번 요청만)
    if mode in ("A", "B", "C"):
        return RoleDecision(mode, f"직접 고른 「{MODE_LABEL[mode]}」로 처리합니다.", 0, manual=True,
                            personal=not concept, depth="deep" if mode == "B" else "basic")
    # 1 · 권한 만료 · 중지 · 대상 불일치 · 원본 판 변경
    if stop == "denied":
        return RoleDecision("A", "고른 대상을 지금 볼 수 없어 내용 없이 안내합니다.", 1, hold=True)
    if stop == "mismatch":
        return RoleDecision("A", "질문의 대상과 고른 대상이 달라 어느 쪽인지 먼저 확인합니다.", 1, hold=True)
    if target.get("changed"):
        return RoleDecision("B", "고른 뒤 원본이 바뀌어 달라진 부분만 검토합니다.", 1, hold=True)
    # 2 · 의도가 분명함
    if _ONLY_SUMMARY.search(m):
        return RoleDecision("A", "「요약만」을 요청해 기술 검토를 붙이지 않습니다.", 2, personal=not concept)
    if _COUNTER.search(m):
        return RoleDecision("B", "반례 · 약점 검토를 요청했습니다.", 2)
    if _MEMO.search(m):
        return RoleDecision("A", "메모로 보고 실행하지 않습니다. 필요하면 「작업 맡기기」를 고르세요.", 6)
    # 3 · 확정 직전의 판단 — 화면마다 다른 근거로 본다(S17)
    if _FINALIZE.search(m):
        return RoleDecision("B", "진행 · 확정 직전이라 근거가 결론을 지지하는지 먼저 봅니다.", 3)
    # 4 · 산출물이 분명한 지시
    if _MAKE.search(m):
        return RoleDecision("C", "산출물이 분명한 작업이라 정해진 범위 안에서 만듭니다.", 4)
    # 6 · 일정 · 조회는 과제 화면에서도 A (S01 · S04). 판단 어휘보다 먼저 본다: 「오늘 일정 괜찮아?」는 일정 질문이다
    if _SCHEDULE.search(m):
        return RoleDecision("A", "일정 질문이라 지금 바로 답합니다. 하던 작업은 그대로 둡니다.", 6)
    # 5 · 판단 · 비교 · 원인 · 대안
    if _JUDGE.search(m):
        return RoleDecision("B", "판단이 필요한 질문이라 근거와 결론을 가를 확인 한 가지를 봅니다.", 5)
    if concept:
        return RoleDecision("A", "개념 질문이라 사내 기록 없이 설명합니다.", 6, personal=False)
    if _LOOKUP.search(m):
        return RoleDecision("A", "조회 · 복귀 질문이라 확인된 사실로 답합니다.", 6)
    return RoleDecision("A", "확인된 부분부터 답합니다.", 6)


def normalize_mode(value: Any) -> str:
    v = str(value or "auto")
    return v if v in MODE_LABEL else "auto"
