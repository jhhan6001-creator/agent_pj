"""Engine 4.10.0 · 한글이 깨진 AI 답변을 알아본다 (판정은 서버가 하고, 화면은 안내에만 쓴다).

배경: Windows 한글판에서 UTF-8 로 나온 답변을 CP949 로 읽으면 「기획」이 「湲고쉷」처럼 저장된다. 저장된 글자는 글꼴을 바꿔도
돌아오지 않으므로, 깨진 계획이 다음 직군의 지시로 넘어가기 전에 멈춰야 한다.

판정 방법: 의심 글자를 CP949 바이트로 되돌린 뒤 UTF-8 로 다시 읽는다. 깨진 글이면 한글이 되살아나고, 정상 한글 · 한자 · 영문 ·
단위 기호는 UTF-8 로 읽히지 않아 되살아나는 글자가 거의 없다. 되살린 글은 판정에만 쓰고 저장하거나 지시로 넘기지 않는다
(일부 바이트가 이미 사라져 원문과 같다고 볼 수 없다).
"""
from __future__ import annotations

import re
from typing import Any, Iterable

_WIDE = re.compile(r"[^\x00-\x7f]+")
_HANGUL = re.compile(r"[가-힣]")
MIN_RECOVERED = 3      # 되살아난 한글이 이보다 적으면 우연으로 본다
MIN_RATIO = 0.25       # 의심 글자 수 대비 되살아난 한글 비율
MIN_REPLACEMENT = 3    # U+FFFD(읽지 못한 글자)만으로 판정할 때의 최소 개수


def _recovered(run: str) -> int:
    raw = run.encode("cp949", errors="ignore")
    return len(_HANGUL.findall(raw.decode("utf-8", errors="ignore")))


def is_garbled(text: Any) -> bool:
    """UTF-8 답변을 다른 문자표로 읽어 깨진 글이면 True."""
    s = str(text or "")
    runs = _WIDE.findall(s)
    if not runs:
        return False
    wide = sum(len(r) for r in runs)
    lost = s.count("\ufffd")
    if lost >= MIN_REPLACEMENT and lost / wide >= 0.1:
        return True
    got = sum(_recovered(r) for r in runs)
    return got >= MIN_RECOVERED and got / wide >= MIN_RATIO


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


def garbled_in(value: Any) -> bool:
    """dict · list 안의 글 중 하나라도 깨졌으면 True (긴 정상 글에 묻히지 않게 항목별로 본다)."""
    return any(is_garbled(part) for s in _strings(value) for part in (s, *s.splitlines()))


def plan_damage(plan: dict[str, Any], request: str = "") -> dict[str, Any]:
    """저장된 실행 계획의 손상 여부. 입력 원문도 같은 모양이면 계획 탓이 아니므로 따로 알린다."""
    tasks = [str(t.get("task_id") or "") for t in plan.get("subtasks") or [] if garbled_in(t.get("instruction") or "")]
    summary = garbled_in(plan.get("intent_summary") or "")
    return {"damaged": bool(tasks or summary), "summary": summary, "task_ids": tasks,
            "request_damaged": garbled_in(request)}
