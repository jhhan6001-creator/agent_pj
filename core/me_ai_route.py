"""Platform 4.90.0 · 개인방 모델 경로 판정 (RD-AX 5.0 작업 단위 06, ADR 090).

설계 기준: 통합설계안 v1.2 4.4(개인 구독과 사용자의 선택) · 11.4(개인 연결 상태표) · 11.6(받지 못한 답을 줄이는 안내),
통합개발기준 2.4(처리 비용) · 단위 06 행(개인 연결이 끊겨도 조회 · 계산 · 초안 열기는 유지).

- 경로는 방마다 고른다: 내 연결 자동(mine, 기본) · 특정 내 모델(mine:openai · mine:claude · mine:gemini) · 팀 경로(team).
  팀 경로는 팀 사용량에서 차감되므로 방에서 따로 동의해야 쓴다. 개인 경로가 실패해도 팀 경로로 저절로 넘기지 않는다.
- 판정은 따로 한다: 연결(PC · 최신 Connect) · 모델별 로그인 · 관리자 허용 · 일시 한도 · 그림 입력 · 파일 읽기.
  사용량은 기기가 보고한 값만 보여 주고, 없으면 「확인 불가」로 둔다(0으로 처리하지 않음).
- 지금 RD-AX Connect 의 질문 작업은 글만 받는다. 그래서 내 연결의 그림 입력은 「미지원」으로 판정하고,
  파일은 서버가 읽은 글과 읽은 범위만 보낸다. 그림을 받는 경로는 팀 경로(동의 후)뿐이다.
- 이 모듈은 요청을 보내지 않는다. 주어진 사실만으로 판정하는 순수 함수다.
"""
from __future__ import annotations

import os
from typing import Any, Optional

FAMILY_LABEL = {"openai": "GPT", "claude": "Claude", "gemini": "Gemini"}
MODES = ("mine", "mine:openai", "mine:claude", "mine:gemini", "team")
MODE_LABEL = {"mine": "내 AI · 자동 선택", "mine:openai": "내 GPT", "mine:claude": "내 Claude", "mine:gemini": "내 Gemini",
              "team": "팀 경로 · 팀 사용량 차감"}

STATE_LABEL = {
    "ready": "내 PC 연결 · 사용 가능",
    "no_connect": "이 서버에는 내 AI 연결 기능이 없습니다",
    "not_eligible": "내 AI 연결을 쓸 수 있는 계정인지 관리자 확인 필요",
    "no_pc": "내 AI 연결에서 PC를 지정하지 않았습니다",
    "reconnect": "선택했던 PC가 해제됨 · 다시 연결 필요",
    "update": "RD-AX Connect 업데이트 필요",
    "pc_offline": "PC 대기 · 내 PC가 응답하지 않음",
    "login": "로그인 갱신 필요",
    "limited": "일시 한도",
    "not_allowed": "관리자가 허용한 모델 없음",
}

