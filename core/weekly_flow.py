"""Platform 4.42.0 · 주간업무보고 Slack 흐름 (ADR 054).

  목 15:00  weekly_ask     담당자마다 DM: 맡은 과제와 이번 주 계획(지난 보고의 「다음 주 계획」) + [작성하기]
  금 09:00  weekly_remind  아직 다 내지 않은 담당자에게 한 번 더 (그날 연차 · 출장이면 건너뜀)
  금 10:00  weekly_status  팀장 DM: 제출 N/M, 미제출자, 담당 미지정 과제

[작성하기] 창은 과제마다 「계획대로 완료」 체크, 실적, 다음 주 계획 칸을 둔다. 체크하고 실적을 비우면 이번 주 계획을
실적으로 쓴다. 제출하면 DM 의 [작성하기] 를 「제출함 · 수정하기」로 바꾼다. 블록 생성과 입력 해석은 이 모듈이,
Slack 호출은 adapters/slack_weekly.py 가 맡는다.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from .morning_briefing import short_day
from .slack_blocks import escape, summary
from .weekly_report import report_week
from .work_calendar import KST

log = logging.getLogger("rdax.weekly")

OPEN = "ax_weekly_open"
SUBMIT_VIEW = "ax_weekly_submit"
OWNERS = "ax_weekly_owners"        # 팀장 App Home: 과제별 담당자 고르기 (block_id = wo_<과제 id>)
ITEM_MENU = "ax_weekly_item"       # 팀장 App Home: 이름 바꾸기 · 숨기기
ADD = "ax_weekly_add"              # 팀장 App Home: 과제 붙여 넣기 창 열기
ADD_VIEW = "ax_weekly_add_view"
RENAME_VIEW = "ax_weekly_rename_view"
TEMPLATE = "ax_weekly_template"         # 4.44 팀장 App Home: 양식 올리기 창 열기
TEMPLATE_VIEW = "ax_weekly_template_view"
IMPORT = "ax_weekly_import"             # 4.44 양식의 과제 머리 줄을 보고 과제로 가져오기
DRAFT = "ax_weekly_draft"               # 4.44 지금 입력으로 초안 만들어 DM 으로 받기
MAX_TEMPLATE_BYTES = 30 * 1024 * 1024
SKIP_HEADINGS = ("기타",)
MAX_MODAL_ITEMS = 12
CHANGE_NEED = "manage_users_permissions"


def _section(text: str, accessory: Optional[dict[str, Any]] = None, block_id: str = "") -> dict[str, Any]:
    b: dict[str, Any] = {"type": "section", "text": {"type": "mrkdwn", "text": text[:2900]}}
    if accessory:
        b["accessory"] = accessory
    if block_id:
        b["block_id"] = block_id
    return b


def _button(label: str, action_id: str, value: str, style: str = "") -> dict[str, Any]:
    b = {"type": "button", "text": {"type": "plain_text", "text": label}, "action_id": action_id, "value": value}
    if style:
        b["style"] = style
    return b


class WeeklyFlow:
    def __init__(self, engine: Any):
        self.engine = engine

    # ------------------------------------------------------------------ 과제 관리 (팀장 · 웹과 Slack 공통)
    def _record(self, title: str, changes: list[dict[str, Any]], verb: str) -> None:
        if changes:
            self.engine.changes.record(area="team", entity="report_item", label="주간보고 과제", title=title,
                                       action="update", verb=verb, changes=changes, need=CHANGE_NEED)

    def owner_names(self, emails: list[str]) -> str:
        users = {u["email"].lower(): u for u in self.engine.ops.list_users()}
        return ", ".join((users.get(e) or {}).get("display_name") or e for e in emails) or "미지정"

    def add_items(self, text: str, by: str) -> list[dict[str, Any]]:
        from .change_log import change
        from .weekly_report import parse_item_lines

        added = self.store.add_items(parse_item_lines(text), by=by)
        for it in added:
            self._record(it["title"], [change("과제", "", it["title"])], "등록")
        return added

    def set_item(self, item_id: str, *, title: Optional[str] = None, owners: Optional[list[str]] = None,
                 active: Optional[bool] = None, sort_order: Optional[int] = None,
                 project_ids: Optional[list[str]] = None, by: str = "") -> dict[str, Any]:
        """담당자는 AX 에 등록된 활성 계정만. 바뀐 값은 변경 이력(팀 설정)에 남는다."""
        from .change_log import change, switched

        before = self.store.get_item(item_id)
        if before is None:
            raise KeyError(item_id)
        if owners is not None:
            active_users = {u["email"].lower() for u in self.engine.ops.list_users() if u.get("is_active")}
            owners = list(dict.fromkeys(o.strip().lower() for o in owners if o and o.strip()))
            unknown = [o for o in owners if o not in active_users]
            if unknown:
                raise ValueError("AX 에 등록되지 않은 담당자: " + ", ".join(unknown))
        before_links = self.store.projects_of(item_id)
        if project_ids is not None:
            known = self.project_names()
            unknown = [p for p in project_ids if p and p.strip() not in known]
            if unknown:
                raise ValueError("AX 에 없는 과제: " + ", ".join(unknown))
            self.store.link_projects(item_id, project_ids, by=by)
        after = self.store.update_item(item_id, title=title, owners=owners, active=active, sort_order=sort_order)
        changes: list[dict[str, Any]] = []
        after_links = self.store.projects_of(item_id)
        if before_links != after_links:
            names = self.project_names()
            changes.append(change("연결 과제", [names.get(p, p) for p in before_links], [names.get(p, p) for p in after_links]))
        if before["title"] != after["title"]:
            changes.append(change("이름", before["title"], after["title"]))
        if before["owners"] != after["owners"]:
            changes.append(change("담당자", self.owner_names(before["owners"]), self.owner_names(after["owners"])))
        changes += switched("보고에 넣기", before["active"], after["active"], ("숨김", "넣음"))
        if before["sort_order"] != after["sort_order"]:
            changes.append(change("순서", str(before["sort_order"]), str(after["sort_order"])))
        self._record(after["title"], changes, "수정")
        return after

    @property
    def store(self) -> Any:
        return self.engine.weekly

    def deadline_text(self, week: date) -> str:
        due = getattr(self.engine.settings, "weekly_due_time", "09:00")
        return f"{short_day(week.isoformat())} {due}"

    # ------------------------------------------------------------------ Engine 4.13.0 설정 점검 · 과제 연결
    def project_names(self) -> dict[str, str]:
        try:
            return {r["project"].project_id: r["project"].project_name for r in self.engine.bb.list_project_rows(False)}
        except Exception:  # noqa: BLE001
            return {}

    def project_candidates(self, title: str, limit: int = 3) -> list[dict[str, Any]]:
        """이름이 비슷한 AX 과제 후보만 보여 준다. 자동으로 잇지 않는다."""
        import difflib

        def norm(t: str) -> str:
            return "".join(ch for ch in (t or "").lower() if ch.isalnum())

        want = norm(title)
        scored = []
        for pid, name in self.project_names().items():
            got = norm(name)
            if not want or not got:
                continue
            score = difflib.SequenceMatcher(None, want, got).ratio()
            if want in got or got in want:
                score = max(score, 0.8)
            if score >= 0.5:
                scored.append({"project_id": pid, "name": name, "score": round(score, 2)})
        return sorted(scored, key=lambda x: -x["score"])[:limit]

    def setup_check(self) -> dict[str, Any]:
        """계획안 2절 시작 조건 중 코드로 확인할 수 있는 것. 운영 양식 · 등록 이력 대조는 서버 PC 에서 사람이 한다."""
        tpl = self.store.template()
        items = self.store.items()
        issues: list[dict[str, str]] = []
        if tpl is None:
            issues.append({"key": "template", "text": "주간보고 양식이 등록되지 않았습니다. 일반 글 초안만 만들고 양식 적용 성공으로 표시하지 않습니다."})
        elif not Path(tpl["stored_path"]).exists():
            issues.append({"key": "template_file", "text": f"등록한 양식 파일({tpl['filename']})을 서버에서 찾지 못했습니다. 다시 올려 주세요."})
        if not items:
            issues.append({"key": "items", "text": "활성 보고 과제가 없습니다."})
        rows = []
        for it in items:
            links = self.store.projects_of(it["id"])
            if not it["owners"]:
                issues.append({"key": f"owner:{it['id']}", "text": f"「{it['title']}」 담당자가 없습니다."})
            if not links:
                issues.append({"key": f"link:{it['id']}", "text": f"「{it['title']}」에 연결한 AX 과제가 없습니다. 지난 계획만 근거로 씁니다."})
            rows.append({"id": it["id"], "title": it["title"], "owners": it["owners"], "project_ids": links,
                         "candidates": [] if links else self.project_candidates(it["title"])})
        from .weekly_collect import template_map

        boxes = ((tpl or {}).get("analysis") or {}).get("boxes") or {}
        tmap = template_map(items, boxes.get("headings") or {}, SKIP_HEADINGS) if boxes else None
        if tmap:   # 4.18.0: 같은 이름 · 비슷한 이름 · 양식에 없음 · 등록 안 됨 (자동으로 잇지 않음)
            missing = [r["title"] for r in tmap["items"] if r["status"] == "missing"]
            if missing:
                issues.append({"key": "template_items", "text": "양식에 없는 보고 과제: " + ", ".join(missing[:6])})
            similar = [r["title"] for r in tmap["items"] if r["status"] == "similar"]
            if similar:
                issues.append({"key": "template_similar", "text": "양식 머리 줄과 이름이 조금 다른 과제: " + ", ".join(similar[:6])})
            loose = [h["heading"] for h in tmap["headings"] if not h["skip"]]
            if loose:
                issues.append({"key": "template_loose", "text": "양식에는 있으나 보고 과제로 등록하지 않은 머리 줄: " + ", ".join(loose[:6])})
        for r in rows:
            r["co_owned"] = len(r["owners"]) > 1   # 공동 담당: 본인 이름으로 남은 기록만 각자의 근거
        info = (tpl or {}).get("analysis") or {}
        return {"ready": not any(i["key"] in ("template", "template_file", "items") for i in issues),
                "template": {"filename": tpl["filename"], "uploaded_at": tpl["uploaded_at"], "uploaded_by": tpl["uploaded_by"],
                             "sha256": tpl["sha256"][:12], "mode": info.get("mode", ""), "slides": info.get("slides", 0),
                             "file_present": Path(tpl["stored_path"]).exists(), "warnings": info.get("warnings") or []}
                if tpl else None,
                "items": rows, "issues": issues, "map": tmap}

    # ------------------------------------------------------------------ Engine 4.13.0 개인 초안 (본인만)
    STATE_LABEL = {"preparing": "준비 중", "queued": "작성 대기", "writing": "작성 중", "manual": "직접 작성",
                   "needs_check": "확인 필요", "ready": "제출 가능", "submitted": "제출됨", "confirmed": "팀장 확정"}

    def person_state(self, email: str, week: date, drafts: Optional[dict[str, Any]] = None,
                     run: Optional[dict[str, Any]] = None) -> str:
        """개인 초안 흐름의 지금 단계. 저장하지 않고 초안 · 제출 · 잠금 · 예약 실행 기록에서 매번 계산한다."""
        if self.store.is_locked(week):
            return "confirmed"
        items = self.store.items_for(email)
        if not items:
            return "preparing"
        drafts = self.store.personal_drafts(week, email) if drafts is None else drafts
        entries = {e["item_id"]: e for e in self.store.entries(week, email=email)}

        def submitted(iid: str) -> bool:
            e, d = entries.get(iid), drafts.get(iid)
            return bool(e) and (not d or (d["result"].strip(), d["plan"].strip()) == (e["result"], e["plan"]))

        if all(submitted(i["id"]) for i in items):
            return "submitted"
        run = run or {}
        if run.get("state") == "running":
            return "writing"
        if any((drafts.get(i["id"]) or {}).get("question", {}).get("text") and
               not (drafts.get(i["id"]) or {}).get("question", {}).get("answer") for i in items):
            return "needs_check"
        if all((drafts.get(i["id"]) or {}).get("result") and (drafts.get(i["id"]) or {}).get("plan") for i in items):
            return "ready"
        if run.get("state") == "queued":
            return "queued"
        if run.get("state") in ("failed", "blocked") or drafts:
            return "manual"
        return "preparing"

    def draft_view(self, email: str, week: date, *, run: Optional[dict[str, Any]] = None,
                   now: Optional[datetime] = None) -> dict[str, Any]:
        """웹 코파일럿 · Slack 이 함께 쓰는 본인 초안 화면 자료. 근거는 개수와 종류만, 원문 링크는 서버가 권한을 다시 보고 만든다."""
        em = (email or "").strip().lower()
        drafts = self.store.personal_drafts(week, em)
        entries = {e["item_id"]: e for e in self.store.entries(week, email=em)}
        rows = []
        for it in self.store.items_for(em):
            d = drafts.get(it["id"]) or {}
            e = entries.get(it["id"]) or {}
            q = d.get("question") or {}
            rows.append({"id": it["id"], "title": it["title"],
                         "this_week_plan": self.store.last_plan(it["id"], em, week),
                         "draft": {"version": d.get("version", 0), "result": d.get("result", ""), "plan": d.get("plan", ""),
                                   "lines": d.get("lines", {}), "edited": d.get("edited", []),
                                   "warnings": d.get("warnings", []), "source": d.get("source", ""),
                                   "updated_at": d.get("updated_at", "")} if d else None,
                         "question": q if q.get("text") else None,
                         "proposal": (d.get("lines") or {}).get("proposal") if d else None,
                         "submitted": {"result": e["result"], "plan": e["plan"], "at": e["submitted_at"], "via": e["via"]}
                         if e else None})
        links = getattr(self.engine, "weekly_links", None)
        if links is not None and not self.store.is_locked(week):  # 5.0 단위 15: 열린 보낸 협조 요청 · 이미 끝난 요청이 남은 줄
            sent = links.sent_requests(em)
            for r in rows:
                r.update(links.support_view(em, r["id"], (r["draft"] or {}).get("result", "") + "\n" + (r["draft"] or {}).get("plan", ""),
                                            sent))
        if entries and not self.store.is_locked(week):  # 제출 뒤 새 근거: 본인에게 차이만 보인다(재제출은 본인 선택)
            from .weekly_evidence import collect

            used = self.store.submitted_refs(week, em)
            bundle = collect(self.engine, em, week, now or datetime.now(KST))
            for r in rows:
                if r["submitted"]:
                    item = next((i for i in bundle["items"] if i["item_id"] == r["id"]), {"evidence": []})
                    fresh = [e for e in item["evidence"] if e["source"] != "baseline" and e["id"] not in used.get(r["id"], set())
                             and e["section"] in ("this_week", "after_last_report") and e["occurred_at"] > r["submitted"]["at"]]
                    r["new_since_submit"] = [{"id": e["id"], "kind": e["kind"], "text": e["text"]} for e in fresh[:5]]
        if links is not None and drafts and not self.store.is_locked(week):  # 5.0 단위 15: 초안을 처음 본 시각(시범 지표)
            try:
                links.seen(em, week, drafts, (now or datetime.now(KST)).astimezone(timezone.utc).isoformat(timespec="seconds"))
            except Exception:  # noqa: BLE001 — 지표 실패가 초안 화면을 막지 않는다
                log.debug("주간보고 시범 지표 기록 생략", exc_info=True)
        state = self.person_state(em, week, drafts, run)
        open_q = sum(1 for r in rows if r["question"] and not r["question"].get("answer"))
        drafted = sum(1 for r in rows if r["draft"] and r["draft"]["result"])
        return {"week": week.isoformat(), "due": self.deadline_text(week), "locked": self.store.is_locked(week),
                "state": state, "state_label": self.STATE_LABEL[state], "items": rows,
                "summary": f"{len(rows)}개 중 {drafted}개 작성됨" + (f" · 확인 {open_q}건" if open_q else ""),
                "auto_submit": False}

    def submit_drafts(self, email: str, week: date, *, versions: Optional[dict[str, int]] = None,
                      via: str = "web") -> list[dict[str, Any]]:
        """확인한 판본을 기존 제출 경로로 낸다. 담당 · 잠금 · 판본 · 필수 칸 · 길이 · 미해결 질문을 다시 본다."""
        from .weekly_report import MAX_TEXT, DraftConflict

        em = (email or "").strip().lower()
        drafts = self.store.personal_drafts(week, em)
        items = self.store.items_for(em)
        if not items:
            raise ValueError("맡은 보고 과제가 없습니다.")
        answers: dict[str, dict[str, str]] = {}
        refs: dict[str, list[dict[str, Any]]] = {}
        for it in items:
            d = drafts.get(it["id"])
            if d is None:
                raise ValueError(f"「{it['title']}」 초안이 없습니다. 직접 적거나 초안을 만든 뒤 제출해 주세요.")
            want = (versions or {}).get(it["id"])
            if want is not None and int(want) != int(d["version"]):
                raise DraftConflict(d, {})
            q = d.get("question") or {}
            if q.get("text") and not q.get("answer"):
                raise ValueError(f"「{it['title']}」 확인 질문에 먼저 답해 주세요.")
            if not d["result"].strip() or not d["plan"].strip():
                raise ValueError(f"「{it['title']}」 실적과 다음 주 계획을 모두 채워 주세요.")
            if len(d["result"]) > MAX_TEXT or len(d["plan"]) > MAX_TEXT:
                raise ValueError(f"「{it['title']}」 글이 {MAX_TEXT}자를 넘습니다.")
            answers[it["id"]] = {"result": d["result"], "plan": d["plan"]}
            refs[it["id"]] = list((d.get("lines") or {}).get("evidence", {}).values())
        before = {e["item_id"]: (e["result"], e["plan"]) for e in self.store.entries(week, email=em)}
        saved = self.store.submit(week, em, answers, via=via, refs=refs)
        links = getattr(self.engine, "weekly_links", None)
        changed = {iid: drafts[iid] for iid, a in answers.items()
                   if before.get(iid) != (a["result"].strip()[:MAX_TEXT], a["plan"].strip()[:MAX_TEXT])}
        if links is not None and changed:  # 5.0 단위 15: 걸린 시간 · 다시 쓴 줄 · 완료 기록 없이 낸 줄(수만)
            try:
                links.record_submit(em, week, changed, via=via)
            except Exception:  # noqa: BLE001 — 지표 실패가 접수를 되돌리지 않는다
                log.warning("주간보고 시범 지표 기록 실패", exc_info=False)
        hl = getattr(self.engine, "history_learning", None)
        if hl is not None and changed:  # 5.0 단위 24: 동의한 시범 참여자만 제안 → 수정 → 저장을 잇는다(본문은 남기지 않음)
            try:
                hl.observe_weekly(em, week, changed)
            except Exception:  # noqa: BLE001 — 이력 기록 실패가 접수를 되돌리지 않는다
                log.warning("개인 이력 기록 실패", exc_info=False)
        return saved

    # ------------------------------------------------------------------ 요청 DM
    def ask_message(self, email: str, week: date, *, reminder: bool = False,
                    head: str = "") -> Optional[tuple[str, list[dict[str, Any]]]]:
        """요청 DM. Engine 4.13.0: 개인 초안이 있으면 「초안 확인」으로 바꾸고 확인할 질문 수를 먼저 보인다."""
        items = self.store.items_for(email)
        if not items:
            return None
        submitted = {e["item_id"] for e in self.store.entries(week, email=email)}
        drafts = self.store.personal_drafts(week, email)
        ready = [i for i in items if (drafts.get(i["id"]) or {}).get("result")]
        if ready and not head:
            asks = sum(1 for i in items if (drafts.get(i["id"]) or {}).get("question", {}).get("text")
                       and not drafts[i["id"]]["question"].get("answer"))
            head = (f"주간보고 초안이 준비됐습니다 · {len(items)}개 과제 중 {asks}건 확인 필요" if asks
                    else f"주간보고 초안이 준비됐습니다 · {len(ready)}/{len(items)}개 작성됨")
        head = ("아직 제출 전입니다 · " if reminder else "") + (head or f"주간업무보고 입력 ({self.deadline_text(week)} 마감)")
        intro = ("확인이 필요한 곳만 답하고 제출해 주세요. 팀장에게는 제출한 값만 갑니다." if ready else
                 "맡은 과제마다 실적과 다음 주 계획을 적어 주세요. 팀장은 과제별로 합쳐 보고서를 만듭니다.")
        blocks: list[dict[str, Any]] = [_section(f"*{escape(head)}*\n{intro}")]
        lines = []
        for it in items:
            mark = " ✅" if it["id"] in submitted else ""
            d = drafts.get(it["id"]) or {}
            if d.get("result"):
                q = d.get("question") or {}
                body = f"이번 주 실적: {escape(summary(d['result'], 2))}"
                if q.get("text") and not q.get("answer"):
                    body += f"\n확인 필요: {escape(q['text'])}"
            else:
                plan = self.store.last_plan(it["id"], email, week)
                body = f"이번 주 계획: {escape(summary(plan, 2))}" if plan else "이번 주 계획: (지난 보고 없음)"
            blocks.append(_section(f"*{escape(it['title'])}*{mark}\n{body}"))
            lines.append(it["title"])
        blocks.append({"type": "actions", "block_id": "weekly_actions",
                       "elements": [_button("초안 확인" if ready else "작성하기", OPEN, week.isoformat(), "primary")]})
        return head + "\n" + "\n".join(f"• {t}" for t in lines), blocks

    def submitted_blocks(self, email: str, week: date, at: str) -> list[dict[str, Any]]:
        items = self.store.items_for(email)
        return [
            _section(f"✅ *주간업무보고 제출함* ({escape(at)})\n" + "\n".join(f"• {escape(i['title'])}" for i in items)),
            {"type": "actions", "block_id": "weekly_actions",
             "elements": [_button("수정하기", OPEN, week.isoformat())]},
        ]

    # ------------------------------------------------------------------ 작성 창
    def modal(self, email: str, week: date, *, channel: str = "", ts: str = "") -> dict[str, Any]:
        items = self.store.items_for(email)[:MAX_MODAL_ITEMS]
        saved = {e["item_id"]: e for e in self.store.entries(week, email=email)}
        drafts = self.store.personal_drafts(week, email)
        for iid, d in drafts.items():  # Engine 4.13.0: 제출 전이거나 제출 뒤 고친 초안이 있으면 초안 값을 먼저 보인다
            if d.get("result") or d.get("plan"):
                saved[iid] = {**(saved.get(iid) or {}), "result": d["result"], "plan": d["plan"]}
        blocks: list[dict[str, Any]] = [{"type": "context", "elements": [{"type": "mrkdwn", "text":
            f"{escape(self.deadline_text(week))} 마감 · 「계획대로 완료」를 고르고 실적을 비우면 이번 주 계획을 실적으로 씁니다."}]}]
        for it in items:
            iid = it["id"]
            plan = self.store.last_plan(iid, email, week)
            prev = saved.get(iid) or {}
            blocks.append({"type": "header", "text": {"type": "plain_text", "text": it["title"][:150]}})
            q = (drafts.get(iid) or {}).get("question") or {}
            if q.get("text") and not q.get("answer") and q.get("choices"):
                blocks.append({"type": "input", "block_id": f"q_{iid}", "optional": True,
                               "label": {"type": "plain_text", "text": ("확인: " + q["text"])[:150]},
                               "element": {"type": "radio_buttons", "action_id": "v", "options": [
                                   {"text": {"type": "plain_text", "text": c["label"][:75]}, "value": str(n)}
                                   for n, c in enumerate(q["choices"][:10])]}})
            if plan and iid not in drafts:
                blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text":
                    f"이번 주 계획: {escape(summary(plan, 4))[:2900]}"}]})
                blocks.append({"type": "input", "block_id": f"asplan_{iid}", "optional": True,
                               "label": {"type": "plain_text", "text": "실적"},
                               "element": {"type": "checkboxes", "action_id": "v", "options": [
                                   {"text": {"type": "plain_text", "text": "계획대로 완료"}, "value": "yes"}]}})
            result: dict[str, Any] = {"type": "plain_text_input", "action_id": "v", "multiline": True, "max_length": 2000,
                                      "placeholder": {"type": "plain_text", "text": "- 이번 주에 한 일"}}
            if prev.get("result"):
                result["initial_value"] = prev["result"]
            nxt: dict[str, Any] = {"type": "plain_text_input", "action_id": "v", "multiline": True, "max_length": 2000,
                                   "placeholder": {"type": "plain_text", "text": "- 다음 주에 할 일"}}
            if prev.get("plan"):
                nxt["initial_value"] = prev["plan"]
            blocks.append({"type": "input", "block_id": f"result_{iid}", "optional": bool(plan),
                           "label": {"type": "plain_text", "text": "실적 (직접 적기)"}, "element": result})
            blocks.append({"type": "input", "block_id": f"plan_{iid}",
                           "label": {"type": "plain_text", "text": "다음 주 계획"}, "element": nxt})
        return {"type": "modal", "callback_id": SUBMIT_VIEW,
                "private_metadata": json.dumps({"week": week.isoformat(), "channel": channel, "ts": ts}),
                "title": {"type": "plain_text", "text": "주간업무보고"},
                "submit": {"type": "plain_text", "text": "제출"},
                "close": {"type": "plain_text", "text": "닫기"}, "blocks": blocks[:100]}

    def read_modal(self, email: str, week: date, values: dict[str, Any]) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
        """제출 창 값 → (answers, errors). errors 는 Slack 이 칸 아래에 보여 줄 block_id → 문구."""
        answers: dict[str, dict[str, str]] = {}
        errors: dict[str, str] = {}
        for it in self.store.items_for(email)[:MAX_MODAL_ITEMS]:
            iid = it["id"]
            result = ((values.get(f"result_{iid}") or {}).get("v") or {}).get("value") or ""
            plan = ((values.get(f"plan_{iid}") or {}).get("v") or {}).get("value") or ""
            as_plan = bool(((values.get(f"asplan_{iid}") or {}).get("v") or {}).get("selected_options"))
            if not result.strip() and as_plan:
                result = self.store.last_plan(iid, email, week)
            if not result.strip():
                errors[f"result_{iid}"] = "실적을 적거나 「계획대로 완료」를 골라 주세요."
            answers[iid] = {"result": result, "plan": plan}
        return answers, errors

    def save_modal(self, email: str, week: date, values: dict[str, Any], *, via: str = "slack") -> dict[str, str]:
        """Engine 4.13.0: Slack 창의 값 → 개인 초안(질문 답 포함). 제출은 웹과 같은 submit_drafts 로 한다.
        고르지 않은 칸은 그대로, 초안 그대로 두고 선택지를 고르면 선택지가 바꿀 줄을 반영한다."""
        answers, errors = self.read_modal(email, week, values)
        if errors:
            return errors
        drafts = self.store.personal_drafts(week, email)
        for iid, a in answers.items():
            d = drafts.get(iid) or {}
            picked = ((values.get(f"q_{iid}") or {}).get("v") or {}).get("selected_option") or {}
            same = d and (a["result"].strip(), a["plan"].strip()) == (d["result"].strip(), d["plan"].strip())
            if picked and d:
                try:
                    label = d["question"]["choices"][int(picked.get("value"))]["label"]
                except (KeyError, IndexError, TypeError, ValueError):
                    label = ""
                if label:
                    self.answer_question(email, week, iid, label, via=via, keep_text=not same)
            if not same:
                self.store.save_draft(week, email, iid, result=a["result"], plan=a["plan"], via=via)
        return {}

    def answer_question(self, email: str, week: date, item_id: str, label: str, *, via: str = "web",
                        keep_text: bool = False) -> dict[str, Any]:
        """확인 질문에 답한다. 선택지가 바꿀 줄이 있으면 「확인」 줄만 바꾸고, 「모름」이면 확인된 줄만 남긴다.
        사람이 고른 답도 출처로 남는다(question.answer · via). 다른 과제와 사람이 고친 문장은 그대로 둔다."""
        d = self.store.personal_draft(week, email, item_id)
        q = (d or {}).get("question") or {}
        choice = next((c for c in q.get("choices", []) if c.get("label") == label), None)
        if d is None or choice is None:
            raise ValueError("답할 확인 질문이 없습니다.")
        lines = dict(d.get("lines") or {})
        result, plan = None, None
        if not keep_text and label != "직접 입력":
            rows = [dict(r) for r in lines.get("results", [])]
            checked = [r for r in rows if r.get("state") == "check"]
            if choice.get("result"):
                rows = [r for r in rows if r.get("state") != "check"] + [
                    {"text": choice["result"], "state": "confirmed", "evidence_ids":
                     sorted({x for r in checked for x in r.get("evidence_ids", [])}), "origin": "user"}]
            elif label in ("모름", "모르겠음", "확인 안 됨"):
                rows = [r for r in rows if r.get("state") != "check"]
            if rows != lines.get("results", []):
                lines["results"] = rows
                result = "\n".join(f"- {r['text']}" for r in rows)
            if choice.get("plan"):
                plans = [dict(p) for p in lines.get("plans", [])]
                plans.append({"text": choice["plan"], "kind": "accepted", "evidence_ids": [], "origin": "user"})
                lines["plans"] = plans
                plan = "\n".join(f"- {p['text']}" for p in plans)
        answered = {**q, "answer": label, "answered_via": via[:20],
                    "answered_at": datetime.now(KST).isoformat()}
        return self.store.save_draft(week, email, item_id, result=result, plan=plan, question=answered,
                                     lines=lines, via=via)

    async def mark_submitted_everywhere(self, email: str, week: date) -> int:
        """한쪽에서 제출하면 목요일 요청 DM 도 「제출함」으로 바꾼다(웹 제출 → Slack DM)."""
        updater = getattr(self.engine, "message_updater", None)
        ask = self.store.ask_of(week, email) or {}
        if updater is None or not ask.get("slack_channel", "").startswith("D") or not ask.get("slack_ts"):
            return 0
        at = datetime.now(KST).strftime("%m/%d %H:%M")
        try:
            ok = await updater(ask["slack_channel"], ask["slack_ts"], "주간업무보고 제출함",
                               self.submitted_blocks(email, week, at))
        except Exception:  # noqa: BLE001
            log.warning("주간보고 DM 고치기 실패", exc_info=False)
            return 0
        return int(bool(ok))

    async def run_nudge(self, now: datetime) -> str:
        """목 17:00 목표 제출 시각. 아직 다 내지 않은 담당자에게 한 번만(이미 냈거나 그날 부재면 건너뜀)."""
        today = now.astimezone(KST).date()
        week = report_week(today)
        if self.store.is_locked(week):
            return "확정됨"
        users = self._users_by_email()
        away = set(self.engine.briefing.absent(today))
        ref = f"weekly_nudge:{week.isoformat()}"
        sent = 0
        target = getattr(self.engine.settings, "weekly_target_time", "17:00")
        for p in self.store.status(week)["people"]:
            user = users.get(p["email"])
            if p["done"] or not user or (user.get("display_name") or "") in away:
                continue
            if not self.store.set_flag(f"{ref}:{p['email']}"):
                continue
            msg = self.ask_message(p["email"], week, head=f"주간보고 목표 제출 시각({short_day(today.isoformat())} {target})입니다")
            if msg:
                await self._send(p["email"], user, "weekly_ask", msg, ref, now)
                sent += 1
        await self._flush(now)
        return f"목표 시각 안내 {sent}명"

    # ------------------------------------------------------------------ 정시 작업
    def _users_by_email(self) -> dict[str, dict[str, Any]]:
        return {u["email"].lower(): u for u in self.engine.ops.list_users() if u.get("is_active")}

    async def _send(self, email: str, user: dict[str, Any], kind: str, msg: tuple[str, list[dict[str, Any]]],
                    ref: str, now: datetime) -> None:
        self.engine.notices.submit(email, kind, msg[0], slack_user_id=user.get("slack_user_id") or "",
                                   blocks=msg[1], ref=ref, now=now)

    async def _flush(self, now: datetime) -> dict[str, int]:
        from .slack_blocks import render_notices

        return await self.engine.notices.flush(getattr(self.engine, "dm_sender", None), render_notices, now)

    def _remember_dm(self, week: date, ref: str) -> None:
        """방금 보낸 요청 DM 의 위치를 남긴다. 제출하면 이 메시지를 「제출함」으로 고친다."""
        for n in self.engine.notices.by_ref(ref):
            if n["status"] == "sent" and n["slack_ts"]:
                self.store.record_ask(week, n["email"], n["slack_channel"], n["slack_ts"])

    async def run_ask(self, now: datetime) -> str:
        today = now.astimezone(KST).date()
        week = report_week(today)
        if self.store.is_locked(week):
            return "확정됨"
        copilot = getattr(self.engine, "weekly_copilot", None)
        if copilot is not None:  # Engine 4.13.0: 13:00 이후 새 근거만 반영(같은 근거면 다시 쓰지 않음)
            await copilot.refresh_before_ask(now)
        users = self._users_by_email()
        ref = f"weekly_ask:{week.isoformat()}"
        asked = 0
        for email in self.store.owners():
            user = users.get(email)
            msg = self.ask_message(email, week) if user else None
            if not msg:
                continue
            self.store.record_ask(week, email)
            await self._send(email, user, "weekly_ask", msg, ref, now)
            asked += 1
        await self._flush(now)
        self._remember_dm(week, ref)
        return f"입력 요청 {asked}명 · {week.isoformat()}"

    async def run_remind(self, now: datetime) -> str:
        """금요일 마감 시각: 다 내지 않은 담당자에게 한 번만. 그날 연차 · 출장이면 건너뛴다."""
        today = now.astimezone(KST).date()
        week = report_week(today)
        if self.store.is_locked(week):
            return "확정됨"
        users = self._users_by_email()
        away = set(self.engine.briefing.absent(today))
        ref = f"weekly_remind:{week.isoformat()}"
        sent = skipped = 0
        for p in self.store.status(week)["people"]:
            user = users.get(p["email"])
            if p["done"] or not user:
                continue
            if (user.get("display_name") or "") in away:
                skipped += 1
                continue
            ask = self.store.ask_of(week, p["email"])
            if ask and ask.get("reminded_at"):
                continue
            msg = self.ask_message(p["email"], week, reminder=True)
            if not msg:
                continue
            if not ask:
                self.store.record_ask(week, p["email"])
            await self._send(p["email"], user, "weekly_ask", msg, ref, now)
            self.store.mark_reminded(week, p["email"])
            sent += 1
        await self._flush(now)
        self._remember_dm(week, ref)
        return f"재알림 {sent}명" + (f" · 부재 {skipped}명 건너뜀" if skipped else "")

    # ------------------------------------------------------------------ 4.44.0 양식 · 초안 (계획안 4.43 단계)
    @property
    def weekly_dir(self) -> Path:
        return Path(self.engine.settings.data_dir) / "weekly"

    def register_template(self, data: bytes, filename: str, by: str) -> dict[str, Any]:
        """팀장이 쓰던 주간보고 .pptx 를 양식으로 둔다. 서버 data 폴더에만 저장한다."""
        import hashlib
        import io
        import zipfile

        from .change_log import change
        from .weekly_deck import analyze

        name = Path(filename or "양식.pptx").name
        if not name.lower().endswith(".pptx"):
            raise ValueError(".pptx 파일만 양식으로 올릴 수 있습니다.")
        if not data or len(data) > MAX_TEMPLATE_BYTES:
            raise ValueError("양식 파일이 비었거나 30MB 를 넘습니다.")
        if not zipfile.is_zipfile(io.BytesIO(data)):
            raise ValueError("PowerPoint 파일이 아닙니다.")
        digest = hashlib.sha256(data).hexdigest()
        folder = self.weekly_dir / "templates"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{datetime.now(KST).strftime('%Y%m%d%H%M%S')}_{digest[:8]}.pptx"
        path.write_bytes(data)
        try:
            info = analyze(path)
        except Exception as exc:  # noqa: BLE001
            path.unlink(missing_ok=True)
            raise ValueError(f"양식을 읽지 못했습니다: {exc.__class__.__name__}") from exc
        if not info["mode"]:
            path.unlink(missing_ok=True)
            raise ValueError(info["warnings"][0] if info["warnings"] else "실적 · 계획 자리를 찾지 못했습니다.")
        before = self.store.template()
        row = self.store.add_template(filename=name, stored_path=str(path), sha256=digest, analysis=info, by=by)
        self._record_team("weekly_template", "주간보고 양식", name,
                          [change("양식 파일", before["filename"] if before else "", name)], "등록")
        return row

    def template_import(self) -> dict[str, list[Any]]:
        """양식의 과제 머리 줄 (계획 칸 우선, 「기타」 제외). 4.18.0: 이미 있는 과제와 비슷한 이름은 새로 넣지 않고 후보로 돌려준다."""
        from .weekly_collect import import_plan

        tpl = self.store.template()
        if not tpl or not tpl["analysis"].get("boxes"):
            return {"new": [], "similar": []}
        heads = tpl["analysis"]["boxes"]["headings"]
        return import_plan(heads.get("plan") or heads.get("result") or [], self.store.items(include_inactive=True), SKIP_HEADINGS)

    def template_headings(self) -> list[str]:
        return self.template_import()["new"]

    def import_template_items(self, by: str) -> list[dict[str, Any]]:
        heads = self.template_headings()
        return self.add_items("\n".join(heads), by) if heads else []

    def draft_items(self, week: date) -> list[dict[str, Any]]:
        """팀 PPT 입력 = 제출 기록(weekly_entries)만. 개인 초안 · 근거 링크는 들어가지 않는다."""
        from .weekly_deck import merge_texts, number_conflicts

        entries = self.store.entries(week)
        out = []
        for it in self.store.items():
            mine = [e for e in entries if e["item_id"] == it["id"]]
            conflicts = number_conflicts({e["email"]: e["result"] for e in mine})
            conflicts += number_conflicts({e["email"]: e["plan"] for e in mine})
            out.append({"id": it["id"], "owners": list(it["owners"]), "title": it["title"], "conflicts": conflicts,
                        "inputs": [{"email": e["email"], "submitted_at": e["submitted_at"]} for e in mine],
                        "result_lines": merge_texts(e["result"] for e in mine),
                        "plan_lines": merge_texts(e["plan"] for e in mine),
                        "this_plan_lines": merge_texts(self.store.last_plan(it["id"], o, week) for o in it["owners"])})
        return out

    @staticmethod
    def draft_filename(template_name: str, week: date) -> str:
        """양식 파일 이름의 날짜(YYYYMMDD)를 보고 다음 월요일(주간 회의일)로 바꾼다. 날짜가 없으면 끝에 붙인다."""
        import re as _re

        meeting = (week + timedelta(days=3)).strftime("%Y%m%d")
        stem = Path(template_name).stem
        stem = _re.sub(r"(19|20)\d{6}", meeting, stem) if _re.search(r"(19|20)\d{6}", stem) else f"{stem}_{meeting}"
        return stem + ".pptx"

    def make_draft(self, week: date, by: str = "") -> dict[str, Any]:
        from .weekly_deck import build

        tpl = self.store.template()
        if tpl is None or not Path(tpl["stored_path"]).exists():
            raise LookupError("주간보고 양식이 아직 없습니다. 팀장 App Home 에서 양식을 올려 주세요.")
        items = self.draft_items(week)
        if not items:
            raise LookupError("보고 과제가 없습니다.")
        filename = self.draft_filename(tpl["filename"], week)
        folder = self.weekly_dir / "drafts" / week.isoformat()
        prev = self.store.draft(week)
        path = folder / f"v{(prev['version'] if prev else 0) + 1}_{filename}"
        source = Path(tpl["stored_path"])
        before = hashlib.sha256(source.read_bytes()).hexdigest()
        result = build(source, path, week, items)
        if hashlib.sha256(source.read_bytes()).hexdigest() != before:  # 원본 양식은 덮어쓰지 않는다
            raise RuntimeError("주간보고 양식 원본이 바뀌었습니다. 초안을 만들지 않습니다.")
        st = self.store.status(week)
        result["submitted"], result["total"] = st["submitted"], st["total"]
        users = self._users_by_email()
        missing = [(users.get(p["email"]) or {}).get("display_name") or p["email"].split("@")[0]
                   for p in st["people"] if not p["done"]]
        result["missing"] = missing
        conflicts = [f"{it['title']}: {c}" for it in items for c in it["conflicts"]]
        if missing:
            result.setdefault("warnings", []).insert(0, "미제출: " + ", ".join(missing))
        if conflicts:
            result.setdefault("warnings", []).append("담당끼리 수치가 다른 줄(둘 다 남김): " + " / ".join(conflicts[:4]))
        result["inputs"] = {it["title"]: it["inputs"] for it in items}  # 취합 판본 ↔ 입력 판본(제출 시각)
        from .weekly_collect import snapshot

        result["lines_by_item"] = snapshot(items)   # 4.18.0: 초안 뒤 다시 낸 입력의 바뀐 줄 수를 세는 기준
        return self.store.add_draft(week, stored_path=str(path), filename=filename, template_id=tpl["id"],
                                    result=result, by=by)

    def draft_stale(self, week: date) -> list[str]:
        """팀 초안을 만든 뒤 다시 낸 사람(초안에 반영 안 됨 → 갱신 필요)."""
        draft = self.store.draft(week)
        if draft is None:
            return []
        users = self._users_by_email()
        late = {e["email"] for e in self.store.entries(week) if e["submitted_at"] > draft["created_at"]}
        return sorted((users.get(em) or {}).get("display_name") or em.split("@")[0] for em in late)

    def draft_note(self, draft: dict[str, Any]) -> str:
        r = draft["result"]
        lines = [f"{draft['filename']} (초안 {draft['version']}판) · 제출 {r.get('submitted', 0)}/{r.get('total', 0)}명"]
        lines += r.get("warnings") or []
        lines.append("「기타」 항목과 문장 다듬기는 초안에서 직접 고쳐 주세요.")
        return "\n".join(lines)

    def _record_team(self, entity: str, label: str, title: str, changes: list[dict[str, Any]], verb: str) -> None:
        if changes:
            self.engine.changes.record(area="team", entity=entity, label=label, title=title, action="update",
                                       verb=verb, changes=changes, need=CHANGE_NEED)

    # ------------------------------------------------------------------ App Home
    def home_section(self, user: dict[str, Any], today: date) -> list[dict[str, Any]]:
        """App Home: 맡은 과제가 있으면 [작성하기], 팀장이면 과제 · 담당자 관리."""
        week = report_week(today)
        email = (user.get("email") or "").lower()
        out: list[dict[str, Any]] = []
        mine = self.store.items_for(email)
        if mine:
            done = {e["item_id"] for e in self.store.entries(week, email=email)}
            state = "확정됨" if self.store.is_locked(week) else f"{len(done & {i['id'] for i in mine})}/{len(mine)} 제출"
            out += [{"type": "divider"},
                    _section(f"*내 주간업무보고* · {escape(self.deadline_text(week))} 마감 · {state}\n"
                             + "\n".join(f"• {escape(i['title'])}" + (" ✅" if i["id"] in done else "") for i in mine),
                             _button("작성하기", OPEN, week.isoformat(), "primary"))]
        if user.get("role") == "lead":
            out += self.lead_section(week)
        return out

    def lead_section(self, week: date) -> list[dict[str, Any]]:
        users = {u["email"].lower(): u for u in self.engine.ops.list_users()}
        items = self.store.items(include_inactive=True)
        st = self.store.status(week)
        head = (f"*주간업무보고 과제 · 담당자* (팀장)\n이번 주 제출 {st['submitted']}/{st['total']}명"
                + (f" · 담당 미지정 {len(st['unassigned'])}건" if st["unassigned"] else "")
                + "\n담당자를 고르면 목요일 입력 요청이 그 사람에게 갑니다. Slack 이 연결된 AX 계정만 고를 수 있습니다.")
        out: list[dict[str, Any]] = [{"type": "divider"}, _section(head, _button("과제 추가", ADD, "1"))]
        tpl = self.store.template()
        if tpl is None:
            out.append(_section("*주간보고 양식*\n쓰시던 주간보고 .pptx 를 한 번 올려 주시면 금요일 10:00 에 입력을 채운 초안을 DM 으로 보냅니다.",
                                _button("양식 올리기", TEMPLATE, "1")))
        else:
            draft = self.store.draft(week)
            line = f"*주간보고 양식* · {escape(tpl['filename'])}"
            if draft:
                line += f"\n이번 주 초안 {draft['version']}판 ({escape(draft['created_at'][5:16].replace('T', ' '))} UTC)"
                stale = self.draft_stale(week)
                if stale:
                    line += f" · 이후 다시 제출 {len(stale)}명, 갱신 필요"
            out.append(_section(line, _button("양식 바꾸기", TEMPLATE, "1")))
            buttons = [_button("초안 받기", DRAFT, week.isoformat(), "primary")]
            heads = self.template_headings()
            if heads:
                buttons.append(_button(f"양식의 과제 {len(heads)}개 가져오기", IMPORT, "1"))
            out.append({"type": "actions", "elements": buttons})
        if not items:
            out.append(_section("아직 보고 과제가 없습니다. [과제 추가]에서 지난 보고의 과제 이름을 한 줄에 하나씩 붙여 넣거나, "
                                "양식을 올린 뒤 [양식의 과제 가져오기]를 눌러 주세요."))
            return out
        for it in items[:20]:
            slack_ids = [users[e]["slack_user_id"] for e in it["owners"] if users.get(e, {}).get("slack_user_id")]
            picker: dict[str, Any] = {"type": "multi_users_select", "action_id": OWNERS,
                                      "placeholder": {"type": "plain_text", "text": "담당자 고르기"}}
            if slack_ids:
                picker["initial_users"] = slack_ids
            menu = {"type": "overflow", "action_id": ITEM_MENU, "options": [
                {"text": {"type": "plain_text", "text": "이름 바꾸기"}, "value": f"rename|{it['id']}"},
                {"text": {"type": "plain_text", "text": "다시 넣기" if not it["active"] else "보고에서 빼기"},
                 "value": f"{'show' if not it['active'] else 'hide'}|{it['id']}"}]}
            title = escape(it["title"]) if it["active"] else f"~{escape(it['title'])}~ (빠짐)"
            no_slack = [e for e in it["owners"] if not users.get(e, {}).get("slack_user_id")]
            note = f"\nSlack 미연결 담당: {escape(self.owner_names(no_slack))}" if no_slack else ""
            out.append(_section(f"*{title}*{note}", menu))
            if it["active"]:
                out.append({"type": "actions", "block_id": f"wo_{it['id']}", "elements": [picker]})
        return out

    def add_modal(self) -> dict[str, Any]:
        return {"type": "modal", "callback_id": ADD_VIEW, "title": {"type": "plain_text", "text": "보고 과제 추가"},
                "submit": {"type": "plain_text", "text": "추가"}, "close": {"type": "plain_text", "text": "취소"},
                "blocks": [
                    _section("지난 주간보고의 과제 이름을 한 줄에 하나씩 붙여 넣어 주세요. 들여 쓴 세부 줄과 번호 · 글머리표는 "
                             "빼고, 이미 있는 이름은 건너뜁니다."),
                    {"type": "input", "block_id": "titles", "label": {"type": "plain_text", "text": "과제 이름"},
                     "element": {"type": "plain_text_input", "action_id": "v", "multiline": True, "max_length": 3000}}]}

    def template_modal(self) -> dict[str, Any]:
        return {"type": "modal", "callback_id": TEMPLATE_VIEW, "title": {"type": "plain_text", "text": "주간보고 양식"},
                "submit": {"type": "plain_text", "text": "올리기"}, "close": {"type": "plain_text", "text": "취소"},
                "blocks": [
                    _section("쓰시던 주간보고 .pptx 를 올려 주세요. 「실 적」 · 「계 획」 이름표 아래 글상자에 과제별 내용을 채웁니다. "
                             "파일은 AX 서버에만 저장하고 외부로 보내지 않습니다."),
                    {"type": "input", "block_id": "file", "label": {"type": "plain_text", "text": "양식 파일"},
                     "element": {"type": "file_input", "action_id": "v", "filetypes": ["pptx"], "max_files": 1}}]}

    def rename_modal(self, item: dict[str, Any]) -> dict[str, Any]:
        return {"type": "modal", "callback_id": RENAME_VIEW, "private_metadata": item["id"],
                "title": {"type": "plain_text", "text": "과제 이름 바꾸기"},
                "submit": {"type": "plain_text", "text": "저장"}, "close": {"type": "plain_text", "text": "취소"},
                "blocks": [{"type": "input", "block_id": "title", "label": {"type": "plain_text", "text": "과제 이름"},
                            "element": {"type": "plain_text_input", "action_id": "v", "max_length": 120,
                                        "initial_value": item["title"]}}]}

    def status_message(self, week: date) -> tuple[str, list[dict[str, Any]]]:
        st = self.store.status(week)
        users = self._users_by_email()
        name = lambda em: (users.get(em) or {}).get("display_name") or em.split("@")[0]  # noqa: E731
        missing = [name(p["email"]) for p in st["people"] if not p["done"]]
        head = f"{short_day(week.isoformat())} 주간업무보고 제출 {st['submitted']}/{st['total']}명"
        lines = [f"미제출: {', '.join(missing)}" if missing else "모든 담당자가 제출했습니다."]
        if st["unassigned"]:
            lines.append(f"담당 미지정 과제: {', '.join(st['unassigned'][:6])}")
        stale = self.draft_stale(week)
        if stale:
            lines.append(f"초안 이후 다시 제출: {', '.join(stale)} · 초안 갱신 필요")
        blocks = [_section(f"*{escape(head)}*\n" + "\n".join(escape(x) for x in lines))]
        url = getattr(self.engine.settings, "public_url", "")
        if url:
            from .slack_blocks import link_button
            blocks.append({"type": "actions", "elements": [link_button(url)]})
        return head + "\n" + "\n".join(lines), blocks

    async def run_status(self, now: datetime) -> str:
        today = now.astimezone(KST).date()
        week = report_week(today)
        if not self.store.owners():
            return "보고 과제 담당자 없음"
        msg = self.status_message(week)
        sent = 0
        leads = [u for u in self.engine.ops.list_users() if u.get("role") == "lead" and u.get("is_active")]
        for u in leads:
            await self._send(u["email"].lower(), u, "weekly_status", msg, f"weekly_status:{week.isoformat()}", now)
            sent += 1
        await self._flush(now)
        drafted = await self.send_draft(week, leads)
        cutoff = (datetime.now(KST) - timedelta(days=getattr(self.engine.settings, "weekly_draft_keep_days", 30))).isoformat()
        self.store.drop_drafts_after(cutoff)  # 개인 초안 보관: 팀 확정 뒤 30일 기본안
        return f"팀장 현황 {sent}건 · {msg[0]}" + (f" · {drafted}" if drafted else "")

    async def send_draft(self, week: date, leads: list[dict[str, Any]], by: str = "") -> str:
        """양식이 있으면 초안을 만들어 팀장 DM 에 파일로 올린다. Slack 이 없으면 만들기만 한다."""
        if self.store.template() is None or not self.store.items():
            return ""
        try:
            draft = self.make_draft(week, by=by)
        except (LookupError, ValueError) as exc:
            log.warning("주간보고 초안 실패: %s", exc)
            return f"초안 실패 {exc}"
        uploader = getattr(self.engine, "file_sender", None)
        if uploader is None:
            return f"초안 {draft['version']}판 (Slack 미연결)"
        note = self.draft_note(draft)
        ok = 0
        for u in leads:
            if u.get("slack_user_id"):
                res = await uploader(u["slack_user_id"], Path(draft["stored_path"]), draft["filename"], note)
                ok += int(bool(res.get("ok")))
        return f"초안 {draft['version']}판 DM {ok}건"

