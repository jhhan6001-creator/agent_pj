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
    return f"gate:{project_id}:{gate.get('run_id') or gate.get('kind') or ''}"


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
        value = action_value(p=project_id, t=gate.get("thread_id", ""), r=gate.get("run_id", ""))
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
    v = lambda act: action_value(id=item.get("id"), act=act)  # noqa: E731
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

    link = calendar(engine.settings, str(row.get("id") or ""), str(row.get("reported_date") or ""))  # 4.47.0: 그 병목의 일정 시트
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