RECOVERY: dict[str, dict[str, Any]] = {
    "pc_offline": {"text": "내 PC가 응답하지 않습니다. 질문은 보관했습니다. PC에서 RD-AX Connect를 켠 뒤 [다시 답하기]를 누르세요.",
                   "actions": ["connect", "other_model", "later"]},
    "login": {"text": "선택한 모델을 지금 사용할 수 없습니다(로그인 갱신 필요). 다른 내 모델로 보낼 자료를 확인해 주세요.",
              "actions": ["connect", "other_model"]},
    "limited": {"text": "선택한 모델이 일시 한도에 걸렸습니다. 질문은 남아 있습니다. 다른 내 모델로 보내거나 나중에 [다시 답하기]를 누르세요.",
                "actions": ["other_model", "later"]},
    "not_allowed": {"text": "관리자가 허용한 내 모델이 없습니다. 저장한 대화 열기 · 찾기 · 고치기는 그대로 쓸 수 있습니다.",
                    "actions": ["connect"]},
    "no_pc": {"text": "내 AI 연결에서 PC를 연결하면 이 방의 답을 받을 수 있습니다. 질문과 자료는 남아 있고, 열기 · 찾기 · 고치기는 그대로 됩니다.",
              "actions": ["connect", "team"]},
    "reconnect": {"text": "선택했던 PC가 등록 해제되었습니다. 내 AI 연결에서 PC를 다시 연결해 주세요. 질문은 남아 있습니다.",
                  "actions": ["connect"]},
    "update": {"text": "내 PC의 RD-AX Connect를 업데이트해야 답을 받을 수 있습니다. 질문은 남아 있습니다.", "actions": ["connect", "later"]},
    "no_connect": {"text": "이 서버에는 내 AI 연결 기능이 없습니다. 질문은 남아 있습니다. 팀 경로를 쓰려면 방에서 동의해 주세요.",
                   "actions": ["team"]},
    "not_eligible": {"text": "이 계정은 내 AI 연결을 쓸 수 없습니다. 관리자에게 확인해 주세요. 질문은 남아 있습니다.", "actions": ["team", "later"]},
    "family_unavailable": {"text": "고른 모델을 지금 쓸 수 없습니다. 허용한 다른 내 모델로 보내거나 나중에 다시 답하기를 누르세요.",
                           "actions": ["other_model", "later"]},
    "team_off": {"text": "팀 경로를 지금 쓸 수 없습니다(사용량 한도 · 관리자 설정). 내 AI 연결로 바꾸거나 나중에 다시 답하기를 누르세요.",
                 "actions": ["mine", "later"]},
    "team_consent": {"text": "팀 경로는 팀 사용량에서 차감되므로 이 방에서 동의해야 씁니다.", "actions": ["team", "mine"]},
    "model_empty": {"text": "응답이 비어 있습니다. 같은 질문이 이미 처리됐는지 확인한 뒤 [다시 답하기]를 누르세요.", "actions": ["retry"]},
    "model_timeout": {"text": "AI 답변이 늦어 멈췄습니다. 질문은 남아 있습니다.", "actions": ["retry", "other_model"]},
    "model_error": {"text": "AI 답변을 받지 못했습니다. 질문은 남아 있습니다.", "actions": ["retry", "other_model"]},
    "model_auth": {"text": "AI 연결의 로그인이나 한도를 확인해야 합니다. 질문은 남아 있습니다.", "actions": ["connect", "other_model"]},
    "garbled": {"text": "AI 답변의 한글이 깨져 저장하지 않았습니다. RD-AX Connect를 최신으로 업데이트한 뒤 다시 답하기를 누르세요.",
                "actions": ["connect", "retry"]},
}

ACTION_LABEL = {"connect": "내 AI 연결", "other_model": "다른 내 모델", "later": "나중에", "retry": "다시 답하기",
                "team": "팀 경로로 바꾸기", "mine": "내 연결로 바꾸기"}


def team_path_enabled() -> bool:
    """관리자 설정: RDAX_ROOMS_TEAM_PATH=off 면 개인방에 팀 경로를 보이지 않는다."""
    return os.environ.get("RDAX_ROOMS_TEAM_PATH", "on").strip().lower() not in ("off", "0", "false", "no")


def files_to_personal_allowed() -> bool:
    """회사 정책: RDAX_PERSONAL_MODEL_FILES=block 이면 개인 모델에 파일 내용을 보내지 않는다(18.1 「회사 정책이 허용하는 범위만」)."""
    return os.environ.get("RDAX_PERSONAL_MODEL_FILES", "allow").strip().lower() not in ("block", "off", "0", "false", "no")


def _usage_label(remaining: Optional[float]) -> str:
    if remaining is None:
        return "사용량 확인 불가"
    pct = remaining * 100 if remaining <= 1 else remaining
    return f"남은 사용량 약 {max(0, min(100, round(pct)))}%"


