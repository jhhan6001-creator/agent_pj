"""Engine 2.7.0 · `#긴급업무` 경량 업무 분배 · 취합 · Slack ↔ 대시보드 양방향 동기화 모듈.

대형 6단계 R&D 파이프라인을 돌리지 않고, 대표님 긴급지시 · 주간 보고회 준비 · 단기 자료 취합 등
팀원들에게 빠르게 업무를 분배하고 진행률·첨부자료를 Slack `#긴급업무` 채널과 대시보드에서 실시간 공유한다.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .change_log import Entity, Field, Target, derived, resolve_who, tracking
from .daily_assistant import _DATE_EXPR_RE, resolve_korean_due_date
from .db_utils import connect as db_connect, retry_locked

log = logging.getLogger("rdax.urgent")

KST = timezone(timedelta(hours=9))
PRIORITIES = ("urgent", "high", "normal")
PRIORITY_LABELS = {"urgent": "긴급", "high": "높음", "normal": "일반"}
TASK_STATUSES = ("open", "in_progress", "done", "archived")
SOURCES = ("slack", "dashboard", "mobile")


class _Part(Entity):
    """세부 업무 · 취합 자료. 긴급업무 번호로 남겨서 업무 하나의 이력에 함께 보인다."""

    def row(self, conn: sqlite3.Connection, key: Any) -> Optional[dict[str, Any]]:
        row = super().row(conn, key)
        task = conn.execute("SELECT title FROM urgent_tasks WHERE id=?", (row["task_id"],)).fetchone() if row else None
        return {**row, "task_title": task["title"] if task else ""} if row else None


URGENT = Entity("urgent", "긴급업무", "work", "urgent_tasks", (
    Field("title", "제목"), Field("description", "내용", "long"), Field("priority", "급한 정도", "choice", PRIORITY_LABELS),
    Field("due_date", "기한", "date"),
    Field("status", "상태", "choice", {"open": "시작 전", "in_progress": "진행 중", "done": "완료", "archived": "보관"}, first="open"),
    Field("summary_md", "취합 요약", "long")), project="")
URGENT_ITEM = _Part("urgent", "긴급업무 세부 업무", "work", "urgent_task_items", (
    Field("title", "세부 업무"), Field("assignee_name", "담당"),
    Field("status", "상태", "choice", {"open": "진행 전", "done": "완료"}, first="open")),
    title=lambda r: f"{r['task_title']} › {r['title']}", project="", ident=lambda r: r["task_id"])
URGENT_FILE = _Part("urgent", "긴급업무 자료", "work", "urgent_task_files", (Field("original_name", "파일"),),
                    title=lambda r: f"{r['task_title']} › {r['original_name']}", project="", ident=lambda r: r["task_id"],
                    made="올림")

_PREFIX_RE = re.compile(
    r"^\s*(?:\[?\s*(?:긴급업무|긴급지시|긴급|대표님\s*긴급지시|업무지시|업무분배)\s*\]?\s*[:：\-]?\s*)+",
    re.I,
)
_URGENT_CUE_RE = re.compile(r"(긴급|대표님|임원|즉시|오늘\s*까지|당장|ASAP|최우선)", re.I)
_SLACK_MENTION_RE = re.compile(r"<@([A-Z0-9]+)>")
_AT_NAME_RE = re.compile(r"@([가-힣A-Za-z0-9_]{2,20})")
_COLON_ASSIGNEE_RE = re.compile(r"^([가-힣A-Za-z]{2,12})(?:\s*(?:님|대리|과장|차장|책임|선임|연구원|팀장))?\s*[:：\-]\s*(.+)$")


def _fmt_kst(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone(KST).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso[:16]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def d_label_for(due_date: str, today: Optional[date] = None) -> tuple[str, Optional[int]]:
    if not due_date:
        return "", None
    today = today or datetime.now(KST).date()
    try:
        target = date.fromisoformat(due_date[:10])
    except ValueError:
        return "", None
    delta = (target - today).days
    if delta == 0:
        return "D-Day", 0
    if delta > 0:
        return f"D-{delta}", delta
    return f"D+{-delta}", delta


def parse_urgent_directive(
    text: str,
    *,
    users: Iterable[dict[str, Any]] = (),
    slack_names: Optional[dict[str, str]] = None,
    today: Optional[date] = None,
) -> dict[str, Any]:
    """자연어 긴급업무 문장에서 (제목, 마감일, 우선순위, 담당자별 하위 체크리스트)를 추출한다.

    지원 예시:
    1) "이번주 금요일까지 선행연구팀 보고회 발표 준비 — @민수 시장자료 정리, @지영 시제품 사진, @현우 PPT 초안"
    2) "대표님 긴급지시: 내일까지 RF 출력 비교표 취합\\n- 김민수: 2MHz 파형 캡처\\n- 이지영: 경쟁사 스펙 정리"
    """
    raw = (text or "").strip()
    if not raw:
        return {"title": "긴급업무", "due_date": "", "priority": "urgent", "items": [], "description": ""}

    today = today or datetime.now(KST).date()
    user_list = list(users)
    slack_names = slack_names or {}

    def resolve_person(token: str, is_slack_id: bool = False) -> dict[str, str]:
        tok = token.strip().lstrip("@")
        if not tok:
            return {"assignee_name": "", "assignee_email": "", "assignee_slack_id": ""}
        if is_slack_id:
            for u in user_list:
                if u.get("slack_user_id") == tok:
                    return {
                        "assignee_name": u.get("display_name") or slack_names.get(tok, tok),
                        "assignee_email": u.get("email", ""),
                        "assignee_slack_id": tok,
                    }
            return {"assignee_name": slack_names.get(tok, tok), "assignee_email": "", "assignee_slack_id": tok}
        low = tok.lower()
        for u in user_list:
            uname = str(u.get("display_name") or "").strip()
            uemail = str(u.get("email") or "").strip()
            if (uname and (uname.lower() == low or uname.lower().endswith(low) or low in uname.lower())) or (
                uemail and uemail.split("@")[0].lower() == low
            ):
                return {
                    "assignee_name": uname or tok,
                    "assignee_email": uemail,
                    "assignee_slack_id": u.get("slack_user_id", ""),
                }
        return {"assignee_name": tok, "assignee_email": "", "assignee_slack_id": ""}

    priority = "urgent" if _URGENT_CUE_RE.search(raw) else "high"

    # 마감일 추출
    due_date = ""
    m_date = _DATE_EXPR_RE.search(raw)
    if m_date:
        due_date = resolve_korean_due_date(m_date.group(1), today=today)

    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    first_line = _PREFIX_RE.sub("", lines[0]).strip()

    head = first_line
    inline_tail = ""
    for sep in (" — ", " - ", " – ", " / ", " | "):
        if sep in first_line:
            parts = first_line.split(sep, 1)
            if any(k in parts[1] for k in ("@", "<@", ":", "：", ",")):
                head, inline_tail = parts[0].strip(), parts[1].strip()
                break

    # 제목에서 날짜 수식어 정리 (예: "이번주 금요일까지 선행연구팀 보고회 발표하기" → "선행연구팀 보고회 발표하기")
    clean_title = head
    if m_date and clean_title.startswith(m_date.group(1)):
        clean_title = re.sub(r"^\s*" + re.escape(m_date.group(1)) + r"\s*(?:까지|마감|내로)?\s*", "", clean_title).strip()
    clean_title = _SLACK_MENTION_RE.sub("", clean_title).strip(" -—:：,") or "긴급업무"

    # 하위 분배 항목 파싱
    candidate_segments: list[str] = []
    if inline_tail:
        candidate_segments.extend([s.strip() for s in re.split(r"[,;/]", inline_tail) if s.strip()])
    for ln in lines[1:]:
        cleaned_ln = re.sub(r"^[\-\*•\d\.\)\[\]\s]+", "", ln).strip()
        if cleaned_ln:
            candidate_segments.append(cleaned_ln)

    items: list[dict[str, str]] = []
    for seg in candidate_segments:
        m_sl = _SLACK_MENTION_RE.search(seg)
        if m_sl:
            person = resolve_person(m_sl.group(1), is_slack_id=True)
            task_txt = _SLACK_MENTION_RE.sub("", seg).strip(" :：-—")
            if task_txt:
                items.append({"title": task_txt[:200], **person})
                continue
        m_at = _AT_NAME_RE.search(seg)
        if m_at:
            person = resolve_person(m_at.group(1), is_slack_id=False)
            task_txt = _AT_NAME_RE.sub("", seg).strip(" :：-—")
            if task_txt:
                items.append({"title": task_txt[:200], **person})
                continue
        m_col = _COLON_ASSIGNEE_RE.match(seg)
        if m_col:
            person = resolve_person(m_col.group(1), is_slack_id=False)
            items.append({"title": m_col.group(2).strip()[:200], **person})
            continue
        if len(lines) > 1:
            items.append({"title": seg[:200], "assignee_name": "", "assignee_email": "", "assignee_slack_id": ""})

    return {
        "title": clean_title[:160],
        "description": raw[:2000],
        "due_date": due_date,
        "priority": priority,
        "items": items,
    }


def urgent_task_blocks(task: dict[str, Any], public_url: str = "") -> list[dict[str, Any]]:
    """Slack `#긴급업무` 스레드에 게시·갱신되는 인터랙티브 체크리스트 Block Kit 카드."""
    items = task.get("items") or []
    done_n = sum(1 for x in items if x.get("status") == "done")
    total_n = len(items)
    pct = round((done_n / total_n) * 100) if total_n else (100 if task.get("status") == "done" else 0)
    p_badge = "🚨 긴급" if task.get("priority") == "urgent" else "⚡ 중요"
    due_txt = f"{task['due_date']} ({task.get('d_label')})" if task.get("due_date") else "기한 미지정"
    status_txt = "✅ 완료됨" if task.get("status") == "done" else f"진행률 {done_n}/{total_n} ({pct}%)"

    blocks: list[dict[str, Any]] = [
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*{p_badge} · #긴급업무* — *{task.get('title', '')}*\n"
                        f"마감: *{due_txt}*  |  상태: *{status_txt}*  |  발의: {task.get('requester_name') or '팀'}",
            },
        }
    ]

    if items:
        lines = []
        buttons = []
        for idx, it in enumerate(items, 1):
            is_done = it.get("status") == "done"
            mark = "☑️" if is_done else "⬜"
            who = (
                f"<@{it['assignee_slack_id']}>"
                if it.get("assignee_slack_id")
                else (f"*{it['assignee_name']}*" if it.get("assignee_name") else "담당 미지정")
            )
            strike = "~" if is_done else ""
            lines.append(f"{mark} {idx}. {strike}{it['title']}{strike} — {who}")
            if len(buttons) < 5:  # Slack actions block 버튼 최대 5개 제한 안전 준수
                label = f"{'↩ ' if is_done else '✓ '}{idx}번 {'취소' if is_done else '완료'}"
                buttons.append({
                    "type": "button",
                    "action_id": f"urgent_toggle_{idx}",
                    "value": json.dumps({"task_id": task["id"], "item_id": it["id"], "status": "open" if is_done else "done"}),
                    "text": {"type": "plain_text", "text": label[:24], "emoji": True},
                    **(
                        {}
                        if is_done
                        else {"style": "primary"}
                    ),
                })
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)[:2900]}})
        if buttons:
            blocks.append({"type": "actions", "block_id": f"urgent_items_{task['id']}", "elements": buttons})

    ctrl_elements: list[dict[str, Any]] = []
    if task.get("status") != "done":
        ctrl_elements.append({
            "type": "button",
            "action_id": "urgent_complete_all",
            "style": "primary",
            "value": task["id"],
            "text": {"type": "plain_text", "text": "✅ 전체 업무 완료 처리", "emoji": True},
        })
    if public_url:
        from .deep_links import urgent

        ctrl_elements.append({
            "type": "button",
            "action_id": "urgent_open_dashboard",
            "url": urgent(public_url, str(task.get("id") or "")),  # 4.51.0: 첫 화면이 아니라 이 일의 취합함으로
            "text": {"type": "plain_text", "text": "🖥️ 대시보드 취합함 열기", "emoji": True},
        })
    if ctrl_elements:
        blocks.append({"type": "actions", "block_id": f"urgent_ctrl_{task['id']}", "elements": ctrl_elements})

    files = task.get("files") or []
    if files:
        f_names = ", ".join(f["original_name"] for f in files[:4])
        blocks.append({
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": f"📎 스레드 취합 자료 {len(files)}건: {f_names}"}],
        })
    return blocks


class UrgentTaskStore:
    """`data/blackboard.db` 기반 `#긴급업무` 저장소."""

    def __init__(self, db_path: Path, ops: Any, workspace_dir: Path):
        self.db_path = Path(db_path)
        self.ops = ops
        self.workspace_dir = Path(workspace_dir)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS urgent_tasks (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    priority TEXT NOT NULL DEFAULT 'urgent',
                    status TEXT NOT NULL DEFAULT 'open',
                    due_date TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'dashboard',
                    requester_email TEXT NOT NULL DEFAULT '',
                    requester_name TEXT NOT NULL DEFAULT '',
                    slack_channel_id TEXT NOT NULL DEFAULT '',
                    slack_thread_ts TEXT NOT NULL DEFAULT '',
                    slack_card_ts TEXT NOT NULL DEFAULT '',
                    summary_md TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_urgent_tasks_status ON urgent_tasks(status, due_date, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_urgent_tasks_thread ON urgent_tasks(slack_channel_id, slack_thread_ts);

                CREATE TABLE IF NOT EXISTS urgent_task_items (
                    id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    assignee_name TEXT NOT NULL DEFAULT '',
                    assignee_email TEXT NOT NULL DEFAULT '',
                    assignee_slack_id TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'open',
                    done_by TEXT NOT NULL DEFAULT '',
                    done_at TEXT NOT NULL DEFAULT '',
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_urgent_items_task ON urgent_task_items(task_id, sort_order);

                CREATE TABLE IF NOT EXISTS urgent_task_files (
                    id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    original_name TEXT NOT NULL,
                    stored_path TEXT NOT NULL,
                    url_path TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'slack',
                    uploaded_by TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_urgent_files_task ON urgent_task_files(task_id, created_at);
            """)
            # Platform 1.22.0: 취합 요약 작성 시각·작성 기준(진행 상태 지문) 보존 → 이후 변경 여부 표시
            cols = {r[1] for r in self._conn.execute("PRAGMA table_info(urgent_tasks)").fetchall()}
            if "summary_at" not in cols:
                self._conn.execute("ALTER TABLE urgent_tasks ADD COLUMN summary_at TEXT NOT NULL DEFAULT ''")
            if "summary_basis" not in cols:
                self._conn.execute("ALTER TABLE urgent_tasks ADD COLUMN summary_basis TEXT NOT NULL DEFAULT ''")

    def close(self) -> None:
        self._conn.close()

    def task_dir(self, task_id: str) -> Path:
        d = self.workspace_dir / "_urgent" / task_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    def _one(self, sql: str, args: Iterable[Any] = ()) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(sql, tuple(args)).fetchone()
        return dict(row) if row else None

    @retry_locked
    def _exec(self, sql: str, args: Any = (), change: Optional[Target] = None) -> int:
        """change: 변경 이력에 남길 행 (바꾸기 전 · 뒤 값을 같은 거래에 적는다)."""
        params = args if isinstance(args, dict) else tuple(args)
        with self._lock, self._conn, tracking(self._conn, change):
            return self._conn.execute(sql, params).rowcount

    def _parts_text(self, items: Iterable[dict[str, Any]]) -> str:
        """「시장자료 정리(민수), 사진 정리」"""
        return ", ".join(str(x["title"]).strip()[:80] + (f"({x['assignee_name']})" if x.get("assignee_name") else "")
                         for x in items if str(x.get("title") or "").strip())

    def _hydrate(self, row: dict[str, Any], today: Optional[date] = None) -> dict[str, Any]:
        tid = row["id"]
        items = self._rows("SELECT * FROM urgent_task_items WHERE task_id=? ORDER BY sort_order, created_at", (tid,))
        files = self._rows("SELECT * FROM urgent_task_files WHERE task_id=? ORDER BY created_at DESC", (tid,))
        done_n = sum(1 for x in items if x["status"] == "done")
        total_n = len(items)
        pct = round((done_n / total_n) * 100) if total_n else (100 if row["status"] == "done" else 0)
        d_lbl, delta = d_label_for(row.get("due_date", ""), today=today)
        slack_url = ""
        if row.get("slack_channel_id") and row.get("slack_thread_ts"):
            ts_clean = row["slack_thread_ts"].replace(".", "")
            slack_url = f"https://app.slack.com/archives/{row['slack_channel_id']}/p{ts_clean}"
        return {
            **row,
            "priority_label": PRIORITY_LABELS.get(row["priority"], "긴급"),
            "d_label": d_lbl,
            "delta_days": delta,
            "overdue": delta is not None and delta < 0 and row["status"] not in ("done", "archived"),
            "done_count": done_n,
            "total_count": total_n,
            "progress_pct": pct,
            "items": items,
            "files": files,
            "slack_url": slack_url,
            "summary_at": row.get("summary_at", "") or "",
            "summary_stale": bool(row.get("summary_md")) and (row.get("summary_basis", "") or "") != self._basis(items, files),
        }

    @staticmethod
    def _basis(items: list[dict[str, Any]], files: list[dict[str, Any]]) -> str:
        """취합 요약 작성 기준 지문: 항목 구성·상태와 첨부 목록. 요약 이후 변경 판정용."""
        parts = [f"{x['id']}:{x['status']}" for x in sorted(items, key=lambda x: x["id"])]
        parts += [f"f:{f['id']}" for f in sorted(files, key=lambda f: f["id"])]
        return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]

    def get(self, task_id: str) -> Optional[dict[str, Any]]:
        row = self._one("SELECT * FROM urgent_tasks WHERE id=?", (task_id,))
        return self._hydrate(row) if row else None

    def get_by_thread(self, channel_id: str, thread_ts: str) -> Optional[dict[str, Any]]:
        if not channel_id or not thread_ts:
            return None
        row = self._one(
            "SELECT * FROM urgent_tasks WHERE slack_channel_id=? AND slack_thread_ts=? LIMIT 1",
            (channel_id, thread_ts),
        )
        return self._hydrate(row) if row else None

    def list(self, *, include_done: bool = False, limit: int = 50) -> list[dict[str, Any]]:
        statuses = ("open", "in_progress", "done") if include_done else ("open", "in_progress")
        q = ",".join("?" * len(statuses))
        rows = self._rows(
            f"SELECT * FROM urgent_tasks WHERE status IN ({q}) "
            "ORDER BY CASE status WHEN 'done' THEN 1 ELSE 0 END, "
            "CASE WHEN due_date = '' THEN '9999-99-99' ELSE due_date END ASC, updated_at DESC LIMIT ?",
            (*statuses, max(1, min(limit, 200))),
        )
        today = datetime.now(KST).date()
        return [self._hydrate(r, today=today) for r in rows]

    @retry_locked
    def create(
        self,
        *,
        title: str,
        description: str = "",
        priority: str = "urgent",
        due_date: str = "",
        source: str = "dashboard",
        requester_email: str = "",
        requester_name: str = "",
        slack_channel_id: str = "",
        slack_thread_ts: str = "",
        items: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        tid = f"urg_{uuid.uuid4().hex[:10]}"
        now = now_iso()
        prio = priority if priority in PRIORITIES else "urgent"
        src = source if source in SOURCES else "dashboard"
        norm_due = resolve_korean_due_date(due_date) if due_date else ""
        parts = self._parts_text(items or [])
        with self._lock, self._conn, tracking(self._conn, URGENT.at(tid, summary=f"세부 업무: {parts}" if parts else "")):
            self._conn.execute(
                "INSERT INTO urgent_tasks(id, title, description, priority, status, due_date, source, "
                "requester_email, requester_name, slack_channel_id, slack_thread_ts, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    tid,
                    (title or "긴급업무").strip()[:160],
                    (description or "").strip()[:2000],
                    prio,
                    norm_due,
                    src,
                    (requester_email or "").strip().lower(),
                    (requester_name or "").strip(),
                    slack_channel_id,
                    slack_thread_ts,
                    now,
                    now,
                ),
            )
            for idx, it in enumerate(items or []):
                it_title = str(it.get("title") or "").strip()
                if not it_title:
                    continue
                self._conn.execute(
                    "INSERT INTO urgent_task_items(id, task_id, title, assignee_name, assignee_email, "
                    "assignee_slack_id, status, sort_order, created_at) VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?)",
                    (
                        f"ui_{uuid.uuid4().hex[:10]}",
                        tid,
                        it_title[:200],
                        str(it.get("assignee_name") or "").strip(),
                        str(it.get("assignee_email") or "").strip().lower(),
                        str(it.get("assignee_slack_id") or "").strip(),
                        idx,
                        now,
                    ),
                )
        return self.get(tid)  # type: ignore[return-value]

    def create_from_text(
        self,
        raw_text: str,
        *,
        source: str = "slack",
        requester_email: str = "",
        requester_name: str = "",
        slack_channel_id: str = "",
        slack_thread_ts: str = "",
        slack_names: Optional[dict[str, str]] = None,
    ) -> dict[str, Any]:
        parsed = parse_urgent_directive(raw_text, users=self.ops.list_users(), slack_names=slack_names)
        return self.create(
            title=parsed["title"],
            description=parsed["description"],
            priority=parsed["priority"],
            due_date=parsed["due_date"],
            source=source,
            requester_email=requester_email,
            requester_name=requester_name,
            slack_channel_id=slack_channel_id,
            slack_thread_ts=slack_thread_ts,
            items=parsed["items"],
        )

    def set_slack_binding(self, task_id: str, *, channel_id: str, thread_ts: str, card_ts: str = "") -> None:
        self._exec(
            "UPDATE urgent_tasks SET slack_channel_id=?, slack_thread_ts=?, slack_card_ts=?, updated_at=? WHERE id=?",
            (channel_id, thread_ts, card_ts, now_iso(), task_id),
        )

    @retry_locked
    def update(self, task_id: str, **changes: Any) -> Optional[dict[str, Any]]:
        cur = self._one("SELECT * FROM urgent_tasks WHERE id=?", (task_id,))
        if not cur:
            return None
        title = str(changes.get("title", cur["title"])).strip()[:160] or cur["title"]
        desc = str(changes.get("description", cur["description"])).strip()[:2000]
        prio = changes.get("priority", cur["priority"])
        if prio not in PRIORITIES:
            prio = cur["priority"]
        st = changes.get("status", cur["status"])
        if st not in TASK_STATUSES:
            st = cur["status"]
        due = changes.get("due_date", cur["due_date"])
        if due and due != cur["due_date"]:
            due = resolve_korean_due_date(str(due)) or str(due)[:10]
        summary_md = changes.get("summary_md", cur["summary_md"])
        now = now_iso()
        finish = st == "done" and cur["status"] != "done"
        left = self._rows("SELECT title, assignee_name FROM urgent_task_items WHERE task_id=? AND status<>'done' "
                          "ORDER BY sort_order", (task_id,)) if st == "done" and changes.get("complete_all_items") else []
        with self._lock, self._conn, tracking(self._conn, URGENT.at(
                task_id, verb="완료" if finish else "", summary=f"함께 완료: {self._parts_text(left)}" if left else "")):
            self._conn.execute(
                "UPDATE urgent_tasks SET title=?, description=?, priority=?, status=?, due_date=?, summary_md=?, updated_at=? WHERE id=?",
                (title, desc, prio, st, due or "", summary_md, now, task_id),
            )
            if st == "done" and changes.get("complete_all_items"):
                self._conn.execute(
                    "UPDATE urgent_task_items SET status='done', done_by=?, done_at=? WHERE task_id=? AND status<>'done'",
                    (resolve_who(self._conn)[0].name, now, task_id),
                )
        return self.get(task_id)

    @retry_locked
    def add_item(
        self,
        task_id: str,
        *,
        title: str,
        assignee_name: str = "",
        assignee_email: str = "",
        assignee_slack_id: str = "",
    ) -> Optional[dict[str, Any]]:
        cur = self._one("SELECT id, status FROM urgent_tasks WHERE id=?", (task_id,))
        if not cur or not title.strip():
            return None
        email = assignee_email.strip().lower()
        name = assignee_name.strip()
        sid = assignee_slack_id.strip()
        if email and not name:
            u = self.ops.get_user(email)
            if u:
                name = u["display_name"]
                sid = sid or u["slack_user_id"]
        cnt = self._one("SELECT COALESCE(MAX(sort_order), -1) + 1 AS n FROM urgent_task_items WHERE task_id=?", (task_id,))
        now = now_iso()
        iid = f"ui_{uuid.uuid4().hex[:10]}"
        with self._lock, self._conn, tracking(self._conn, URGENT_ITEM.at(iid)):
            self._conn.execute(
                "INSERT INTO urgent_task_items(id, task_id, title, assignee_name, assignee_email, assignee_slack_id, "
                "status, sort_order, created_at) VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?)",
                (iid, task_id, title.strip()[:200], name, email, sid, int(cnt["n"]), now),
            )
            new_st = "in_progress" if cur["status"] == "done" else cur["status"]
            self._conn.execute("UPDATE urgent_tasks SET status=?, updated_at=? WHERE id=?", (new_st, now, task_id))
        return self.get(task_id)

    @retry_locked
    def toggle_item(self, task_id: str, item_id: str, *, actor: str = "", status: Optional[str] = None) -> Optional[dict[str, Any]]:
        it = self._one("SELECT * FROM urgent_task_items WHERE id=? AND task_id=?", (item_id, task_id))
        if not it:
            return None
        next_st = status if status in ("open", "done") else ("open" if it["status"] == "done" else "done")
        if next_st == it["status"]:
            # 목표 상태 지정 방식: 같은 요청의 재전송·중복 클릭은 무변경 처리(0→50→0 왕복 방지)
            task = self.get(task_id)
            return {**task, "unchanged": True} if task else None
        now = now_iso()
        with self._lock, self._conn, tracking(self._conn, URGENT_ITEM.at(item_id, verb="완료" if next_st == "done" else "완료 취소")):
            self._conn.execute(
                "UPDATE urgent_task_items SET status=?, done_by=?, done_at=? WHERE id=?",
                (next_st, actor if next_st == "done" else "", now if next_st == "done" else "", item_id),
            )
            items = [dict(r) for r in self._conn.execute("SELECT status FROM urgent_task_items WHERE task_id=?", (task_id,)).fetchall()]
            if items and all(x["status"] == "done" for x in items):
                task_st = "done"
            elif any(x["status"] == "done" for x in items):
                task_st = "in_progress"
            else:
                task_st = "open"
            with derived("세부 업무에 맞춤"), tracking(self._conn, URGENT.at(task_id)):
                self._conn.execute("UPDATE urgent_tasks SET status=?, updated_at=? WHERE id=?", (task_st, now, task_id))
        return self.get(task_id)

    def delete_item(self, task_id: str, item_id: str) -> Optional[dict[str, Any]]:
        self._exec("DELETE FROM urgent_task_items WHERE id=? AND task_id=?", (item_id, task_id), URGENT_ITEM.at(item_id))
        return self.get(task_id)

    @retry_locked
    def delete(self, task_id: str) -> bool:
        items = self._parts_text(self._rows("SELECT title, assignee_name FROM urgent_task_items WHERE task_id=? "
                                            "ORDER BY sort_order", (task_id,)))
        files = ", ".join(f["original_name"] for f in self._rows("SELECT original_name FROM urgent_task_files WHERE task_id=?", (task_id,)))
        gone = "\n".join(x for x in (f"세부 업무: {items}" if items else "", f"취합 자료: {files}" if files else "") if x)
        with self._lock, self._conn, tracking(self._conn, URGENT.at(task_id, summary=gone)):
            self._conn.execute("DELETE FROM urgent_task_items WHERE task_id=?", (task_id,))
            self._conn.execute("DELETE FROM urgent_task_files WHERE task_id=?", (task_id,))
            return self._conn.execute("DELETE FROM urgent_tasks WHERE id=?", (task_id,)).rowcount > 0

    def add_file(
        self,
        task_id: str,
        *,
        original_name: str,
        stored_path: Path,
        source: str = "slack",
        uploaded_by: str = "",
        summary: str = "",
    ) -> Optional[dict[str, Any]]:
        if not self._one("SELECT 1 FROM urgent_tasks WHERE id=?", (task_id,)):
            return None
        fid = f"uf_{uuid.uuid4().hex[:10]}"
        url_path = f"/static/workspace/_urgent/{task_id}/{stored_path.name}"
        now = now_iso()
        self._exec(
            "INSERT INTO urgent_task_files(id, task_id, original_name, stored_path, url_path, source, uploaded_by, summary, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (fid, task_id, original_name[:200], str(stored_path), url_path, source, uploaded_by[:120], summary[:500], now),
            URGENT_FILE.at(fid),
        )
        self._exec("UPDATE urgent_tasks SET updated_at=? WHERE id=?", (now, task_id))
        return self.get(task_id)

    def build_synthesis_markdown(self, task_id: str, *, thread_messages: Optional[list[dict[str, Any]]] = None) -> str:
        """취합된 체크리스트 진행 상태 · 스레드 논의 · 첨부 자료를 1페이지 보고 요약 Markdown으로 정리한다."""
        task = self.get(task_id)
        if not task:
            return ""
        lines = [
            f"### 📋 #긴급업무 취합 요약 — {task['title']}",
            f"- **마감 기한**: {task['due_date'] or '미지정'} ({task['d_label'] or '일정 확인'})",
            f"- **전체 진행률**: {task['done_count']}/{task['total_count']} 완료 ({task['progress_pct']}%)",
            "",
            "#### 1. 담당별 수행 현황",
        ]
        if task["items"]:
            for it in task["items"]:
                mark = "✅ 완료" if it["status"] == "done" else "⏳ 진행 중"
                who = it["assignee_name"] or "담당 미지정"
                lines.append(f"- **{who}** — {it['title']} ({mark})")
        else:
            lines.append("- 등록된 세부 분배 항목이 없습니다.")

        if task["files"]:
            lines += ["", f"#### 2. 취합된 첨부 자료 ({len(task['files'])}건)"]
            for f in task["files"]:
                by = f" · {f['uploaded_by']}" if f.get("uploaded_by") else ""
                lines.append(f"- `{f['original_name']}` ({f['source']}{by})")

        msgs = [m for m in (thread_messages or []) if (m.get("text") or "").strip()]
        if msgs:
            lines += ["", "#### 3. Slack 스레드 주요 공유 내용"]
            for m in msgs[-8:]:
                speaker = m.get("speaker") or m.get("user_id") or "팀원"
                txt = " ".join(str(m.get("text") or "").splitlines()).strip()[:180]
                lines.append(f"- **{speaker}**: {txt}")

        generated_at = now_iso()
        lines.insert(1, f"- **작성 시각**: {_fmt_kst(generated_at)} (이후 변경 사항은 미반영)")
        summary = "\n".join(lines)
        self.update(task_id, summary_md=summary)
        self._exec(
            "UPDATE urgent_tasks SET summary_at=?, summary_basis=? WHERE id=?",
            (generated_at, self._basis(task["items"], task["files"]), task_id),
        )
        return summary

    def recommend_ax_actions(self, task_id: str) -> list[dict[str, Any]]:
        """Engine 3.4.0: #긴급업무 제목·설명·체크리스트·첨부파일을 분석해 AX가 대신 처리할 수 있는 추천 작업 2~4개를 생성한다."""
        task = self.get(task_id)
        if not task:
            return []
        title = task.get("title") or ""
        desc = task.get("description") or ""
        items = task.get("items") or []
        files = task.get("files") or []
        open_items = [it for it in items if it.get("status") != "done"]
        done_items = [it for it in items if it.get("status") == "done"]
        blob = f"{title} {desc}".lower()
        recs: list[dict[str, Any]] = []

        if any(k in blob for k in ("조사", "리서치", "비교", "검토", "동향", "특허", "논문", "견적", "소재", "시장", "스펙")):
            recs.append({
                "id": f"rec_res_{task_id}",
                "kind": "copilot",
                "badge": "AI 조사",
                "title": f"'{title}' 핵심 자료 빠른 조사",
                "reason": "관련 최신 동향·기술 자료를 코파일럿이 빠르게 요약해 드립니다.",
                "cta_label": "빠른 조사 시작",
                "prompt": f"긴급업무 '{title}' 관련 핵심 자료와 쟁점을 빠르게 조사해서 5줄로 정리해줘. ({desc[:120]})",
            })

        if len(items) == 0:
            recs.append({
                "id": f"rec_split_{task_id}",
                "kind": "copilot",
                "badge": "업무 분배",
                "title": "세부 실행 항목 · 담당자 분배안 제안",
                "reason": "아직 하위 체크리스트가 없습니다. 역할별 실행 항목을 자동 제안받을 수 있습니다.",
                "cta_label": "분배안 받기",
                "prompt": f"긴급업무 '{title}'을 수행하기 위한 세부 체크리스트 3~5개와 직군별(기획/회로/기구/펌웨어) 추천 담당자를 제안해줘.",
            })

        if done_items or files or any(k in blob for k in ("보고", "발표", "회의", "공유", "정리", "요약")):
            recs.append({
                "id": f"rec_synth_{task_id}",
                "kind": "synthesize",
                "badge": "1페이지 요약",
                "title": "현재 진행·첨부 자료 1페이지 보고 요약 생성",
                "reason": f"완료 {len(done_items)}/{len(items)}건 · 첨부 {len(files)}건을 즉시 보고 형식으로 정리합니다.",
                "cta_label": "요약 만들기",
                "task_id": task_id,
            })

        if any(k in blob for k in ("대표", "임원", "보고", "업체", "외주", "고객", "거래처", "발주", "협조", "요청", "메일")) or task.get("status") == "done":
            recs.append({
                "id": f"rec_mail_{task_id}",
                "kind": "mail",
                "badge": "메일 초안",
                "title": f"'{title}' 공유 · 확인 메일 초안 작성",
                "reason": "진행 현황과 취합 첨부파일을 포함한 이카운트 메일 초안을 미리 작성합니다.",
                "cta_label": "메일 초안 열기",
                "context_type": "urgent_task",
                "context_id": task_id,
                "instruction": f"긴급업무 '{title}' 진행 결과 및 요청 사항을 간결하고 명확하게 전달하는 메일 초안 작성",
            })

        # 3.5.0: 공학 문제(불량 · 발열 · 측정 · 회로 · 기구 · 펌웨어)는 HW/FW/ME 관점 원인 분석을 먼저 권한다
        eng = [k for k in ("불량", "발열", "고장", "소음", "누수", "방수", "측정", "시험", "회로", "기구", "펌웨어",
                           "배터리", "모터", "센서", "pcb", "금형", "사출", "전류", "전압", "온도") if k in blob]
        if eng:
            recs.insert(0, {
                "id": f"rec_eng_{task_id}",
                "kind": "copilot",
                "badge": "원인 분석",
                "title": "HW · FW · ME 관점 원인 후보와 확인 순서",
                "reason": f"'{', '.join(eng[:3])}' 관련 업무입니다. 회로 · 펌웨어 · 기구 쪽에서 의심할 원인과 먼저 확인할 측정을 정리합니다.",
                "cta_label": "원인 분석 받기",
                "prompt": (f"긴급업무 '{title}'({desc[:160]})에 대해 회로(HW) · 펌웨어(FW) · 기구(ME) 관점에서 가능한 원인 후보를 "
                           "가능성 순으로 3~5개 들고, 각 원인을 확인할 측정 · 시험 방법과 필요한 장비를 표로 정리해줘."),
            })
        if task.get("due_date") and not any(it.get("due_date") for it in items) and items:
            recs.append({
                "id": f"rec_sched_{task_id}",
                "kind": "copilot",
                "badge": "일정 역산",
                "title": f"마감 {task['due_date']}에서 거꾸로 항목별 기한 잡기",
                "reason": "항목에 기한이 없습니다. 마감일 기준으로 항목별 기한과 순서를 제안합니다.",
                "cta_label": "기한 제안 받기",
                "prompt": (f"긴급업무 '{title}' 마감이 {task['due_date']}야. 남은 항목("
                           + ", ".join(it["title"] for it in open_items[:6]) + ")의 순서와 항목별 기한을 역산해서 제안해줘."),
            })

        if open_items and len(recs) < 3:
            sample = ", ".join(it["title"] for it in open_items[:2])
            recs.append({
                "id": f"rec_guide_{task_id}",
                "kind": "copilot",
                "badge": "실행 지원",
                "title": f"미완료 항목({sample}) 초안 빠르게 작성",
                "reason": f"남은 항목 {len(open_items)}건의 초안이나 체크 포인트를 AI가 먼저 잡아드립니다.",
                "cta_label": "AI 초안 도움",
                "prompt": f"긴급업무 '{title}'의 남은 항목({sample})을 빠르게 끝낼 수 있도록 핵심 초안과 체크리스트를 작성해줘.",
            })

        if not recs:
            recs.append({
                "id": f"rec_next_{task_id}",
                "kind": "copilot",
                "badge": "다음 할 일",
                "title": "지금 바로 할 일 3가지 정리",
                "reason": "업무 내용을 읽고 오늘 먼저 할 일과 필요한 자료를 정리합니다.",
                "cta_label": "할 일 정리 받기",
                "prompt": f"긴급업무 '{title}'({desc[:160]})을 끝내려면 오늘 먼저 할 일 3가지와 필요한 자료 · 협조할 사람을 정리해줘.",
            })
        return recs[:4]
