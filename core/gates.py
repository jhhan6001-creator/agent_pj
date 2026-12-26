"""Platform 4.30.0 (ADR 050) · 사람을 기다리는 자리(게이트)를 부르는 말 한 벌.

데스크 · 오늘 할 일 · 승인 대기 목록 · 코파일럿 제안 · 변경 이력이 같은 일을 같은 이름으로 적게 한다. 화면 쪽은 dashboard/src/lib/gate.ts 가
같은 말을 쓰고, tests/test_platform_4300_design.py 가 두 표가 같은지 본다. 종류는 engine.py 의 _set_gate 가 정한다.
"""
from __future__ import annotations

# what 무엇을 정하는지 · why 왜 멈췄는지 · then 정하면 무슨 일이 이어지는지
GATES: dict[str, dict[str, str]] = {
    "ppt_approval": {"what": "제안 내용", "why": "기술 검토가 끝났습니다", "then": "결과 PPT를 만듭니다"},
    "escalation": {"what": "지적이 남은 산출물", "why": "기술 검토에서 보완을 거듭했지만 지적이 남았습니다",
                   "then": "지금 결과로 다음 단계를 진행합니다"},
    "stage_input": {"what": "다음 단계 조건", "why": "AX가 다음 단계에 필요한 조건을 물었습니다", "then": "이어서 진행합니다"},
}
_ANY = {"what": "다음 단계", "why": "승인을 기다리는 작업이 있습니다", "then": "다음 단계를 진행합니다"}

# 답을 기다릴 때 무엇을 적으면 되는지. 열쇠는 engine.py 의 STAGE2 · TRADEOFF
_ASK = {
    "start_tradeoff": "바꿀 사양이나 조건을 적어 주세요. 예: 배터리를 2,000 mAh에서 1,200 mAh로 줄이고 무게는 150 g 이하",
    "start_stage2": "경영진 피드백(예산 · 일정 · 조건)을 적어 주세요. 없으면 「없음」이라고 적습니다. 예: 예산 500만원 이내, 6주 안에 시연",
}


def gate_words(kind: str) -> dict[str, str]:
    """word 는 상태 이름, act 는 여는 단추, tab 은 여는 자리다. 승인이 아니라 답을 적어 보내야 이어지는 게이트(stage_input)만 다르다."""
    if kind == "stage_input":
        how = {"word": "답변 대기", "lead": "답하면", "act": "답하기", "tab": "brief"}
    else:
        how = {"word": "승인 대기", "lead": "승인하면", "act": "검토하기", "tab": "spec"}
    return {**GATES.get(kind, _ANY), **how}


def gate_offer(name: str, kind: str) -> dict[str, str]:
    """코파일럿이 권하는 줄: 제목 · 이유 · 이름표 · 단추 · 여는 자리."""
    w = gate_words(kind)
    return {"title": f"'{name}' {w['what']} {w['word']}", "reason": f"{w['why']}. {w['lead']} {w['then']}.",
            "badge": w["word"], "cta": w["act"], "tab": w["tab"]}


def gate_question(gate: dict) -> str:
    """사람에게 묻는 말. 답이 아니라 승인을 기다리면 빈 글이다."""
    if gate.get("kind") == "stage_input":
        return _ASK.get(gate.get("stage", ""), "다음 단계에 필요한 조건을 적어 주세요.")
    return "보완할 점을 적어 주세요. 예: 예산을 1,500만원으로 줄여서 다시" if gate.get("awaiting_feedback") else ""
