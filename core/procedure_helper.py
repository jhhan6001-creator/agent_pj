"""Platform 4.46.0 · @AX 프로세스 도우미 (ADR 057, 계획안 4.45 단계).

  질문      DM 또는 채널 멘션: 「4M 변경 신고 어떻게 해?」, 「절차: 출장 정산」
  답        등록된 절차 문서로만 답한다: 단계 · 담당 부서 · 필요 양식 · 소요 기간 · 근거 문서(필수)
            [도움됨] [부정확함] [과제에 할 일로 추가]
  못 찾음   추측하지 않고 「등록된 절차 없음」. 질문은 팀장 [절차 등록 요청] 목록과 DM 에 쌓는다.
            회사 지식창고(RAG tier=company)에서 관련 문서 이름이 나오면 함께 알려 주되 내용으로 답하지 않는다.
  부정확함  팀장 검토 목록과 DM 으로 넘긴다.
  작성 담당 팀장이 절차마다 작성 담당을 정하면 담당에게 [양식 받기] [본문 등록] DM.

답은 언어 모델을 거치지 않고 등록 문서를 그대로 옮긴다(지어낼 여지를 두지 않음, 비용 없음).
블록 생성과 판정은 이 모듈, Slack 호출은 adapters/slack_procedures.py.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from typing import Any, Optional

from .procedures import GENERIC, PREFIX, is_procedure_question, strip_prefix, template_text
from .slack_blocks import action_value, button, escape
from .work_calendar import KST

log = logging.getLogger("rdax.procedures")

RATE = "ax_proc_rate"              # value {"a": ask id, "r": helpful|inaccurate}
RATE_VIEW = "ax_proc_rate_view"
CHECKLIST = "ax_proc_checklist"    # value {"a": ask id}
CHECKLIST_VIEW = "ax_proc_checklist_view"
TEMPLATE = "ax_proc_template"      # value {"p": procedure id}: 양식(지금 본문) DM 으로 받기
BODY = "ax_proc_body"              # value {"p"}: 본문 등록 창
BODY_VIEW = "ax_proc_body_view"
ADD = "ax_proc_add"                # 팀장: 절차 붙여 넣기 창
ADD_VIEW = "ax_proc_add_view"
OWNER = "ax_proc_owner"            # 팀장 App Home: 작성 담당 고르기 (block_id = po_<절차 id>)
MENU = "ax_proc_menu"              # 팀장 App Home: 이름 · 별칭 / 빼기 · 다시 넣기
EDIT_VIEW = "ax_proc_edit_view"
REVIEW_DONE = "ax_proc_review_done"  # 팀장 App Home: 요청 · 검토 닫기
CHANGE_NEED = "manage_users_permissions"
MODAL_BODY_MAX = 3000
RAG_TIMEOUT_S = 8
LIST = re.compile(r"^(?:등록된\s*)?(?:절차|프로세스)?\s*(?:목록|리스트)|무슨\s*절차|어떤\s*절차(?:가|들이)?\s*있|뭐가\s*있")


def _section(text: str, accessory: Optional[dict[str, Any]] = None, block_id: str = "") -> dict[str, Any]:
    b: dict[str, Any] = {"type": "section", "text": {"type": "mrkdwn", "text": text[:2900]}}
    if accessory:
        b["accessory"] = accessory
    if block_id:
        b["block_id"] = block_id
    return b


def _context(text: str) -> dict[str, Any]:
    return {"type": "context", "elements": [{"type": "mrkdwn", "text": text[:2900]}]}


def _link(src: dict[str, Any]) -> str:
    label = escape(src.get("label") or "근거 문서")
    url = src.get("url") or ""
    return f"<{url}|{label}>" if url else label


class ProcedureHelper:
    def __init__(self, engine: Any):
        self.engine = engine

    @property
    def store(self) -> Any:
        return self.engine.procedures

    @property
    def enabled(self) -> bool:
        return bool(getattr(self.engine.settings, "procedure_helper_enabled", True))

    # ------------------------------------------------------------------ 질문 판정
    def wants(self, text: str) -> bool:
        """절차 질문이면 True. 절차를 묻는 말이 있고, 절차 이름이 맞거나 「절차 · 양식」을 직접 물을 때만."""
        if not self.enabled or not (text or "").strip():
            return False
        if PREFIX.match(text):
            return True
        if not is_procedure_question(text):
            return False
        proc, _ = self.store.best_match(text)
        return proc is not None or bool(GENERIC.search(text))

    # ------------------------------------------------------------------ 답
    async def answer(self, question: str, user: Optional[dict[str, Any]], *, slack_user: str = "",
                     place: str = "dm") -> dict[str, Any]:
        """{"text", "blocks", "ask"}. 등록 문서가 없으면 추측하지 않는다."""
        q = strip_prefix(question)[:300] or question.strip()[:300]
        email = (user or {}).get("email", "")
        if LIST.search(q) or not strip_prefix(question):
            return self.list_answer()
        proc, _ = self.store.best_match(q)
        if proc is not None and proc["ready"]:
            ask = self.store.log_ask(q, email=email, slack_user=slack_user, place=place, procedure=proc,
                                     outcome="answered")
            text, blocks = self.answer_blocks(proc, ask)
            return {"text": text, "blocks": blocks, "ask": ask}
        outcome = "empty" if proc is not None else "none"
        ask = self.store.log_ask(q, email=email, slack_user=slack_user, place=place, procedure=proc, outcome=outcome)
        if proc is not None:
            owner = self.names([proc["owner_email"]]) if proc["owner_email"] else "미지정"
            head = (f"「{escape(proc['title'])}」 절차는 아직 본문이 등록되지 않았습니다(작성 담당: {escape(owner)}).\n"
                    "추측으로 답하지 않고 팀장에게 등록 요청을 넘겼습니다.")
        else:
            head = "*등록된 절차 없음*\n이 질문에 맞는 회사 절차 문서가 아직 없어 추측으로 답하지 않습니다. 팀장에게 등록 요청을 넘겼습니다."
        hints = await self.related_docs(q)
        blocks = [_section(head)]
        if hints:
            blocks.append(_context("회사 지식창고에서 관련 있어 보이는 문서: " + ", ".join(escape(h) for h in hints)
                                   + " (내용 확인은 담당 부서에 요청해 주세요)"))
        self.request_registration(ask, user, proc)
        return {"text": head.replace("*", ""), "blocks": blocks, "ask": ask}

    def list_answer(self) -> dict[str, Any]:
        ready = [p for p in self.store.list() if p["ready"]]
        if not ready:
            text = "아직 본문까지 등록된 회사 절차가 없습니다."
            return {"text": text, "blocks": [_section(text)], "ask": None}
        lines = "\n".join(f"• {escape(p['title'])}" + (f" ({escape(', '.join(p['aliases'][:3]))})" if p["aliases"] else "")
                          for p in ready)
        text = f"등록된 회사 절차 {len(ready)}건입니다. 「절차: 이름」이나 「○○ 어떻게 해?」로 물어 주세요."
        return {"text": text, "blocks": [_section(f"*{text}*\n{lines}")], "ask": None}

    def answer_blocks(self, proc: dict[str, Any], ask: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
        p = proc["parsed"]
        fields = []
        for label, value in (("담당 부서", p.get("dept")), ("소요 기간", p.get("duration")),
                             ("필요 양식", ", ".join(p.get("forms") or []))):
            if value:
                fields.append({"type": "mrkdwn", "text": f"*{label}*\n{escape(value)}"})
        steps = "\n".join(f"{i}. {escape(s)}" for i, s in enumerate(p.get("steps") or [], 1))
        blocks: list[dict[str, Any]] = [_section(f"*{escape(proc['title'])}*")]
        if fields:
            blocks.append({"type": "section", "fields": fields[:10]})
        blocks.append(_section("*단계*\n" + steps))
        if p.get("notes"):
            blocks.append(_section("*유의 사항*\n" + "\n".join(f"• {escape(n)}" for n in p["notes"])))
        updated = (proc.get("updated_at") or "")[:10]
        blocks.append(_context("근거: " + " · ".join(_link(s) for s in p.get("sources") or [])
                               + f"  |  AX 절차 문서 {proc['version']}판 ({updated})"))
        blocks.append({"type": "actions", "block_id": f"pa_{ask['id']}", "elements": [
            button("도움됨", RATE, action_value(a=ask["id"], r="helpful")),
            button("부정확함", RATE, action_value(a=ask["id"], r="inaccurate")),
            button("과제에 할 일로 추가", CHECKLIST, action_value(a=ask["id"]))]})
        text = f"{proc['title']} 절차: " + " → ".join(p.get("steps") or [])[:300]
        return text, blocks

    async def related_docs(self, question: str) -> list[str]:
        """회사 지식창고 문서 이름만 (최대 3). 내용은 답에 쓰지 않는다. MCP 가 없거나 느리면 빈 목록."""
        mcp = getattr(self.engine, "mcp", None)
        if mcp is None:
            return []
        try:
            docs = await asyncio.wait_for(mcp.search_knowledge(question, "GLOBAL", tiers=["company"], top_k=3),
                                          RAG_TIMEOUT_S)
        except Exception:  # noqa: BLE001
            log.debug("회사 지식창고 검색 실패", exc_info=True)
            return []
        names: list[str] = []
        for d in docs or []:
            name = (d.get("source_file") or (d.get("metadata") or {}).get("source_file") or "").strip()
            if name and name not in names:
                names.append(name[:80])
        return names[:3]

    # ------------------------------------------------------------------ 팀장 요청 · 검토
    def leads(self) -> list[dict[str, Any]]:
        return [u for u in self.engine.ops.list_users() if u.get("is_active") and u.get("role") == "lead"]

    def names(self, emails: list[str]) -> str:
        users = {u["email"].lower(): u for u in self.engine.ops.list_users()}
        return ", ".join((users.get(e) or {}).get("display_name") or e for e in emails if e) or "미지정"

    def _to_leads(self, text: str, ref: str) -> int:
        n = 0
        for lead in self.leads():
            self.engine.notices.submit(lead["email"], "procedure", text, slack_user_id=lead.get("slack_user_id") or "",
                                       ref=ref)
            n += 1
        self._flush()
        return n

    def request_registration(self, ask: dict[str, Any], user: Optional[dict[str, Any]],
                             proc: Optional[dict[str, Any]]) -> int:
        who = (user or {}).get("display_name") or (user or {}).get("email") or "팀원"
        what = f"「{proc['title']}」 본문 미등록" if proc else "맞는 절차 없음"
        return self._to_leads(f"[절차 등록 요청] {who}: 「{ask['question']}」 ({what})", f"procask:{ask['id']}")

    def rate(self, aid: str, rating: str, user: dict[str, Any], note: str = "") -> dict[str, Any]:
        ask = self.store.rate(aid, rating, email=user.get("email", ""), note=note)
        if rating == "inaccurate":
            proc = self.store.get(ask["procedure_id"]) if ask["procedure_id"] else None
            title = proc["title"] if proc else "(절차 없음)"
            who = user.get("display_name") or user.get("email") or "팀원"
            self._to_leads(f"[절차 답변 검토] {who}: 「{ask['question']}」 → 「{title}」 {ask['version']}판이 부정확하다고 함"
                           + (f" · {note.strip()}" if note.strip() else ""), f"procrate:{aid}")
        return ask

    @staticmethod
    def rated_blocks(blocks: list[dict[str, Any]], ask: dict[str, Any]) -> list[dict[str, Any]]:
        """평가 뒤 답 메시지: 평가 버튼 자리에 결과 한 줄. [과제에 할 일로 추가]는 남긴다."""
        word = "도움됨" if ask["rating"] == "helpful" else "부정확함 · 팀장 검토로 넘김"
        out: list[dict[str, Any]] = []
        for b in blocks or []:
            if b.get("type") == "actions" and str(b.get("block_id", "")).startswith("pa_"):
                rest = [e for e in b.get("elements", []) if e.get("action_id") != RATE]
                out.append(_context(f"평가: {word}"))
                if rest:
                    out.append({**b, "elements": rest})
            else:
                out.append(b)
        return out

    # ------------------------------------------------------------------ 할 일로 추가
    def checklist_projects(self, user: dict[str, Any]) -> list[dict[str, str]]:
        """할 일을 넣을 수 있는 과제: 볼 수 있고, 일정 관리 권한이 있거나 과제 담당자인 진행 중 과제."""
        from .slack_actions import can, visible

        manage = can(self.engine, user, "manage_milestones_meetings")
        owners = self.engine.ops.project_owners()
        meta = self.engine.ax.all_project_meta() if hasattr(self.engine.ax, "all_project_meta") else {}
        email = (user.get("email") or "").lower()
        out: list[dict[str, str]] = []
        for row in self.engine.bb.list_project_rows():
            pid = row["project_id"]
            if (meta.get(pid) or {}).get("lifecycle_stage") == "ARCHIVED" or not visible(self.engine, user, pid):
                continue
            if not manage and (owners.get(pid) or {}).get("owner_email", "").lower() != email:
                continue
            out.append({"id": pid, "name": (row["project"].project_name or pid)[:70]})
        return out[:100]

    def add_checklist(self, aid: str, project_id: str, user: dict[str, Any]) -> dict[str, Any]:
        ask = self.store.ask(aid)
        if ask is None or ask["outcome"] != "answered":
            raise KeyError(aid)
        if project_id not in {p["id"] for p in self.checklist_projects(user)}:
            raise PermissionError("이 과제에 할 일을 추가할 권한이 없습니다.")
        proc = self.store.get(ask["procedure_id"])
        if proc is None or not proc["ready"]:
            raise KeyError(aid)
        p = proc["parsed"]
        notes = "\n".join([f"☐ {i}. {s}" for i, s in enumerate(p.get("steps") or [], 1)]
                          + [""] + ["근거: " + ", ".join(s["label"] for s in p.get("sources") or [])]
                          + [f"(AX 절차 문서 「{proc['title']}」 {proc['version']}판에서 추가)"])
        return self.engine.ops.upsert_item(item_type="milestone", project_id=project_id, title=f"[절차] {proc['title']}",
                                           agenda_or_notes=notes, source="manual", actor=user.get("email", ""),
                                           owner_email=user.get("email", ""))

    # ------------------------------------------------------------------ 절차 관리 (팀장 · 작성 담당, 웹과 Slack 공통)
    def _record(self, title: str, changes: list[dict[str, Any]], verb: str) -> None:
        if changes:
            self.engine.changes.record(area="team", entity="procedure", label="절차 문서", title=title,
                                       action="update", verb=verb, changes=changes, need=CHANGE_NEED)

    def add_titles(self, text: str, by: str) -> list[dict[str, Any]]:
        from .change_log import change
        from .weekly_report import parse_item_lines

        added = self.store.add(parse_item_lines(text), by=by)
        for p in added:
            self._record(p["title"], [change("절차", "", p["title"])], "등록")
        return added

    def edit(self, pid: str, *, by: str, title: Optional[str] = None, aliases: Optional[list[str]] = None,
             owner: Optional[str] = None, active: Optional[bool] = None) -> dict[str, Any]:
        """작성 담당은 AX 에 등록된 활성 계정만. 담당이 바뀌면 새 담당에게 [양식 받기] [본문 등록] DM."""
        from .change_log import change, switched

        before = self.store.get(pid)
        if before is None:
            raise KeyError(pid)
        if owner is not None:
            owner = owner.strip().lower()
            active_users = {u["email"].lower() for u in self.engine.ops.list_users() if u.get("is_active")}
            if owner and owner not in active_users:
                raise ValueError("AX 에 등록되지 않은 작성 담당: " + owner)
        if aliases is not None:
            aliases = list(dict.fromkeys(a.strip()[:60] for a in aliases if a and a.strip()))[:10]
        after = self.store.update(pid, title=title, aliases=aliases, owner=owner, active=active, by=by)
        changes: list[dict[str, Any]] = []
        if before["title"] != after["title"]:
            changes.append(change("이름", before["title"], after["title"]))
        if before["aliases"] != after["aliases"]:
            changes.append(change("별칭", ", ".join(before["aliases"]), ", ".join(after["aliases"])))
        if before["owner_email"] != after["owner_email"]:
            changes.append(change("작성 담당", self.names([before["owner_email"]]), self.names([after["owner_email"]])))
        changes += switched("도우미 답변", before["active"], after["active"], ("뺌", "넣음"))
        self._record(after["title"], changes, "수정")
        if after["owner_email"] and after["owner_email"] != before["owner_email"] and after["owner_email"] != by.lower():
            self.notify_owner(after)
        return after

    def can_write(self, user: Optional[dict[str, Any]], proc: dict[str, Any]) -> bool:
        if not user or not user.get("is_active"):
            return False
        return user.get("role") == "lead" or (proc["owner_email"] and proc["owner_email"] == user["email"].lower())

    def set_body(self, pid: str, body: str, user: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        from .change_log import change
        from .slack_actions import close_ref

        proc = self.store.get(pid)
        if proc is None:
            raise KeyError(pid)
        if not self.can_write(user, proc):
            raise PermissionError("팀장 또는 이 절차의 작성 담당만 본문을 등록할 수 있습니다.")
        after, errors = self.store.set_body(pid, body, by=user["email"])
        if errors:
            return after, errors
        before_v = f"{proc['version']}판" if proc["version"] else "미등록"
        self._record(after["title"], [change("본문", before_v, f"{after['version']}판")], "본문 등록")
        close_ref(self.engine, f"procowner:{pid}", f"본문 {after['version']}판 등록됨",
                  user.get("display_name") or user["email"])
        return after, []

    def notify_owner(self, proc: dict[str, Any]) -> bool:
        user = self.engine.ops.get_user(proc["owner_email"])
        if not user or not user.get("slack_user_id"):
            return False
        text = (f"「{proc['title']}」 절차 문서의 작성 담당으로 지정되었습니다. 양식을 받아 채운 뒤 본문을 등록해 주세요. "
                "등록하면 팀원이 @AX 에게 이 절차를 물을 때 그 문서로 답합니다.")
        self.engine.notices.submit(user["email"], "procedure_owner", text, slack_user_id=user["slack_user_id"],
                                   ref=f"procowner:{proc['id']}",
                                   blocks=[_section(escape(text)), {"type": "actions", "elements": [
                                       button("양식 받기", TEMPLATE, action_value(p=proc["id"])),
                                       button("본문 등록", BODY, action_value(p=proc["id"]), style="primary")]}])
        self._flush()
        return True

    def template_for(self, proc: dict[str, Any]) -> str:
        return proc["body"] or template_text(proc["title"])

    def close_review(self, aid: str, by: str) -> dict[str, Any]:
        from .slack_actions import close_ref

        ask = self.store.close_review(aid, by=by)
        for ref in (f"procask:{aid}", f"procrate:{aid}"):
            close_ref(self.engine, ref, "처리함", self.names([by]))
        return ask

    def _flush(self) -> None:
        from .slack_actions import _flush

        _flush(self.engine)

    # ------------------------------------------------------------------ App Home
    def home_section(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        out: list[dict[str, Any]] = []
        mine = self.store.owned_by(user.get("email", ""))
        if mine:
            out.append({"type": "divider"})
            out.append(_section("*내가 맡은 절차 문서*\n양식을 채워 본문을 등록하면 @AX 가 그 문서로 답합니다."))
            for p in mine[:10]:
                state = f"{p['version']}판 등록" if p["ready"] else "본문 미등록"
                out.append(_section(f"• {escape(p['title'])} · {state}",
                                    button("본문 등록", BODY, action_value(p=p["id"]), style="" if p["ready"] else "primary")))
        if user.get("role") == "lead":
            out += self.lead_section()
        return out

    def lead_section(self) -> list[dict[str, Any]]:
        users = {u["email"].lower(): u for u in self.engine.ops.list_users()}
        procs = self.store.list(include_inactive=True)
        st = self.store.stats()
        ready = sum(p["ready"] for p in procs if p["active"])
        active = sum(p["active"] for p in procs)
        head = (f"*절차 문서 · 작성 담당* (팀장)\n본문 등록 {ready}/{active}건 · 받은 질문 {st['asked']}건 "
                f"(답함 {st['answered']} · 도움됨 {st['helpful']} · 부정확 {st['inaccurate']})\n"
                "작성 담당을 고르면 그 사람에게 양식과 [본문 등록] DM 이 갑니다.")
        out: list[dict[str, Any]] = [{"type": "divider"}, _section(head, button("절차 추가", ADD, "1"))]
        if not procs:
            out.append(_section("아직 절차가 없습니다. [절차 추가]에서 절차 이름을 한 줄에 하나씩 붙여 넣어 주세요."))
        for p in procs[:12]:
            state = f"{p['version']}판" if p["ready"] else "본문 미등록"
            title = escape(p["title"]) if p["active"] else f"~{escape(p['title'])}~ (빠짐)"
            menu = {"type": "overflow", "action_id": MENU, "options": [
                {"text": {"type": "plain_text", "text": "이름 · 별칭 고치기"}, "value": f"edit|{p['id']}"},
                {"text": {"type": "plain_text", "text": "본문 등록"}, "value": f"body|{p['id']}"},
                {"text": {"type": "plain_text", "text": "다시 넣기" if not p["active"] else "답변에서 빼기"},
                 "value": f"{'show' if not p['active'] else 'hide'}|{p['id']}"}]}
            alias = f"\n별칭: {escape(', '.join(p['aliases']))}" if p["aliases"] else ""
            out.append(_section(f"*{title}* · {state}{alias}", menu))
            if p["active"]:
                picker: dict[str, Any] = {"type": "users_select", "action_id": OWNER,
                                          "placeholder": {"type": "plain_text", "text": "작성 담당 고르기"}}
                sid = users.get(p["owner_email"], {}).get("slack_user_id")
                if sid:
                    picker["initial_user"] = sid
                out.append({"type": "actions", "block_id": f"po_{p['id']}", "elements": [picker]})
        reviews = self.store.open_reviews(5)
        if reviews:
            out.append(_section(f"*절차 등록 요청 · 답변 검토* {len(self.store.open_reviews())}건"))
            for r in reviews:
                kind = "부정확 답변" if r["rating"] == "inaccurate" else "등록 요청"
                who = self.names([r["email"]]) if r["email"] else "팀원"
                out.append(_section(f"• [{kind}] {escape(who)}: 「{escape(r['question'])}」"
                                    + (f" · {escape(r['rating_note'])}" if r["rating_note"] else ""),
                                    button("닫기", REVIEW_DONE, action_value(a=r["id"]))))
        return out

    # ------------------------------------------------------------------ 창
    def add_modal(self) -> dict[str, Any]:
        return {"type": "modal", "callback_id": ADD_VIEW, "title": {"type": "plain_text", "text": "절차 추가"},
                "submit": {"type": "plain_text", "text": "추가"}, "close": {"type": "plain_text", "text": "취소"},
                "blocks": [
                    _section("절차 이름을 한 줄에 하나씩 붙여 넣어 주세요. 번호 · 글머리표는 빼고, 이미 있는 이름은 건너뜁니다. "
                             "본문은 작성 담당이 양식을 채워 따로 등록합니다."),
                    {"type": "input", "block_id": "titles", "label": {"type": "plain_text", "text": "절차 이름"},
                     "element": {"type": "plain_text_input", "action_id": "v", "multiline": True, "max_length": 3000}}]}

    def body_modal(self, proc: dict[str, Any]) -> dict[str, Any]:
        initial = self.template_for(proc)[:MODAL_BODY_MAX]
        return {"type": "modal", "callback_id": BODY_VIEW, "private_metadata": proc["id"],
                "title": {"type": "plain_text", "text": "절차 본문 등록"},
                "submit": {"type": "plain_text", "text": "등록"}, "close": {"type": "plain_text", "text": "취소"},
                "blocks": [
                    _section(f"*{escape(proc['title'])}*\n양식의 각 줄을 채워 주세요. 「근거:」 줄에는 규정 · 양식 문서 이름과 "
                             "링크를 「이름 | 링크」로 적습니다. 근거가 없으면 등록되지 않습니다. 3,000자를 넘는 본문은 AX 웹에서 올려 주세요."),
                    {"type": "input", "block_id": "body", "label": {"type": "plain_text", "text": "본문"},
                     "element": {"type": "plain_text_input", "action_id": "v", "multiline": True,
                                 "max_length": MODAL_BODY_MAX, "initial_value": initial}}]}

    def edit_modal(self, proc: dict[str, Any]) -> dict[str, Any]:
        return {"type": "modal", "callback_id": EDIT_VIEW, "private_metadata": proc["id"],
                "title": {"type": "plain_text", "text": "절차 이름 · 별칭"},
                "submit": {"type": "plain_text", "text": "저장"}, "close": {"type": "plain_text", "text": "취소"},
                "blocks": [
                    {"type": "input", "block_id": "title", "label": {"type": "plain_text", "text": "절차 이름"},
                     "element": {"type": "plain_text_input", "action_id": "v", "max_length": 120,
                                 "initial_value": proc["title"]}},
                    {"type": "input", "block_id": "aliases", "optional": True,
                     "label": {"type": "plain_text", "text": "별칭 (쉼표로 구분)"},
                     "element": {"type": "plain_text_input", "action_id": "v", "max_length": 500,
                                 **({"initial_value": ", ".join(proc["aliases"])} if proc["aliases"] else {})}}]}

    def rate_modal(self, meta: str) -> dict[str, Any]:
        return {"type": "modal", "callback_id": RATE_VIEW, "private_metadata": meta,
                "title": {"type": "plain_text", "text": "부정확한 답변"},
                "submit": {"type": "plain_text", "text": "보내기"}, "close": {"type": "plain_text", "text": "취소"},
                "blocks": [_section("어디가 틀렸는지 적어 주시면 팀장 검토에 함께 넘깁니다."),
                           {"type": "input", "block_id": "note", "optional": True,
                            "label": {"type": "plain_text", "text": "틀린 점"},
                            "element": {"type": "plain_text_input", "action_id": "v", "multiline": True,
                                        "max_length": 500}}]}

    def checklist_modal(self, projects: list[dict[str, str]], meta: str) -> dict[str, Any]:
        return {"type": "modal", "callback_id": CHECKLIST_VIEW, "private_metadata": meta,
                "title": {"type": "plain_text", "text": "과제에 할 일로 추가"},
                "submit": {"type": "plain_text", "text": "추가"}, "close": {"type": "plain_text", "text": "취소"},
                "blocks": [_section("절차의 단계를 체크 목록으로 담은 할 일 하나를 과제 일정에 추가합니다. 담당은 본인입니다."),
                           {"type": "input", "block_id": "project", "label": {"type": "plain_text", "text": "과제"},
                            "element": {"type": "static_select", "action_id": "v", "options": [
                                {"text": {"type": "plain_text", "text": p["name"][:75]}, "value": p["id"]}
                                for p in projects]}}]}

    @staticmethod
    def stamp() -> str:
        return datetime.now(KST).strftime("%m/%d %H:%M")
