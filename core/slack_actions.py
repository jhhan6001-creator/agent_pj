"""Platform 4.45.0 · AX 알림 · 승인을 Slack DM 에서 처리 (ADR 056, 계획안 4.44 단계).

행동이 필요한 알림만 처리 버튼과 함께 DM 으로 보내고, 처리는 DM 안에서 끝낸다.

  승인 대기(게이트)   승인 권한이 있는 팀원에게 [승인] [수정 요청] [AX에서 보기]
                      답을 적어야 이어지는 게이트(stage_input)는 [AX에서 보기]만
  협조 요청           받는 사람: [수락] [기한 조율] [거절] · 요청한 사람(조율 제안을 받았을 때): [동의] [다시 제안]
  병목 담당 지정      담당자: [해소 처리] [AX에서 보기]

처리는 웹과 같은 저장 경로(engine.resume · collab.respond_collab · bottlenecks.resolve)를 지나므로 기록 ·
변경 이력이 같고, 출처는 Slack 으로 남는다(change_log.acting via="slack"). 어디서 처리하든(웹 · 과제 스레드 · DM)
같은 대상의 DM 은 「처리 결과 · 처리자 · 시각」으로 고치고 버튼을 없앤다(close_ref). 권한은 누를 때 다시 판정한다.

이 모듈은 블록과 대상 판정만 한다. Slack 호출은 adapters/slack_actions.py, 메시지 고치기는 engine.message_updater.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Optional

from .decision_once import gate_token
from .gates import gate_words
from .slack_blocks import action_value, button, done_blocks, escape, link_button, summary
from .work_calendar import KST

log = logging.getLogger("rdax.slack.actions")

GATE_APPROVE = "ax_dm_gate_approve"
GATE_REVISE = "ax_dm_gate_revise"
GATE_REVISE_VIEW = "ax_dm_gate_revise_view"
COLLAB = "ax_dm_collab"            # value: {"id", "act"}
COLLAB_VIEW = "ax_dm_collab_view"
BOTTLENECK = "ax_dm_bottleneck"
BOTTLENECK_VIEW = "ax_dm_bottleneck_view"


# ---------------------------------------------------------------- 공통
def _perms(engine: Any, role: str) -> dict[str, bool]:
    from .rbac import PermissionStore

    store = getattr(engine, "_permission_store", None)
    if store is None:
        store = PermissionStore(engine.settings.permissions_path)
        engine._permission_store = store
    return store.for_role(role)


def can(engine: Any, user: Optional[dict[str, Any]], key: str) -> bool:
    if not user or not user.get("is_active"):
        return False
    return bool(_perms(engine, user.get("role") or "").get(key))


def visible(engine: Any, user: dict[str, Any], project_id: str) -> bool:
    return project_id not in engine.ops.private_projects() or can(engine, user, "view_private_projects")


def project_link(engine: Any, project_id: str, **query: str) -> str:
    from .deep_links import project

    return project(engine.settings, project_id, **query)


def project_name(engine: Any, project_id: str) -> str:
    try:
        return engine.bb.get_project(project_id).project_name or project_id
    except Exception:  # noqa: BLE001
        return project_id


def _section(text: str) -> dict[str, Any]:
    return {"type": "section", "text": {"type": "mrkdwn", "text": text[:2900]}}


def close_ref(engine: Any, ref: str, outcome: str, actor: str = "") -> int:
    """같은 대상으로 보낸 DM 을 결과 한 줄로 고치고 버튼을 없앤다. 다른 알림과 묶여 간 메시지는 그대로 둔다."""
    updater = getattr(engine, "message_updater", None)
    notices = getattr(engine, "notices", None)
    if notices is not None and ref:
        notices.cancel_ref(ref, outcome)  # 5.0 단위 16: 아직 안 간 같은 대상의 알림은 보내지 않는다
    if updater is None or notices is None or not ref:
        return 0
    at = datetime.now(KST).strftime("%m/%d %H:%M")
    n = 0
    for row in notices.by_ref(ref):
        if row["status"] != "sent" or not row["slack_ts"] or notices.merged_into(row["id"]):
            continue
        blocks = done_blocks(row["text"], outcome, actor=actor, at=at)
        engine._spawn(updater(row["slack_channel"], row["slack_ts"], f"{outcome} · {summary(row['text'], 1)}", blocks))
        n += 1
    return n


def _flush(engine: Any) -> None:
    from .slack_blocks import render_notices

    sender = getattr(engine, "dm_sender", None)
    if sender is not None:
        engine._spawn(engine.notices.flush(sender, render_notices))


# ---------------------------------------------------------------- 승인 대기
def gate_ref(project_id: str, gate: dict[str, Any]) -> str:
    return f"gate:{project_id}:{gate.get('run_id') or gate.get('gate_id') or gate.get('kind') or ''}"


def gate_text(engine: Any, project_id: str, gate: dict[str, Any]) -> str:
    w = gate_words(gate.get("kind") or "")
    intent = ((gate.get("plan") or {}).get("intent_summary") or "").strip()
    head = f"⏳ 「{project_name(engine, project_id)}」 {w['what']} {w['word']}"
    lines = [head, f"{w['why']}. {w['lead']} {w['then']}."]
    if intent:
        lines.append(intent[:200])
    return "\n".join(lines)


def gate_blocks(engine: Any, project_id: str, gate: dict[str, Any]) -> list[dict[str, Any]]:
    text = gate_text(engine, project_id, gate)
    elements: list[dict[str, Any]] = []
    if gate.get("kind") != "stage_input":
        value = action_value(p=project_id, t=gate.get("thread_id", ""), r=gate.get("run_id", ""), g=gate_token(gate))
        elements += [button("승인", GATE_APPROVE, value, style="primary"), button("수정 요청", GATE_REVISE, value)]
    link = project_link(engine, project_id)
    if link:
        elements.append(link_button(link, "내용 보기"))
    blocks = [_section(escape(text))]
    if elements:
        blocks.append({"type": "actions", "elements": elements})
    return blocks


def approvers(engine: Any, project_id: str) -> list[dict[str, Any]]:
    return [u for u in engine.ops.list_users()
            if u.get("slack_user_id") and can(engine, u, "approve_gates") and visible(engine, u, project_id)]


def notify_gate(engine: Any, project_id: str, gate: dict[str, Any]) -> int:
    """게이트가 열리면 승인 권한자에게 DM. 같은 게이트로 이미 보냈으면 다시 보내지 않는다."""
    ref = gate_ref(project_id, gate)
    if any(r["status"] in ("sent", "queued") for r in engine.notices.recent(limit=200) if r["ref"] == ref):
        return 0
    text = gate_text(engine, project_id, gate)
    blocks = gate_blocks(engine, project_id, gate)
    n = 0
    for u in approvers(engine, project_id):
        engine.notices.submit(u["email"], "gate", text, slack_user_id=u["slack_user_id"], project_id=project_id,
                              ref=ref, link=project_link(engine, project_id), blocks=blocks)
        n += 1
    if n:
        _flush(engine)
    return n


def gate_closed(engine: Any, project_id: str, gate: dict[str, Any], verb: str, actor: str = "") -> int:
    return close_ref(engine, gate_ref(project_id, gate), f"{verb} 완료" if verb == "승인" else verb, actor)


# ---------------------------------------------------------------- 협조 요청
def collab_ref(item: dict[str, Any]) -> str:
    return f"collab:{item.get('id')}"


def collab_buttons(item: dict[str, Any], role: str) -> list[dict[str, Any]]:
    """받는 사람은 수락 · 조율 · 거절, 요청한 쪽은 조율 제안에 동의 · 다시 제안. 지금 그 사람 차례일 때만."""
    status = item.get("status")
    # 5.0 단위 16: 단추에 그때의 상태 번호를 싣는다. 웹에서 먼저 답했으면 늦은 단추는 바꾸지 않고 지금 상태를 알린다
    v = lambda act: action_value(id=item.get("id"), act=act, v=item.get("version"))  # noqa: E731
    if role == "assignee" and status in ("pending", "discussing") and item.get("last_action") != "propose":
        return [button("수락", COLLAB, v("accept"), style="primary"), button("기한 조율", COLLAB, v("propose")),
                button("거절", COLLAB, v("decline"), style="danger")]
    if role == "requester" and status == "discussing" and item.get("last_action") == "propose":
        return [button("동의", COLLAB, v("agree"), style="primary"), button("다시 제안", COLLAB, v("counter"))]
    return []


def collab_blocks(engine: Any, item: dict[str, Any], role: str, text: str) -> Optional[list[dict[str, Any]]]:
    buttons = collab_buttons(item, role)
    if not buttons:
        return None
    link = project_link(engine, item.get("project_id", ""), collab=str(item.get("id") or ""))
    if link:
        buttons.append(link_button(link))
    return [_section(escape(summary(text))), {"type": "actions", "elements": buttons}]


COLLAB_OUTCOME = {"accept": "수락함", "propose": "기한 조율 제안함", "decline": "거절함", "agree": "조율안에 동의함",
                  "counter": "다시 제안함", "cancel": "요청이 취소됨", "done": "협조 완료"}


def collab_changed(engine: Any, item: dict[str, Any], action: str, actor: str = "") -> int:
    """협조 요청이 바뀌면 이전 DM 의 버튼을 거둔다 (다음 차례 DM 은 notify_collab 이 새로 보낸다)."""
    return close_ref(engine, collab_ref(item), COLLAB_OUTCOME.get(action, item.get("status_label") or "처리됨"), actor)


def collab_modal(item: dict[str, Any], act: str, meta: str) -> dict[str, Any]:
    title = {"propose": "기한 조율", "counter": "다시 제안", "decline": "거절"}[act]
    blocks: list[dict[str, Any]] = [_section(f"*{escape(item.get('title') or '')}*"
                                             + (f"\n지금 기한: {item['due_date']}" if item.get("due_date") else ""))]
    if act in ("propose", "counter"):
        blocks.append({"type": "input", "block_id": "due", "optional": True,
                       "label": {"type": "plain_text", "text": "제안 기한"},
                       "element": {"type": "datepicker", "action_id": "v"}})
    blocks.append({"type": "input", "block_id": "note", "optional": act == "decline",
                   "label": {"type": "plain_text", "text": "사유 · 의견" if act == "decline" else "의견"},
                   "element": {"type": "plain_text_input", "action_id": "v", "multiline": True, "max_length": 800}})
    return {"type": "modal", "callback_id": COLLAB_VIEW, "private_metadata": meta,
            "title": {"type": "plain_text", "text": title}, "submit": {"type": "plain_text", "text": "보내기"},
            "close": {"type": "plain_text", "text": "취소"}, "blocks": blocks}


# ---------------------------------------------------------------- 병목
def bottleneck_ref(row: dict[str, Any]) -> str:
    return f"bottleneck:{row.get('id')}"


def bottleneck_text(row: dict[str, Any]) -> str:
    exp = f" · 해소 예정 {row['expected_resolve_date']}" if row.get("expected_resolve_date") else ""
    who = f" — {row['counterparty']}" if row.get("counterparty") else ""
    return (f"🚧 병목 담당으로 지정되었습니다: {row.get('title', '')}{who}\n"
            f"{row.get('category_label', '')} · {row.get('d_label', '')}{exp}")


def notify_bottleneck(engine: Any, row: dict[str, Any], actor_email: str = "") -> bool:
    """병목 담당이 정해지면(본인이 지정한 경우 제외) 담당자에게 [해소 처리] DM."""
    owner = (row.get("owner_email") or "").lower()
    if not owner or owner == (actor_email or "").lower() or row.get("status") == "resolved":
        return False
    user = engine.ops.get_user(owner)
    if not user or not user.get("slack_user_id") or not visible(engine, user, row.get("project_id") or ""):
        return False
    text = bottleneck_text(row)
    elements = [button("해소 처리", BOTTLENECK, action_value(id=row.get("id")), style="primary")]
    from .deep_links import calendar

    link = calendar(engine.settings, str(row.get("id") or ""), str(row.get("reported_date") or ""))  # 4.52.0: 그 병목의 일정 시트
    if link:
        elements.append(link_button(link))
    engine.notices.submit(owner, "bottleneck", text, slack_user_id=user["slack_user_id"],
                          project_id=row.get("project_id") or "", ref=bottleneck_ref(row), link=link,
                          blocks=[_section(escape(text)), {"type": "actions", "elements": elements}])
    _flush(engine)
    return True


def bottleneck_resolved(engine: Any, row: dict[str, Any], actor: str = "") -> int:
    return close_ref(engine, bottleneck_ref(row), "해소 처리됨", actor)


def bottleneck_modal(row: dict[str, Any], meta: str) -> dict[str, Any]:
    return {"type": "modal", "callback_id": BOTTLENECK_VIEW, "private_metadata": meta,
            "title": {"type": "plain_text", "text": "병목 해소"}, "submit": {"type": "plain_text", "text": "해소 처리"},
            "close": {"type": "plain_text", "text": "취소"},
            "blocks": [_section(f"*{escape(row.get('title') or '')}*"),
                       {"type": "input", "block_id": "note", "optional": True,
                        "label": {"type": "plain_text", "text": "어떻게 풀었는지"},
                        "element": {"type": "plain_text_input", "action_id": "v", "multiline": True,
                                    "max_length": 500}}]}


def gate_revise_modal(meta: str) -> dict[str, Any]:
    return {"type": "modal", "callback_id": GATE_REVISE_VIEW, "private_metadata": meta,
            "title": {"type": "plain_text", "text": "수정 요청"}, "submit": {"type": "plain_text", "text": "보내기"},
            "close": {"type": "plain_text", "text": "취소"},
            "blocks": [{"type": "input", "block_id": "feedback", "label": {"type": "plain_text", "text": "수정할 내용"},
                        "element": {"type": "plain_text_input", "action_id": "v", "multiline": True,
                                    "max_length": 2000}}]}


# ---------------------------------------------------------------- 검토할 제안 (5.0 단위 16)
PROPOSAL = "ax_dm_proposal"            # value: {p, id, a, n}  n = 단추를 만들 때의 결정 번호
PROPOSAL_VIEW = "ax_dm_proposal_view"
# Slack 에서 할 수 있는 결정. 반영(실제 변경 번호) · 검증(확인 항목)은 AX 화면에서 한다(ADR 093 4 · 5).
PROPOSAL_SLACK_ACTIONS = ("take", "adopt", "ask", "hold", "reject")
PROPOSAL_NEEDS_TEXT = ("ask", "hold", "reject")


def proposal_ref(project_id: str, proposal_id: str) -> str:
    return f"proposal:{project_id}:{proposal_id}"


def _proposals(engine: Any) -> Any:
    return getattr(engine, "proposals", None)


def reviewers(engine: Any, project_id: str, proposal_id: str) -> list[dict[str, Any]]:
    """제안을 검토할 수 있는 팀원(검토 맡기 · 채택 권한, 과제 열람). 제안자 본인은 뺀다. 검토자가 정해졌으면 그 사람만."""
    store = _proposals(engine)
    try:
        proposer = store.proposer_of(project_id, proposal_id) if store is not None else ""
        p = store.get(project_id, proposal_id) if store is not None else {}
    except Exception:  # noqa: BLE001
        return []
    out = []
    for u in engine.ops.list_users():
        if not u.get("slack_user_id") or not visible(engine, u, project_id):
            continue
        if not (can(engine, u, "edit_project_plans") or can(engine, u, "approve_gates")):
            continue
        acct = engine.ops.account_id(u["email"], create=False) if u.get("email") else ""
        if acct and acct == proposer:
            continue
        if p.get("reviewer_name") and (u.get("display_name") or "") != p["reviewer_name"]:
            continue
        out.append(u)
    return out


def proposal_text(engine: Any, p: dict[str, Any]) -> str:
    name = project_name(engine, p.get("project_id") or "")
    where = (p.get("target") or {}).get("label") or "위치 미정"
    body = summary(p.get("proposed_text") or "", 3)[:300]
    head = f"📝 「{name}」 검토할 제안 {p.get('number', '')} · {p.get('title', '')}"
    lines = [head, f"제안자 {p.get('proposer_name') or '-'} · 반영할 곳 {where} · 지금 {p.get('status_label', '')}"]
    if body:
        lines.append(body)
    if p.get("status") == "reviewing" and p.get("reviewer_name"):
        lines.append(f"검토 담당 {p['reviewer_name']}")
    return "\n".join(lines)


def proposal_buttons(engine: Any, p: dict[str, Any], user: dict[str, Any]) -> list[dict[str, Any]]:
    """지금 상태에서 이 사람이 Slack 에서 누를 수 있는 결정 단추. 권한은 누를 때 다시 판정한다."""
    from .proposals import ACTION_LABEL, ACTIONS

    out: list[dict[str, Any]] = []
    for act in PROPOSAL_SLACK_ACTIONS:
        froms, _to, need, _stage = ACTIONS[act]
        if p.get("status") not in froms or need == "proposer" or not can(engine, user, need):
            continue
        if act == "take" and p.get("status") != "received":
            continue
        if act != "take" and p.get("status") == "received":
            continue  # 먼저 검토를 맡은 사람이 결정한다(웹과 같은 순서)
        value = action_value(p=p.get("project_id"), id=p.get("id"), a=act, n=p.get("decision_no"))
        out.append(button(ACTION_LABEL[act], PROPOSAL, value, style="primary" if act in ("take", "adopt") else ""))
    return out


def proposal_blocks(engine: Any, p: dict[str, Any], user: dict[str, Any]) -> list[dict[str, Any]]:
    text = proposal_text(engine, p)
    elements = proposal_buttons(engine, p, user)
    link = project_link(engine, p.get("project_id") or "")
    if link:
        elements.append(link_button(link, "AX에서 보기"))
    blocks = [_section(escape(text))]
    if elements:
        blocks.append({"type": "actions", "elements": elements})
    blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text":
                   "반영(실제 변경 번호)과 검증은 AX 과제 화면의 「검토할 제안」에서 합니다."}]})
    return blocks


def notify_proposal(engine: Any, project_id: str, proposal_id: str, *, only: Optional[dict[str, Any]] = None) -> int:
    """제안이 검토를 기다리면 검토할 사람에게 처리 단추 DM. only 가 있으면 그 사람에게만(검토를 맡은 뒤 결정 단추)."""
    store = _proposals(engine)
    if store is None:
        return 0
    p = store.get(project_id, proposal_id)
    targets = [only] if only else reviewers(engine, project_id, proposal_id)
    ref = proposal_ref(project_id, p["id"])
    n = 0
    for u in targets:
        if not u or not u.get("slack_user_id"):
            continue
        text = proposal_text(engine, p)
        engine.notices.submit(u["email"], "proposal", text, slack_user_id=u["slack_user_id"], project_id=project_id,
                              ref=ref, link=project_link(engine, project_id), blocks=proposal_blocks(engine, p, u))
        n += 1
    if n:
        _flush(engine)
    return n


PROPOSAL_WAITS = {"received": "review", "reviewing": "decide"}


def proposal_changed(engine: Any, project_id: str, proposal_id: str, action: str, actor_name: str = "") -> int:
    """제안 접수 · 결정 뒤(웹 · Slack 어디서든). 이전 DM 은 결과로 고치고 단추를 거둔다(아직 안 간 DM 은 보내지 않는다).
    다음에 사람이 결정할 차례면 그 사람에게 새 DM: 접수 → 검토 권한자 전원, 보완한 사본 → 검토 담당."""
    from .proposals import ACTION_LABEL

    store = _proposals(engine)
    if store is None:
        return 0
    p = store.get(project_id, proposal_id)
    ref = proposal_ref(project_id, p["id"])
    if action != "received":
        close_ref(engine, ref, f"{ACTION_LABEL.get(action, action)} · 지금 {p.get('status_label', '')}", actor_name)
    if action in ("received", "resubmit", "reopen"):
        return notify_proposal(engine, project_id, p["id"])
    if action == "ask":
        _tell_proposer(engine, project_id, p)
    return 0


def _tell_proposer(engine: Any, project_id: str, p: dict[str, Any]) -> None:
    """보완 요청은 제안자의 차례다. 질문 본문은 보내지 않고, 내 제안 결과(개인방)에서 보라고만 알린다."""
    store = _proposals(engine)
    try:
        proposer = store.proposer_of(project_id, p["id"])
    except Exception:  # noqa: BLE001
        return
    user = next((u for u in engine.ops.list_users()
                 if u.get("email") and engine.ops.account_id(u["email"], create=False) == proposer), None)
    if not user or not user.get("slack_user_id") or not user.get("is_active"):
        return
    text = f"✏️ 보낸 제안 {p.get('number', '')}에 보완 요청이 있습니다. AX 개인방의 「보낸 제안의 결과」에서 확인해 주세요."
    engine.notices.submit(user["email"], "proposal", text, slack_user_id=user["slack_user_id"], project_id=project_id,
                          ref=f"proposal_mine:{project_id}:{p['id']}")
    _flush(engine)


def proposal_modal(p: dict[str, Any], act: str, meta: str) -> dict[str, Any]:
    from .proposals import ACTION_LABEL

    label = {"ask": "보완할 점(질문 하나)", "hold": "보류 사유", "reject": "반려 사유"}[act]
    blocks: list[dict[str, Any]] = [
        _section(f"*{escape(p.get('number', ''))} · {escape(p.get('title') or '')}*"),
        {"type": "input", "block_id": "reason", "label": {"type": "plain_text", "text": label},
         "element": {"type": "plain_text_input", "action_id": "v", "multiline": True, "max_length": 500}}]
    if act == "hold":
        blocks.append({"type": "input", "block_id": "recheck", "label": {"type": "plain_text", "text": "언제 다시 볼지"},
                       "element": {"type": "plain_text_input", "action_id": "v", "max_length": 200}})
    return {"type": "modal", "callback_id": PROPOSAL_VIEW, "private_metadata": meta,
            "title": {"type": "plain_text", "text": ACTION_LABEL[act]}, "submit": {"type": "plain_text", "text": "보내기"},
            "close": {"type": "plain_text", "text": "취소"}, "blocks": blocks}