def personal_state(status: Optional[dict[str, Any]]) -> dict[str, Any]:
    """connect_jobs.route_status 결과 → 개인 경로 판정. status 가 None 이면 Connect 기능이 없는 서버."""
    fams = {f: {"family": f, "label": FAMILY_LABEL[f], "state": "not_allowed", "usage": "사용량 확인 불가"} for f in FAMILY_LABEL}
    base = {"families": list(fams.values()), "ready_families": [], "pc": "", "capabilities": {
        "text": False, "file_text": True, "image_input": False, "image_generation": False},
        "image_note": "내 PC 연결은 아직 그림을 받지 않습니다. 그림은 파일 이름만 보내거나 빼고 보냅니다."}

    def done(state: str, pc: str = "") -> dict[str, Any]:
        return {**base, "state": state, "label": STATE_LABEL[state], "pc": pc, "ready": state == "ready"}

    if status is None:
        return done("no_connect")
    if not status.get("eligible"):
        return done("not_eligible")
    route = status.get("route") or ""
    if not route:
        return done("no_pc")
    if route == "@reconnect":
        return done("reconnect")
    devices = status.get("devices") or []
    if not devices:
        return done("reconnect" if route != "@auto" else "no_pc")
    current = [d for d in devices if d.get("current")]
    if not current:
        return done("update", devices[0].get("hostname", ""))
    online = [d for d in current if d.get("online")]
    if not online:
        return done("pc_offline", current[0].get("hostname", ""))
    rank = {"ready": 0, "limited": 1, "login": 2, "not_allowed": 3}
    for d in online:
        for p in d.get("providers") or []:
            f = p.get("family")
            if f not in fams:
                continue
            st = ("not_allowed" if not p.get("allowed") else "login" if not p.get("logged_in")
                  else "limited" if p.get("cooling") else "ready")
            if rank[st] < rank[fams[f]["state"]]:
                fams[f].update(state=st, usage=_usage_label(p.get("remaining")), provider=p.get("provider"), pc=d.get("hostname", ""))
    ready = [f for f, v in fams.items() if v["state"] == "ready"]
    overall = "ready" if ready else min((v["state"] for v in fams.values()), key=lambda s: rank[s])
    out = done(overall, online[0].get("hostname", ""))
    out["families"] = [{**v, "state_label": STATE_LABEL.get(v["state"], v["state"]) if v["state"] != "ready" else "사용 가능"}
                       for v in fams.values()]
    out["ready_families"] = ready
    out["capabilities"] = {**out["capabilities"], "text": bool(ready)}
    return out


def team_state(budget: str, *, vision: bool) -> dict[str, Any]:
    """팀 경로: 코파일럿 예산 판정 결과(budget)와 그림 모델 준비 여부. 관리자가 끄면 보이지 않는다."""
    enabled = team_path_enabled()
    ok = enabled and budget in ("", "ok", "no_quick")
    reason = "" if ok else ("hidden" if not enabled else {"copilot_off": "copilot_off", "quick_off": "copilot_off",
                                                          "no_team_key": "no_model"}.get(budget, "budget"))
    return {"enabled": enabled, "available": ok, "reason": reason, "image_input": bool(ok and vision),
            "label": "팀 경로 · 팀 사용량에서 차감" if ok else "팀 경로 쓸 수 없음"}


def decide(mode: str, personal: dict[str, Any], team: dict[str, Any], *, team_consent: bool) -> dict[str, Any]:
    """이 방의 다음 답을 어디로 보낼지. {ok, path, family, reason, label, image_input}."""
    mode = mode if mode in MODES else "mine"
    if mode == "team":
        if not team.get("available"):
            return {"ok": False, "path": "team", "family": "", "reason": "team_off", "label": MODE_LABEL[mode], "image_input": False}
        if not team_consent:
            return {"ok": False, "path": "team", "family": "", "reason": "team_consent", "label": MODE_LABEL[mode], "image_input": False}
        return {"ok": True, "path": "team", "family": "", "reason": "", "label": MODE_LABEL[mode], "image_input": bool(team.get("image_input"))}
    fam = mode.partition(":")[2]
    if personal.get("state") != "ready":
        return {"ok": False, "path": "personal", "family": fam, "reason": personal.get("state", "no_pc"), "label": MODE_LABEL[mode],
                "image_input": False}
    if fam and fam not in personal.get("ready_families", []):
        st = next((f["state"] for f in personal.get("families", []) if f["family"] == fam), "not_allowed")
        return {"ok": False, "path": "personal", "family": fam, "reason": "family_unavailable", "detail": st,
                "label": MODE_LABEL[mode], "image_input": False, "others": personal.get("ready_families", [])}
    return {"ok": True, "path": "personal", "family": fam, "reason": "", "label": MODE_LABEL[mode],
            "image_input": bool(personal.get("capabilities", {}).get("image_input"))}


def recovery(reason: str, *, others: Optional[list[str]] = None, team_available: bool = False) -> dict[str, Any]:
    """사용자에게 보일 한 문장과 고를 수 있는 행동. 쓸 수 없는 행동은 빼고 보낸다."""
    r = RECOVERY.get(reason) or RECOVERY["model_error"]
    acts = [a for a in r["actions"] if not (a == "team" and not team_available) and not (a == "other_model" and not others)]
    text = r["text"]
    if reason == "family_unavailable" and others:
        text += " 지금 쓸 수 있는 내 모델: " + " · ".join(FAMILY_LABEL.get(f, f) for f in others) + "."
    return {"recovery": text, "recovery_actions": acts, "other_families": others or []}
