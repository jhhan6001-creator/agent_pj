"""Platform 3.5.0 · 과제 대화 기록 (개요 탭 「과제 대화」).

대시보드에서 과제에 보낸 지시(개요서 고치기 · 작업 맡기기)와 그에 대한 AI 답 · 질문 · 실패를 한 줄기로 남긴다.
이전에는 AI 결과가 실시간 알림으로만 흘러가서 화면을 옮기거나 새로 고치면 사라졌고, AI가 되묻는 질문에
어디서 답해야 하는지 알 수 없었다.

- 에이전트 프롬프트에 쓰는 events_log(사람 대화)와는 따로 둔다. AI 답을 다시 프롬프트에 넣지 않기 위해서다.
- 본문은 과제 화면에 보이는 요약 수준(최대 4,000자)만 남기고, 산출물 원문은 산출물 표가 그대로 가진다.
"""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .db_utils import connect as db_connect, retry_locked
from .tracks import get_track

ROLES = ("user", "ai", "system")
KINDS = ("brief", "command", "result", "question", "gate", "error", "plan_sync", "note")
MAX_TEXT = 4000


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ProjectDialog:
    def __init__(self, db_path: Path):
        self._lock = threading.RLock()
        self._conn = db_connect(Path(db_path))
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS project_dialog (
                    msg_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    kind TEXT NOT NULL DEFAULT 'command',
                    author_email TEXT NOT NULL DEFAULT '',
                    author_name TEXT NOT NULL DEFAULT '',
                    text TEXT NOT NULL DEFAULT '',
                    meta_json TEXT NOT NULL DEFAULT '{}',
                    reply_to TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_project_dialog_project ON project_dialog(project_id, created_at);
            """)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @retry_locked
    def add(self, project_id: str, *, role: str, kind: str, text: str, author_email: str = "", author_name: str = "",
            meta: Optional[dict[str, Any]] = None, reply_to: str = "") -> dict[str, Any]:
        row = {
            "msg_id": f"dlg_{uuid.uuid4().hex[:12]}", "project_id": project_id,
            "role": role if role in ROLES else "system", "kind": kind if kind in KINDS else "note",
            "author_email": (author_email or "").strip().lower(), "author_name": (author_name or "").strip()[:60],
            "text": (text or "").strip()[:MAX_TEXT], "meta_json": json.dumps(meta or {}, ensure_ascii=False)[:8000],
            "reply_to": reply_to or "", "created_at": now_iso(),
        }
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO project_dialog(msg_id, project_id, role, kind, author_email, author_name, text, meta_json, "
                "reply_to, created_at) VALUES (:msg_id, :project_id, :role, :kind, :author_email, :author_name, :text, "
                ":meta_json, :reply_to, :created_at)", row)
        return self._public(row)

    def list(self, project_id: str, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM project_dialog WHERE project_id=? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (project_id, max(1, min(int(limit), 100)))).fetchall()
        return [self._public(dict(r)) for r in reversed(rows)]

    @staticmethod
    def _public(row: dict[str, Any]) -> dict[str, Any]:
        try:
            meta = json.loads(row.get("meta_json") or "{}")
        except ValueError:
            meta = {}
        out = {k: v for k, v in row.items() if k != "meta_json"}
        out["meta"] = meta
        return out


# ---------------------------------------------------------------- 개요서 바뀐 항목
BRIEF_FIELDS: tuple[tuple[str, str], ...] = (
    ("title", "과제 이름"), ("necessity", "필요성"), ("background", "설명 · 배경"), ("purpose", "목적"),
    ("final_deliverable", "최종 산출물"), ("evidence", "근거"), ("core_technologies", "핵심 기술"),
    ("materials_parts", "재료 · 부품"), ("equipment", "계측장비"), ("work_packages", "세부 작업 · 일정"),
    ("total_weeks", "전체 기간"), ("recommended_track", "추천 트랙"), ("skippable", "생략 가능 단계"),
    ("open_questions", "팀이 정할 것"),
)
# 계획 단계에 영향을 주는 항목 (바뀌면 단계를 다시 맞출 이유가 된다)
PLAN_AFFECTING = {"purpose", "final_deliverable", "work_packages", "total_weeks", "recommended_track",
                  "core_technologies", "skippable"}


def brief_changes(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, str]]:
    """두 개요서의 바뀐 항목 [{key, label}] (표시 순서 고정)."""
    out = []
    for key, label in BRIEF_FIELDS:
        a, b = (before or {}).get(key), (after or {}).get(key)
        if json.dumps(a, ensure_ascii=False, sort_keys=True) != json.dumps(b, ensure_ascii=False, sort_keys=True):
            out.append({"key": key, "label": label})
    return out


def brief_text(key: str, value: Any) -> str:
    """개요서 항목 하나를 사람이 읽는 글로 (변경 이력의 앞 · 뒤 값)."""
    if value in (None, "", [], {}):
        return ""
    if key == "total_weeks":
        return f"{value}주"
    if key == "recommended_track":
        return get_track(value).name
    if not isinstance(value, list):
        return str(value)
    lines = []
    for v in value:
        if not isinstance(v, dict):
            lines.append(str(v))
        elif key == "work_packages":
            lines.append(f"{v.get('name', '')} · {v.get('start_week', '?')}주차부터 {v.get('duration_weeks', '?')}주"
                         + (f" · {v['discipline']}" if v.get("discipline") else "")
                         + (f" → {v['deliverable']}" if v.get("deliverable") else ""))
        else:
            lines.append(str(v.get("point") or v.get("name") or "") + (f" ({v['source']})" if v.get("source") else ""))
    return "\n".join(f"- {x}" for x in lines)


def plan_affected(changes: list[dict[str, str]]) -> bool:
    return any(c["key"] in PLAN_AFFECTING for c in changes)


def result_kind(kind: str) -> str:
    """EngineResult.kind → 대화 기록 종류."""
    return {"clarify": "question", "gate": "gate", "error": "error", "blocked": "error",
            "cancelled": "note"}.get(kind or "", "result")


def _short(value: Any, limit: int = 110) -> str:
    if isinstance(value, list):
        parts = []
        for v in value[:4]:
            if isinstance(v, dict):
                parts.append(str(v.get("name") or v.get("point") or "").strip())
            else:
                parts.append(str(v).strip())
        text = ", ".join(p for p in parts if p) + (f" 외 {len(value) - 4}건" if len(value) > 4 else "")
    else:
        text = str(value if value is not None else "").strip()
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def brief_reply(after: dict[str, Any], changes: list[dict[str, str]], *, told: bool = True, first: bool = False) -> str:
    """개요서를 쓰거나 고친 뒤의 AI 답 (과제 대화에 남는다). 전문은 개요서 자리에 보이므로 바뀐 항목과 새 값 앞부분, 남은 질문만 적는다.

    told 는 사람이 적은 지시로 고쳤을 때, first 는 처음 쓴 개요서일 때다."""
    if not changes:
        return ("지시대로 다시 썼지만 바뀐 항목이 없습니다. 어느 항목을 어떻게 바꿀지 한 번 더 구체적으로 적어 주세요. "
                "예: 「최종 산출물을 은사 칫솔 시제품 3대와 항균 시험 성적서로 바꿔줘」") if told else "개요서를 다시 썼지만 바뀐 항목이 없습니다."
    labels = ", ".join(c["label"] for c in changes)
    lines = ["개요서를 처음 썼습니다. 고칠 점이 있으면 적어 주세요." if first else f"개요서를 고쳤습니다. 바뀐 항목: {labels}"]
    for c in [] if first else changes[:5]:
        value = after.get(c["key"])
        v = _short(brief_text(c["key"], value) if c["key"] in ("total_weeks", "recommended_track") else value)  # 9 → 9주, 트랙 코드 → 이름
        if v:
            lines.append(f"• {c['label']}: {v}")
    qs = [str(q).strip() for q in (after.get("open_questions") or []) if str(q).strip()][:3]
    if qs:
        lines.append("AI가 확인하고 싶은 점: " + " / ".join(qs) + " — 아래 입력창에 답하면 개요서에 반영합니다.")
    return "\n".join(lines)
