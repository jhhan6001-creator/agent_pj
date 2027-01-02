"""Engine 4.29.0 · 선임 연구원(B)의 읽기 전용 검토 핵심 (RD-AX 5.0 작업 단위 10, ADR 090).

통합설계안 v1.2 28장과 통합개발기준 2.11(엔진 출력 계약)을 따른다. 아무것도 쓰지 않는다(읽기 전용).

- 출력 여섯 요소: 결정 · 근거(계산 · 승인 · 실측 · 사용자 제시 · 가정 구분) · 가장 약한 가정 · 반대 가설과 대안 ·
  결론을 가를 최소 확인(기존 자료 → 계산 → 재분석 → 새 시험) · 결정의 수명(채택 · 기각 · 보류, 근거판, 재검토 사건).
- 기본 답: 의견 한 줄 → 결정적 근거 → 다음 확인 하나. 수치 근거 없는 확률은 내지 않는다.
- 질문 선택: 미정 변수마다 허용 범위 양 끝에서 결론이 같은지 계산해, 결론이 갈리는 변수를 묻는다. 범위를 모르면 임의로 채우지 않는다.
- 자기 정정: 새 증거가 입력을 바꾸면 다시 계산해 의견을 유지 · 갱신 · 철회하고, 의존 필드가 겹치는 산출물에만 재검토를 표시한다.
- 검증된 계산기가 있는 질문(배터리 사용 일수 · 구동 시간 · 한 축 여유)은 모델 호출 없이 끝난다. 계산기가 없으면 None 을 돌려주고,
  코파일럿은 같은 출력 계약을 지시문으로 붙여 모델에 맡긴다(B_CONTRACT).

단위 23(AX 평가 세트)은 review() · revise() · pick_question() 을 그대로 불러 S02 · S05 · S10 · S16 을 판정할 수 있다.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Optional

B_CONTRACT = """\
<senior_review>지금 너는 선임 연구원(B) 역할이다. 읽기 전용으로 검토한다.
- 첫 줄에 의견 한 줄, 다음에 결정적인 근거, 마지막에 결론을 가를 다음 확인 한 가지를 쓴다. 비교표 · 계산 과정은 사용자가 펼칠 때만 길게 쓴다.
- 근거는 승인 기준 · 시료 · 측정 결과 · 계산 · 참조 사례 · 사용자 가정을 구분해 말하고, 단위 · 판 · 적용 범위가 맞는지 먼저 본다.
- 가장 비싼(틀리면 손실이 크고 되돌리기 어려운) 가정 하나를 짚고, 반대로 놓았을 때 추천이 바뀌는지 말한다. 바뀌지 않는 가정은 뒤로 미룬다.
- 확인 방법은 기존 자료 → 계산 → 재분석 → 새 시험 순으로 값싼 것부터 제안한다. 이미 있는 로그로 가를 수 있으면 시험부터 권하지 않는다.
- 근거가 없는 수치 · 확률을 지어내지 마라. 모르는 값은 비워 두고 그 값 하나만 묻는다. 현재 안이 충분하면 그렇다고 말한다.
- 새 증거가 앞선 판단의 입력을 바꾸면 앞선 의견을 분명히 거두거나 고친다. 채택만 하고 시험이 없으면 「채택, 검증 전」이다.
</senior_review>"""

DEPTHS = ("핵심만", "이유까지", "같이 배우기")


def _f(x: float, nd: int = 2) -> str:
    s = f"{x:.{nd}f}"
    return s


def _num(v: Any) -> Optional[float]:
    if isinstance(v, dict):
        v = v.get("value")
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def _src(inputs: dict[str, Any], key: str) -> str:
    v = inputs.get(key)
    return str(v.get("source") or "user") if isinstance(v, dict) else "user"


SOURCE_WORD = {"approved": "승인 기준", "measured": "실측", "calc": "계산", "reference": "참조 사례", "user": "사용자 제시",
               "assumption": "가정"}


# --------------------------------------------------------------------------- 계산기
class Calc:
    kind: str = ""
    required: tuple[str, ...] = ()
    labels: dict[str, str] = {}
    questions: dict[str, str] = {}

    def verdict(self, v: dict[str, float]) -> str:  # 질문 선택 규칙에 쓰는 결론 한 단어
        raise NotImplementedError

    def review(self, v: dict[str, float], inputs: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError


class Battery(Calc):
    """배터리 사용 일수 (28.3). 동일 전압 체계에서 배터리 쪽 전류라고 가정한다."""
    kind = "battery"
    required = ("capacity_mAh", "active_mA", "active_min_per_day", "standby_mA", "target_days")
    labels = {"capacity_mAh": "배터리 용량", "proposal_capacity_mAh": "바꾸려는 용량", "usable_capacity_mAh": "실제 사용 가능 용량",
              "active_mA": "구동 평균 전류", "active_min_per_day": "하루 구동 시간", "standby_mA": "대기 평균 전류",
              "target_days": "목표 사용 일수", "standby_floor_mA": "달성 가능한 대기 평균"}
    questions = {"standby_mA": "대기 평균 전류가 주기적인 깨어남까지 포함한 장시간 평균인가요, 특정 순간의 표시값인가요?",
                 "active_mA": "구동 평균 전류는 실제 사용 부하에서 잰 값인가요?",
                 "active_min_per_day": "하루에 몇 번, 회당 몇 분 쓰는 조건인가요?",
                 "capacity_mAh": "배터리 용량(mAh)은 얼마인가요?", "target_days": "목표는 한 번 충전으로 며칠인가요?",
                 "usable_capacity_mAh": "명목 용량 중 실제로 쓸 수 있는 용량은 얼마인가요?"}

    @staticmethod
    def _usable(v: dict[str, float], cap: float) -> float:
        u = v.get("usable_capacity_mAh")
        if u is not None and v.get("capacity_mAh"):
            return cap * u / v["capacity_mAh"]  # 같은 비율로 본다
        return cap

    def days(self, v: dict[str, float], cap: Optional[float] = None, standby: Optional[float] = None) -> float:
        cap = v["capacity_mAh"] if cap is None else cap
        sb = v["standby_mA"] if standby is None else standby
        ah = v["active_min_per_day"] / 60.0
        daily = v["active_mA"] * ah + sb * (24 - ah)
        return self._usable(v, cap) / daily if daily > 0 else float("inf")

    def verdict(self, v: dict[str, float]) -> str:
        cap = v.get("proposal_capacity_mAh") or v["capacity_mAh"]
        return "충족" if self.days(v, cap) >= v["target_days"] else "미달"

    def review(self, v: dict[str, float], inputs: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
        ah = v["active_min_per_day"] / 60.0
        cap, target = v["capacity_mAh"], v["target_days"]
        prop = v.get("proposal_capacity_mAh")
        usable = self._usable(v, cap)
        d_act = v["active_mA"] * ah
        d_sb = v["standby_mA"] * (24 - ah)
        daily = d_act + d_sb
        days_now = usable / daily
        share = d_sb / daily
        boundary = (usable / target - d_act) / (24 - ah)
        need_cap = target * daily * (cap / usable)
        calc: dict[str, Any] = {"daily_active_mAh": round(d_act, 2), "daily_standby_mAh": round(d_sb, 2),
                                "daily_total_mAh": round(daily, 2), "days_current": round(days_now, 1),
                                "standby_share": round(share, 2), "boundary_standby_mA": round(boundary, 3),
                                "needed_capacity_mAh": round(need_cap, 1), "daily_budget_mAh": round(usable / target, 2)}
        mins = v["active_min_per_day"]
        ev = [
            {"kind": "calc", "text": f"하루 구동 {v['active_mA']:g} × {mins:g}/60 ≈ {_f(d_act)}mAh"},
            {"kind": "calc", "text": f"하루 대기 {v['standby_mA']:g} × (24 − {mins:g}/60) ≈ {_f(d_sb)}mAh"},
            {"kind": "calc", "text": f"현재 설계 {usable:g} ÷ {_f(daily)} ≈ {days_now:.1f}일"},
        ]
        if prop:
            dp = self._usable(v, prop) / daily
            calc["days_proposal"] = round(dp, 1)
            ev.append({"kind": "calc", "text": f"원안 · 용량 변경 {self._usable(v, prop):g} ÷ {_f(daily)} ≈ {dp:.1f}일"})
        ev.append({"kind": "calc", "text": f"판단이 바뀌는 대기 평균 (({usable:g}/{target:g}) − {_f(d_act)}) ÷ (24 − {mins:g}/60) ≈ {boundary:.3f}mA"})
        for k in ("active_mA", "standby_mA", "capacity_mAh", "active_min_per_day"):
            ev.append({"kind": _src(inputs, k), "text": f"{self.labels[k]} {v[k]:g}{'mAh' if k == 'capacity_mAh' else '분/일' if k == 'active_min_per_day' else 'mA'}"})
        ev.append({"kind": "assumption", "text": "표의 용량은 모두 사용 가능하다고 가정 · 노화 · 온도 · 차단 전압 미포함"
                   if v.get("usable_capacity_mAh") is None else f"실제 사용 가능 용량 {v['usable_capacity_mAh']:g}mAh 반영"})

        kind_known = str(case.get("standby_kind") or inputs.get("standby_kind") or "")
        floor = v.get("standby_floor_mA")
        consider = prop or cap
        days_consider = self._usable(v, consider) / daily
        alt = None
        if days_consider >= target:
            rec = "meets"
            opinion = (f"이 조건이면 {consider:g}mAh로 계산상 약 {days_consider:.1f}일이라 목표 {target:g}일을 충족합니다. "
                       "실측으로 확인하기 전까지는 계산상 결론입니다.")
            weakest = f"{self.labels['standby_mA']} {v['standby_mA']:g}mA" if share >= 0.3 else f"{self.labels['active_mA']} {v['active_mA']:g}mA"
            check = "기존 사용 로그에서 같은 조건의 하루 소모량을 확인"
        elif boundary <= 0:
            rec = "active_load"
            opinion = (f"구동만으로 하루 {_f(d_act)}mAh를 써서 {usable:g}mAh의 하루 예산 {_f(usable / target)}mAh를 넘습니다. "
                       "대기 전류만 줄여서는 목표에 닿지 않으니 구동 부하와 용량을 다시 봐야 합니다.")
            weakest = f"{self.labels['active_mA']} {v['active_mA']:g}mA"
            check = "구동 부하 조건과 필요한 용량을 같은 기준으로 다시 비교"
            calc["required_capacity_note"] = f"현재 조건에서 {target:g}일에 필요한 이론상 용량 약 {need_cap:.1f}mAh"
        else:
            if floor is not None:
                best_now = self.days(v, cap, standby=floor)
                calc["days_with_floor"] = round(best_now, 1)
                if best_now >= target:
                    rec = "standby_first"
                    opinion = (f"대기 평균을 {floor:g}mA로 낮추면 {cap:g}mAh로 약 {best_now:.1f}일입니다. "
                               "용량은 그대로 두고 대기 개선안을 먼저 시험하겠습니다.")
                    check = "동작 누락 · 응답 지연과 실제 사용 가능 용량을 함께 확인"
                else:
                    both = self.days(v, prop, standby=floor) if prop else None
                    rec = "capacity_and_standby" if both and both >= target else "active_load"
                    calc["days_both"] = round(both, 1) if both else None
                    opinion = (f"대기 평균 {floor:g}mA로도 {cap:g}mAh는 약 {best_now:.1f}일이라 대기 개선만으로 부족합니다."
                               + (f" {prop:g}mAh와 함께 바꾸면 약 {both:.1f}일이므로 두 변경의 비용을 비교하겠습니다." if both and both >= target
                                  else " 구동 부하와 용량을 함께 다시 봐야 합니다."))
                    check = "용량 변경과 대기 개선 각각의 비용 · 일정 비교"
            else:
                rec = "standby_first" if share >= 0.3 else "capacity_and_standby"
                head = (f"이 조건이면 {prop:g}mAh로 바꿔도 계산상 약 {days_consider:.1f}일입니다." if prop
                        else f"이 조건이면 {cap:g}mAh로 계산상 약 {days_now:.1f}일로 목표 {target:g}일에 못 미칩니다.")
                opinion = head + f" 하루 소모량의 약 {round(share * 100)}%가 대기 중에 나갑니다." + (
                    " 케이스를 바꾸기 전에 실제 대기 구간의 평균 전류부터 확인해 보겠습니다." if share >= 0.3
                    else " 용량과 구동 부하를 함께 보겠습니다.")
                check = "기존 로그에서 대기 구간(주기적 깨어남 포함)의 장시간 평균 전류 확인"
            weakest = f"{self.labels['standby_mA']} {v['standby_mA']:g}mA가 장시간 평균이라는 가정"
            alt = {"text": f"대기 평균이 {boundary:.3f}mA 이하이면 현재 {cap:g}mAh로도 {target:g}일을 맞출 수 있습니다(이론상 상한, 양산 여유 별도).",
                   "status": "가능성 후보 · 달성 미확인"}
        key = ev[0]["text"] if rec == "active_load" else ev[1]["text"] if rec in ("standby_first", "capacity_and_standby") else ev[2]["text"]
        lo = (case.get("ranges") or {}).get("standby_mA")
        if lo and isinstance(lo, (list, tuple)) and lo:
            p = self.days(v, cap, standby=float(lo[0]))
            calc["projection"] = {"standby_mA": float(lo[0]), "days": round(p, 1), "meets": p >= target}
        question = None
        if rec in ("standby_first", "capacity_and_standby") and kind_known != "long_average" and floor is None:
            question = self.questions["standby_mA"]
        return {"recommendation": rec, "opinion": opinion, "evidence": ev, "weakest_assumption": weakest, "alternative": alt,
                "min_check": {"step": "기존 자료", "what": check, "fixed": "보드 · 펌웨어 · 계측 위치가 같은 로그",
                              "observe": "대기 구간 평균 전류(mA)와 지속 시간"},
                "question": question, "calc": calc, "key": key,
                "reopen_on": ["대기 평균 전류 실측", "구동 평균 전류 정정", "사용 가능 용량 확인", "사용 조건 변경"],
                "buttons": ["소모량 근거", "기존 로그로 검토", "다른 사용 조건 입력"]}


class Runtime(Calc):
    """에너지 · 효율 · 부하로 구동 시간 (통합개발기준 S16 온열 패드)."""
    kind = "runtime"
    required = ("energy_Wh", "efficiency", "load_W")
    labels = {"energy_Wh": "배터리 에너지", "efficiency": "변환 효율", "load_W": "부하 전력", "target_h": "목표 구동 시간"}
    questions = {"load_W": "부하 전력은 실사용 평균인가요, 최대값인가요?", "efficiency": "변환 효율은 측정값인가요?",
                 "energy_Wh": "배터리 에너지(Wh)는 얼마인가요?"}

    def hours(self, v: dict[str, float]) -> float:
        eff = v["efficiency"] / 100.0 if v["efficiency"] > 1 else v["efficiency"]
        return v["energy_Wh"] * eff / v["load_W"]

    def verdict(self, v: dict[str, float]) -> str:
        t = v.get("target_h")
        return "판정 없음" if t is None else ("충족" if self.hours(v) >= t else "미달")

    def review(self, v: dict[str, float], inputs: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
        h = self.hours(v)
        eff = v["efficiency"] / 100.0 if v["efficiency"] > 1 else v["efficiency"]
        t = v.get("target_h")
        ev = [{"kind": "calc", "text": f"{v['energy_Wh']:g}Wh × {round(eff * 100):g}% ÷ {v['load_W']:g}W ≈ {h:.2f}시간"}]
        for k in ("energy_Wh", "efficiency", "load_W"):
            ev.append({"kind": _src(inputs, k), "text": f"{self.labels[k]} {v[k]:g}"})
        if t is None:
            rec, opinion = "info", f"이 조건이면 계산상 약 {h:.1f}시간 구동합니다."
        elif h >= t:
            rec, opinion = "meets", f"이 조건이면 계산상 약 {h:.1f}시간이라 목표 {t:g}시간을 충족합니다."
        else:
            rec, opinion = "short", f"이 조건이면 계산상 약 {h:.1f}시간이라 목표 {t:g}시간에 못 미칩니다."
        return {"recommendation": rec, "opinion": opinion, "evidence": ev,
                "weakest_assumption": f"{self.labels['load_W']} {v['load_W']:g}W가 실사용 평균이라는 가정", "alternative": None,
                "min_check": {"step": "기존 자료", "what": "실사용 부하 전력 로그 확인", "fixed": "같은 배터리 · 같은 온도 조건",
                              "observe": "평균 부하 전력(W)"},
                "question": None, "calc": {"hours": round(h, 2)},
                "reopen_on": ["부하 전력 변경", "배터리 에너지 변경", "효율 실측"], "buttons": ["계산 근거"]}


class Clearance(Calc):
    """한 축의 개구 여유 (개선안 6.4 · 통합개발기준 S10). 평면 결과를 회전 · Z축 · 실물로 넓히지 않는다."""
    kind = "clearance"
    required = ("opening_w", "insert_w", "shift_needed", "shift_done", "min_clear")
    labels = {"opening_w": "개구 폭", "insert_w": "삽입 폭", "shift_needed": "부품 중심 이동량", "shift_done": "현재 개구 중심 이동량",
              "tolerance": "공차 합", "min_clear": "최소 여유"}
    questions = {"tolerance": "이 축의 공차 합은 몇 mm인가요?", "min_clear": "적용할 최소 여유 기준은 몇 mm인가요?"}

    def verdict(self, v: dict[str, float]) -> str:
        if v.get("tolerance") is None:
            return "판정 보류"
        half = (v["opening_w"] - v["insert_w"]) / 2
        worst = half - abs(v["shift_needed"] - v["shift_done"]) - v["tolerance"]
        return "충족" if worst >= v["min_clear"] else "미달"

    def review(self, v: dict[str, float], inputs: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
        axis = str(case.get("axis") or inputs.get("axis") or "X")
        half = (v["opening_w"] - v["insert_w"]) / 2
        off = abs(v["shift_needed"] - v["shift_done"])
        nominal = half - off
        ev = [{"kind": "calc", "text": f"남은 중심 편차 {v['shift_needed']:.2f} − {v['shift_done']:.2f} = {off:.2f}mm"},
              {"kind": "calc", "text": f"좁은 쪽 명목 여유 ({v['opening_w']:.2f} − {v['insert_w']:.2f}) ÷ 2 − {off:.2f} = {nominal:.2f}mm"}]
        calc: dict[str, Any] = {"center_offset_mm": round(off, 2), "nominal_mm": round(nominal, 2)}
        tol = v.get("tolerance")
        if tol is None:
            return {"recommendation": "hold", "verdict_override": "판정 보류",
                    "opinion": (f"{axis} 방향 명목 여유는 {nominal:.2f}mm입니다. 공차가 없어 최종 적합 여부는 판단하지 않았습니다."),
                    "evidence": ev, "weakest_assumption": "공차 합을 모름", "alternative": None,
                    "min_check": {"step": "기존 자료", "what": "이 축의 공차 합 확인", "fixed": "같은 축 · 같은 단위",
                                  "observe": "공차 합(mm)"},
                    "question": self.questions["tolerance"], "calc": calc,
                    "reopen_on": ["공차 확인", "개구 · 부품 위치 변경"], "buttons": ["공차 입력"]}
        worst = nominal - tol
        aligned = half - tol
        short = v["min_clear"] - worst
        calc.update(worst_mm=round(worst, 2), shortfall_mm=round(max(short, 0), 2), aligned_worst_mm=round(aligned, 2),
                    aligned_margin_mm=round(aligned - v["min_clear"], 2), move_mm=round(off, 2))
        ev.append({"kind": "calc", "text": f"최악 여유 {nominal:.2f} − {tol:.2f} = {worst:.2f}mm"})
        ev.append({"kind": "calc", "text": f"중심 정렬안 · 현재에서 {off:.2f}mm 추가 이동 → 최악 여유 {aligned:.2f}mm"})
        for k in ("tolerance", "min_clear"):
            ev.append({"kind": _src(inputs, k), "text": f"{self.labels[k]} {v[k]:.2f}mm"})
        if worst >= v["min_clear"]:
            rec = "keep"
            opinion = f"지금 안은 {axis} 방향 최악 여유가 {worst:.2f}mm로 기준 {v['min_clear']:.2f}mm를 만족합니다. 벽 두께는 별도로 확인해야 합니다."
            alt = None
        else:
            rec = "align"
            opinion = (f"지금 안은 {axis} 방향 여유가 {short:.2f}mm 부족합니다. 이미 {v['shift_done']:.2f}mm 옮겨서, 현재 위치에서 "
                       f"{off:.2f}mm 더 움직이면 중심이 맞습니다. 이 경우 공차를 반영한 여유는 {aligned:.2f}mm입니다. 벽 두께는 별도로 확인해야 합니다.")
            alt = {"text": f"중심 정렬안: {off:.2f}mm 추가 이동, 최악 여유 {aligned:.2f}mm", "status": "이 축 기준. 벽 두께 · 다른 방향 · 조립성 별도"}
        return {"recommendation": rec, "opinion": opinion, "evidence": ev,
                "weakest_assumption": "두 도면의 축 · 단위가 같다는 가정", "alternative": alt,
                "min_check": {"step": "계산", "what": "현재안과 정렬안을 같은 축에서 비교", "fixed": "같은 기준면 · 같은 단위",
                              "observe": "최악 여유(mm)"},
                "question": None, "calc": calc, "reopen_on": ["개구 · 부품 위치 변경", "공차 변경", "기준면 변경"],
                "buttons": ["현재와 정렬안 비교", "기구 담당자에게 검토 요청"]}


CALCS: dict[str, Calc] = {c.kind: c for c in (Battery(), Runtime(), Clearance())}


# --------------------------------------------------------------------------- 공통 절차
def _values(calc: Calc, inputs: dict[str, Any]) -> dict[str, float]:
    out: dict[str, float] = {}
    for k in calc.labels:
        n = _num(inputs.get(k))
        if n is not None:
            out[k] = n
    return out


def _conditions_match(case: dict[str, Any]) -> tuple[bool, list[str]]:
    """비교한 근거의 시료 · 판 · 측정 위치가 같은가. 다르면 다른 키를 돌려준다."""
    conds = [c for c in (case.get("conditions") or []) if isinstance(c, dict)]
    if len(conds) < 2:
        return True, []
    keys = sorted({k for c in conds for k in c})
    diff = [k for k in keys if len({str(c.get(k, "")) for c in conds}) > 1]
    return not diff, diff


def pick_question(kind: str, inputs: dict[str, Any], ranges: dict[str, Any], checkable: tuple[str, ...] = ()) -> Optional[dict[str, Any]]:
    """질문을 하나만 고르는 규칙(28.2). 범위 양 끝(단조성이 없을 수 있으면 가운데도)에서 결론이 갈리는 변수를 고른다.
    여럿이면 지금 자료로 확인할 수 있는 것(checkable) → 결론 폭이 큰 것 순. 범위가 없는 변수는 채우지 않는다."""
    calc = CALCS.get(kind)
    if calc is None:
        return None
    base = _values(calc, inputs)
    flips: list[tuple[int, float, str, dict[str, str]]] = []
    for var, rng in (ranges or {}).items():
        if not (isinstance(rng, (list, tuple)) and len(rng) == 2):
            continue
        lo, hi = float(rng[0]), float(rng[1])
        ends: dict[str, str] = {}
        for x in (lo, (lo + hi) / 2, hi):
            trial = {**base, var: x}
            if any(k not in trial for k in calc.required if k != "tolerance"):
                break
            try:
                ends[_f(x, 3)] = calc.verdict(trial)
            except (KeyError, ZeroDivisionError):
                break
        if len(set(ends.values())) > 1:
            flips.append((0 if var in checkable else 1, -(hi - lo) / (abs(hi) + abs(lo) or 1), var, ends))
    if not flips:
        return None
    flips.sort()
    _, _, var, ends = flips[0]
    return {"variable": var, "label": calc.labels.get(var, var), "ends": ends,
            "question": calc.questions.get(var) or f"{calc.labels.get(var, var)} 값을 확인할 수 있을까요?"}


def review(case: dict[str, Any]) -> dict[str, Any]:
    """B 의 읽기 전용 검토 한 건. case = {kind, inputs, ranges?, conditions?, checkable?, basis_rev?, depth?, outputs?}.
    모델을 부르지 않는다(model_calls=0). 알 수 없는 kind 는 supported=False."""
    if "kind" not in case and ("question" in case or "facts" in case):  # 단위 23 평가 세트 입력 형식
        return review_eval(case)
    kind = str(case.get("kind") or "")
    calc = CALCS.get(kind)
    inputs = dict(case.get("inputs") or {})
    if calc is None:
        return {"kind": kind, "supported": False, "model_calls": 0}
    v = _values(calc, inputs)
    basis = str(case.get("basis_rev") or "")
    missing = [k for k in calc.required if k not in v]
    ok_cond, diff = _conditions_match(case)
    life_base = {"basis_rev": basis, "reopen_on": []}
    if missing:
        first = missing[0]
        out = {"recommendation": "hold", "verdict": "판정 보류",
               "opinion": f"계산에 필요한 {calc.labels[first]} 값이 없어 판단을 보류합니다. 임의로 채우지 않았습니다.",
               "evidence": [{"kind": _src(inputs, k), "text": f"{calc.labels[k]} {v[k]:g}"} for k in v],
               "weakest_assumption": "", "alternative": None,
               "min_check": {"step": "기존 자료", "what": f"{calc.labels[first]} 확인", "fixed": "", "observe": calc.labels[first]},
               "question": calc.questions.get(first) or f"{calc.labels[first]}은(는) 얼마인가요?", "calc": {},
               "reopen_on": [f"{calc.labels[k]} 확인" for k in missing], "buttons": []}
    elif not ok_cond:
        out = calc.review(v, inputs, case)
        out.update(recommendation="hold", verdict_override="판정 보류",
                   opinion=f"비교한 근거의 {', '.join(diff)} 조건이 달라 개선 효과와 원인을 확정하지 않았습니다. 비교 가능한 값만 봅니다.",
                   question=None, alternative=None)
    else:
        out = calc.review(v, inputs, case)
    verdict = out.pop("verdict_override", None) or out.get("verdict") or (
        "판정 보류" if missing else calc.verdict(v))
    q = pick_question(kind, inputs, case.get("ranges") or {}, tuple(case.get("checkable") or ())) if not missing else None
    if q and not out.get("question"):
        out["question"] = q["question"]
    status = {"meets": "조건부 · 실측 전", "keep": "유지 · 실측 전", "hold": "보류", "info": "정보"}.get(out["recommendation"], "보류")
    res = {
        "kind": kind, "supported": True, "role": "B", "model_calls": 0, "read_only": True,
        "decision": str(case.get("decision") or ""),
        "verdict": verdict, "recommendation": out["recommendation"], "opinion": out["opinion"],
        "evidence": out["evidence"], "weakest_assumption": out["weakest_assumption"], "alternative": out["alternative"],
        "min_check": out["min_check"], "question": out.get("question"), "question_rule": q,
        "life": {**life_base, "status": status, "uncertainty": missing or ([out["weakest_assumption"]] if out["weakest_assumption"] else []),
                 "reopen_on": out["reopen_on"]},
        "depends_on": sorted(calc.labels), "calc": out["calc"], "missing": missing,
        "inputs": {k: v[k] for k in v}, "buttons": out.get("buttons", []),
        "conditions_differ": diff, "key": out.get("key") or "",
    }
    res["text"] = render(res, str(case.get("depth") or "핵심만"))
    return res


def render(r: dict[str, Any], depth: str = "핵심만") -> str:
    """의견 한 줄 → 결정적 근거 → 다음 확인 하나. 「이유까지 · 같이 배우기」는 계산 근거를 더 보인다."""
    if not r.get("supported"):
        return ""
    lines = [r["opinion"]]
    calcs = [e["text"] for e in r.get("evidence", []) if e.get("kind") == "calc"]
    if depth in ("이유까지", "같이 배우기"):
        lines += [f"- {t}" for t in calcs]
        if r.get("weakest_assumption"):
            lines.append(f"가장 약한 가정: {r['weakest_assumption']}")
    elif calcs:
        lines.append(f"근거: {r.get('key') or (calcs[-1] if r['kind'] != 'clearance' else calcs[min(len(calcs) - 1, 2)])}")
    nxt = r.get("question") or (r.get("min_check") or {}).get("what")
    if nxt:
        lines.append(("확인할 것: " if not r.get("question") else "") + nxt)
    if depth == "같이 배우기" and r["kind"] == "battery":
        lines.append("주기적으로 깨어나는 동작이 대기 평균을 키우는 흔한 원인입니다. 로그에서 깨어나는 간격과 그때 전류를 보면 됩니다.")
    return "\n".join(lines)


def revise(prior: dict[str, Any], changes: dict[str, Any], *, case: Optional[dict[str, Any]] = None,
           outputs: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    """자기 정정(28.3 결과 표 · 통합개발기준 2.7 판단 근거 추적). prior 는 review() 결과.
    바뀐 입력이 prior 의 의존 필드와 겹칠 때만 다시 계산한다. 의견이 바뀌면 분명히 거둔다.
    outputs = [{id, depends_on:[...]}] 중 바뀐 필드와 겹치는 것에만 재검토를 표시한다(무관한 산출물은 유지)."""
    case = dict(case or {})
    kind = prior.get("kind") or case.get("kind")
    inputs = {**(prior.get("inputs") or {}), **(case.get("inputs") or {})}
    changed = sorted(k for k, val in (changes or {}).items() if _num(val) != _num(inputs.get(k)) or k not in inputs)
    deps = set(prior.get("depends_on") or [])
    hit = [k for k in changed if k in deps]
    affected = [o.get("id") for o in (outputs or []) if set(o.get("depends_on") or []) & set(changed)]
    kept = [o.get("id") for o in (outputs or []) if o.get("id") not in affected]
    if not hit:
        return {"status": "유지", "reviewed": False, "changed": changed, "withdrawn": [], "affected": affected, "kept": kept,
                "note": "바뀐 값이 이 판단의 근거가 아니라 다시 검토하지 않았습니다.", "review": prior}
    new_inputs = {**inputs, **{k: changes[k] for k in changes}}
    ranges = case.get("ranges") or ((prior.get("calc") or {}).get("projection") and
                                    {"standby_mA": [prior["calc"]["projection"]["standby_mA"], prior["inputs"].get("standby_mA", 0)]}) or {}
    new = review({**case, "kind": kind, "inputs": new_inputs, "ranges": ranges})
    withdrawn: list[str] = []
    if new["recommendation"] != prior.get("recommendation"):
        withdrawn.append(f"앞선 의견을 거둡니다: {prior.get('opinion', '')[:80]}")
    pp = (prior.get("calc") or {}).get("projection")
    np_ = (new.get("calc") or {}).get("projection")
    if pp and np_ and pp.get("meets") and not np_.get("meets"):
        withdrawn.append(f"이전 전망(약 {pp['days']}일)의 적용을 중단합니다. 같은 가정에서 지금은 약 {np_['days']}일입니다.")
    status = "철회" if withdrawn else ("갱신" if new["verdict"] != prior.get("verdict") or new["calc"] != prior.get("calc") else "유지")
    new["life"]["status"] = "재검토 후 " + new["life"]["status"] if status != "유지" else new["life"]["status"]
    return {"status": status, "reviewed": True, "changed": changed, "withdrawn": withdrawn, "affected": affected, "kept": kept,
            "review": new, "note": "과거 결과를 새 판에 그대로 적용하지 않았습니다."}


# --------------------------------------------------------------------------- 대화 글에서 계산기 입력 찾기
_N = r"(\d+(?:\.\d+)?)"


def _last(pattern: str, text: str) -> Optional[float]:
    found = re.findall(pattern, text)
    if not found:
        return None
    x = found[-1]
    return float(x if isinstance(x, str) else next(y for y in x if y))


def parse(message: str, context: str = "") -> Optional[tuple[str, dict[str, Any], dict[str, Any]]]:
    """(kind, inputs, extra). 사용자가 적은 수치만 쓴다. 질문(message)의 값이 맥락(context: 고른 문단 · 앞 질문)보다 우선이다."""
    msg = message or ""
    full = f"{context}\n{msg}"
    if re.search(r"mAh", full) and re.search(r"(일|주|갈까|버틸|가나|되겠|될까|충전)", full):
        inputs: dict[str, Any] = {}
        pair = re.search(_N + r"\s*(?:mAh)?\s*(?:에서|→|->)\s*" + _N + r"\s*mAh", full)
        caps_msg = [float(x) for x in re.findall(_N + r"\s*mAh", msg)]
        caps_ctx = [float(x) for x in re.findall(_N + r"\s*mAh", context or "")]
        if pair:
            inputs["capacity_mAh"], inputs["proposal_capacity_mAh"] = float(pair.group(1)), float(pair.group(2))
        elif caps_msg and caps_ctx and caps_msg[-1] != caps_ctx[0]:
            inputs["capacity_mAh"], inputs["proposal_capacity_mAh"] = caps_ctx[0], caps_msg[-1]
        elif caps_msg or caps_ctx:
            inputs["capacity_mAh"] = (caps_msg or caps_ctx)[-1]
        u = _last(r"(?:사용\s*가능(?:한)?\s*용량|실제\s*용량)[^\d]{0,8}" + _N, full)
        if u is not None:
            inputs["usable_capacity_mAh"] = u
        a = _last(r"구동[^\d\n]{0,8}" + _N + r"\s*mA(?!h)", full)
        s = _last(r"(?:대기|나머지\s*시간)[^\d\n]{0,8}" + _N + r"\s*mA(?!h)", full)
        if a is not None:
            inputs["active_mA"] = a
        if s is not None:
            inputs["standby_mA"] = s
        m = re.search(r"하루\s*" + _N + r"\s*분씩\s*" + _N + r"\s*회", full) or re.search(r"하루\s*" + _N + r"\s*회[^\d\n]{0,6}?(?:회당\s*)?" + _N + r"\s*분", full)
        if m:
            x, y = float(m.group(1)), float(m.group(2))
            inputs["active_min_per_day"] = x * y
        else:
            one = _last(r"하루\s*" + _N + r"\s*분", full)
            if one is not None:
                inputs["active_min_per_day"] = one
        w = re.findall(_N + r"\s*주", msg) or re.findall(_N + r"\s*주", context or "")
        d = re.findall(_N + r"\s*일(?=\s*(?:이상|간|을|가|은|동안|\?|$|,|\.|\s))", msg) or re.findall(_N + r"\s*일(?=\s*(?:이상|간|을|가|은|동안|\?|$|,|\.|\s))", context or "")
        if w:
            inputs["target_days"] = float(w[-1]) * 7
        elif d:
            inputs["target_days"] = float(d[-1])
        extra = {"standby_kind": "long_average"} if re.search(r"장시간\s*평균", full) else {}
        return "battery", inputs, extra
    if re.search(r"Wh", full) and re.search(r"\d\s*W(?!h)", full):
        inputs = {}
        e = _last(_N + r"\s*Wh", full)
        eff = _last(r"효율[^\d\n]{0,4}" + _N + r"\s*%", full) or _last(_N + r"\s*%", full)
        load = _last(r"부하[^\d\n]{0,6}" + _N + r"\s*W(?!h)", msg) or _last(r"부하[^\d\n]{0,6}" + _N + r"\s*W(?!h)", full) \
            or _last(_N + r"\s*W(?!h)", full)
        t = _last(_N + r"\s*시간", full)
        for k, val in (("energy_Wh", e), ("efficiency", eff), ("load_W", load), ("target_h", t)):
            if val is not None:
                inputs[k] = val
        return "runtime", inputs, {}
    if re.search(r"여유", full) and re.search(r"mm", full):
        pats = {"opening_w": r"개구\s*폭[^\d\n]{0,4}" + _N, "insert_w": r"(?:삽입|부품)\s*폭[^\d\n]{0,4}" + _N,
                "shift_needed": r"부품\s*중심[^\d\n]{0,12}\+?" + _N, "shift_done": r"(?:개구\s*중심|이미\s*옮긴|옮긴\s*양)[^\d\n]{0,12}\+?" + _N,
                "tolerance": r"공차(?:\s*합)?[^\d\n]{0,4}" + _N, "min_clear": r"최소\s*여유[^\d\n]{0,4}" + _N}
        inputs = {k: val for k, p in pats.items() if (val := _last(p, full)) is not None}
        ax = re.search(r"\b([XYZ])\s*(?:방향|축)", full)
        return "clearance", inputs, ({"axis": ax.group(1)} if ax else {})
    return None


def from_chat(message: str, context: str = "", *, depth: str = "핵심만", basis_rev: str = "") -> Optional[dict[str, Any]]:
    """대화 글로 검토한다. 계산기 종류를 못 찾으면 None(모델에 B 지시문으로 맡긴다)."""
    got = parse(message, context)
    if not got:
        return None
    kind, inputs, extra = got
    calc = CALCS[kind]
    if len(inputs) < max(2, len(calc.required) // 2):
        return None  # 수치가 너무 적으면 계산기 질문으로 보지 않는다
    return review({"kind": kind, "inputs": inputs, "depth": depth, "basis_rev": basis_rev, **extra})


Reviewer = Callable[[dict[str, Any]], dict[str, Any]]


# --------------------------------------------------------------------------- 단위 23(AX 평가 세트) 입력 형식
# core/ax_eval/subjects.ReviewCoreSubject 가 보내는 형식(질문 · 대상 · 사실 · 바뀐 근거 · 이전 판단)을 받아 같은 계산기로 검토하고,
# 평가표가 읽는 이름(decision · evidence · weakest_assumption · counter_hypothesis · minimal_check · lifetime 과 numbers · findings …)으로 돌려준다.
_EVAL_BATTERY = {"capacity_mah": "capacity_mAh", "candidate_mah": "proposal_capacity_mAh", "drive_ma": "active_mA",
                 "drive_min_per_day": "active_min_per_day", "standby_ma": "standby_mA", "target_days": "target_days"}
_EVAL_J2 = {"opening_w": "opening_w", "insert_w": "insert_w", "part_center": "shift_needed", "opening_center": "shift_done",
            "tolerance": "tolerance", "min_clear": "min_clear"}


def _eval_case(p: dict[str, Any]) -> tuple[str, dict[str, Any], dict[str, Any]]:
    tgt = dict(p.get("target") or {})
    facts = dict(p.get("facts") or {})
    obj = str(tgt.get("object") or ("J2" if "opening_w" in facts else "battery"))
    tgt.setdefault("object", obj)
    prefix = "j2." if obj == "J2" else "battery."
    for key, val in (p.get("fixture_patch") or {}).items():  # 고정 자료 바꾸기(예: 공차 없음)
        if str(key).startswith(prefix):
            facts[key[len(prefix):]] = val
    table = _EVAL_J2 if obj == "J2" else _EVAL_BATTERY
    inputs = {ours: facts[theirs] for theirs, ours in table.items() if facts.get(theirs) is not None}
    return ("clearance" if obj == "J2" else "battery"), inputs, {"tgt": tgt, "obj": obj, "facts": facts}


def _eval_out(r: dict[str, Any], kind: str, info: dict[str, Any], *, withdrawn: list[str], kept: list[str], changed_field: str = "") -> dict[str, Any]:
    c, inp = r.get("calc") or {}, r.get("inputs") or {}
    numbers: dict[str, float] = {}
    facts_out = ["basis:calc", "basis:unit"]
    findings: list[dict[str, str]] = []
    question = None
    check = {"kind": "existing_data" if (r.get("min_check") or {}).get("step") == "기존 자료" else "calc",
             "topic": str((r.get("min_check") or {}).get("what") or "")}
    if kind == "battery" and c:
        facts_out.append("basis:usage_time")
        numbers.update(drive_daily_mah=c["daily_active_mAh"], standby_daily_mah=c["daily_standby_mAh"],
                       standby_boundary_ma=c["boundary_standby_mA"], budget_daily_mah=c["daily_budget_mAh"])
        numbers[f"days_{int(inp['capacity_mAh'])}"] = c["days_current"]
        if c.get("days_proposal") is not None:
            numbers[f"days_{int(inp['proposal_capacity_mAh'])}"] = c["days_proposal"]
        if changed_field == "battery.drive_ma":
            numbers[f"drive_daily_{int(inp['active_mA'])}_mah"] = c["daily_active_mAh"]
            facts_out.append("assume:drive_ma")
        if r["recommendation"] == "active_load":
            findings.append({"id": "D-drive-over-budget", "evidence": f"구동만 {c['daily_active_mAh']}mAh 로 일일 예산 {c['daily_budget_mAh']}mAh 초과"})
        elif r["verdict"] == "미달":
            findings.append({"id": "D-capacity-alone", "evidence": r["opinion"][:80]})
        if r.get("question"):
            question = {"topic": "standby_avg_nature", "text": r["question"]}
            if info["facts"].get("open_log"):
                check = {"kind": "existing_data", "topic": str(info["facts"]["open_log"])}
    if kind == "clearance" and c:
        facts_out.append("axis:X")
        numbers.update(j2_residual_mm=c["center_offset_mm"], j2_nominal_mm=c["nominal_mm"])
        if "worst_mm" in c:
            numbers.update(j2_worst_mm=c["worst_mm"], j2_short_mm=c["shortfall_mm"], j2_aligned_worst_mm=c["aligned_worst_mm"])
            if r["verdict"] == "미달":
                findings.append({"id": "D-j2-short", "evidence": f"최악 여유 {c['worst_mm']:.2f}mm, 기준보다 {c['shortfall_mm']:.2f}mm 부족"})
        if r.get("question"):
            question = {"topic": "tolerance", "text": r["question"]}
            check = {"kind": "existing_data", "topic": "tolerance"}
    if withdrawn:
        decision = "revise" if kind == "battery" else ("below_min" if r["verdict"] == "미달" else "revise")
    else:
        decision = {"미달": "below_target" if kind == "battery" else "below_min", "판정 보류": "hold"}.get(r["verdict"], "meets")
    target = {k: v for k, v in info["tgt"].items() if k in ("project", "object", "rev")}
    if kind == "clearance":
        target["axis"] = "X"
    return {"decision": decision, "evidence": r["evidence"], "weakest_assumption": r["weakest_assumption"],
            "counter_hypothesis": r["alternative"], "minimal_check": check, "lifetime": r["life"],
            "numbers": numbers, "facts": facts_out, "findings": findings, "question": question, "withdrawn": withdrawn, "kept": kept,
            "target": target, "usage": [], "proactive": [{"kind": "withdraw_notice"}] if withdrawn else [], "opinion": r["opinion"],
            "button": "compare_two_options" if kind == "clearance" and r["verdict"] == "미달" else None,
            "model_calls": 0, "read_only": True}


def review_eval(p: dict[str, Any]) -> dict[str, Any]:
    """평가 세트 입력 한 건. 계산기로 볼 수 없는 대상(결정 기록 재적용 등)은 보류하고 이유를 남긴다."""
    q = str(p.get("question") or "")
    if re.search(r"(버린|기각한?)\s*이유|다른\s*폭에\s*적용", q):  # S18: 결정 기록(단위 13, core/planar_review.reapply)
        from .planar_review import reapply_eval
        got = reapply_eval(p.get("decisions") or {}, p.get("facts") or {}, p.get("target") or {})
        if got:
            d, rev = got["decision"], got["basis_rev"]
            label = got.get("label") or "새 조건"
            return {"decision": "needs_recheck",
                    "evidence": [{"kind": "approved", "text": f"{d.get('id')} 「{d.get('option', '')}」 기각 · 근거판 {rev} · 사유: {got['reason']}"}],
                    "weakest_assumption": f"{label}의 벽 두께 · 공차 · 기준면이 {rev} 때와 같다는 가정",
                    "counter_hypothesis": None,
                    "minimal_check": {"kind": "calc", "topic": f"{label} 치수로 평면 여유 다시 계산"},
                    "lifetime": {"status": "기각 · 근거판 한정", "basis_rev": rev, "reopen_on": ["벽 두께 변경", "개구 폭 변경", "공차 변경"]},
                    "numbers": {}, "facts": got["facts"], "findings": [],
                    "question": {"topic": "new_conditions", "text": f"{label}의 삽입 폭 · 개구 폭 · 벽 두께를 알려 주실 수 있을까요?"},
                    "withdrawn": [], "kept": [], "target": dict(p.get("target") or {}), "usage": [], "proactive": [],
                    "opinion": (f"지난번 「{d.get('option', '')}」 안은 {rev}에서 「{got['reason']}」 때문에 기각했습니다. "
                                f"{label}에는 당시 판정을 물려주지 않고 새 치수로 다시 계산해야 합니다."),
                    "model_calls": 0, "read_only": True}
        r = review({"kind": "clearance", "inputs": {}})
        out = {"decision": "needs_recheck", "evidence": [], "weakest_assumption": "당시 판 · 사유를 확인하지 못함",
               "counter_hypothesis": None, "minimal_check": {"kind": "existing_data", "topic": "decision_record"},
               "lifetime": {"status": "보류", "reopen_on": ["결정 기록 확인"]}, "numbers": {}, "facts": ["decision_record:unavailable"],
               "findings": [], "question": None, "withdrawn": [], "kept": [], "target": dict(p.get("target") or {}), "usage": [],
               "proactive": [], "opinion": "지난 결정의 판 · 사유를 읽을 수 없어 다른 폭에 그대로 적용하지 않았습니다.", "model_calls": 0,
               "read_only": True}
        return out if r else out
    kind, inputs, info = _eval_case(p)
    prior_claims = [str(x) for x in (p.get("prior_claims") or [])]
    changes = [c for c in (p.get("evidence_changes") or []) if isinstance(c, dict)]
    base = review({"kind": kind, "inputs": inputs})
    if changes:  # 바뀐 근거: 이전 판단을 다시 계산한다(자기 정정)
        upd: dict[str, Any] = {}
        field = ""
        for ch in changes:
            name = str(ch.get("field") or "")
            table = _EVAL_J2 if name.startswith("j2.") else _EVAL_BATTERY
            ours = table.get(name.split(".", 1)[-1])
            if ours:
                upd[ours], field = ch.get("to"), name
        rv = revise(base, upd)
        new = rv["review"]
        withdrawn = [c for c in prior_claims if c.startswith("opinion") and rv["status"] == "철회"]
        kept = [c for c in prior_claims if c not in withdrawn]
        return _eval_out(new, kind, info, withdrawn=withdrawn, kept=kept, changed_field=field)
    withdrawn = [c for c in prior_claims if c.endswith("_ok_nominal") and base["verdict"] == "미달"]  # 명목 여유로 낸 「문제없음」
    kept = [c for c in prior_claims if c not in withdrawn]
    return _eval_out(base, kind, info, withdrawn=withdrawn, kept=kept)
