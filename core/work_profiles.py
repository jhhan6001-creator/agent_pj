"""Engine 2.8.0 · 팀장 PC 로컬 개인별 업무 성향 메모리 (Work-Style Memory) & 제안 피드백 학습 루프.

- 완전 로컬 저장: `data/blackboard.db` (`member_work_profiles`, `suggestion_feedback`) + `workspace/_profiles/{safe_email}.md`
- 인격/감성적 평가 금지: 오직 객관적 업무 신호(선호 활동 채널, 강점 도메인, 반복 병목 유형, 제안 실행/무시 가중치, 팀장 지침 메모)만 누적한다.
- 프로필 원본 열람·수정은 관리자/팀장(`manage_users_permissions`) 전용으로 격리한다.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .db_utils import connect as db_connect, retry_locked

log = logging.getLogger("rdax.work_profiles")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_email_file(email: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", (email or "unknown").strip().lower())
    return (cleaned[:80] or "unknown") + ".md"


class WorkProfileStore:
    """팀장 PC 로컬 개인별 업무 성향 메모리 및 제안 클릭/무시 피드백 저장소."""

    def __init__(self, engine: Any):
        self.engine = engine
        self.db_path = Path(engine.settings.db_path)
        self.profiles_dir = Path(engine.settings.workspace_dir) / "_profiles"
        self.profiles_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS copilot_context (
                    email TEXT PRIMARY KEY, state_json TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS member_work_profiles (
                    email TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL DEFAULT '',
                    discipline TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL DEFAULT 'member',
                    preferred_channel TEXT NOT NULL DEFAULT 'balanced',
                    work_rhythm TEXT NOT NULL DEFAULT 'standard',
                    strengths_json TEXT NOT NULL DEFAULT '[]',
                    bottleneck_patterns_json TEXT NOT NULL DEFAULT '[]',
                    action_weights_json TEXT NOT NULL DEFAULT '{}',
                    lead_notes TEXT NOT NULL DEFAULT '',
                    profile_md TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS suggestion_feedback (
                    id TEXT PRIMARY KEY,
                    user_email TEXT NOT NULL,
                    suggestion_key TEXT NOT NULL,
                    suggestion_type TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    project_id TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_sugg_fb_user ON suggestion_feedback(user_email, suggestion_key, created_at DESC);
            """)

    def forget_learning(self, email: str) -> dict[str, int]:
        """개인 기억 삭제 (4.5.0): 제안 피드백 · 학습된 유형 가중치 · 이어하기 포인터. 팀장 메모 · 직군은 남긴다."""
        em = (email or "").strip().lower()
        return {"feedback": self._exec("DELETE FROM suggestion_feedback WHERE user_email=?", (em,)) or 0,
                "weights": self._exec("UPDATE member_work_profiles SET action_weights_json='{}', updated_at=? "
                                      "WHERE lower(email)=?", (now_iso(), em)) or 0,
                "context": self._exec("DELETE FROM copilot_context WHERE lower(email)=?", (em,)) or 0}

    def remember(self, email: str, visible: set[str], recent: dict[str, Any],
                 project: str = "", message: str = "", *, learn: bool = True) -> dict[str, Any]:
        """Own preferences and resumable pointers only. Never persist prompt or file contents.
        learn=False (코파일럿): 답변 형식은 여기 남기지 않는다. 4.26.0 부터 가르친 말은 copilot_memory 한 곳에 둔다."""
        email = email.strip().lower()
        if not email:
            return {}
        with self._lock:
            row = self._one("SELECT state_json FROM copilot_context WHERE email=?", (email,))
            state = json.loads(row["state_json"]) if row else {}
            prefs = state.setdefault("preferences", {})
            if learn and message.startswith(("앞으로", "항상")):
                for term in ("결론부터", "표로", "그래프로", "간단히", "상세히"):
                    if term in message and not any(x in message for x in ("말고", "하지", "빼")):
                        prefs["detail" if term in ("간단히", "상세히") else "format"] = term
            if message.strip() == "내 업무 기억 초기화":
                self._exec("DELETE FROM copilot_context WHERE email=?", (email,))
                return {}
            focus = [f for f in state.get("focus", []) if f["project_id"] in visible
                     and f["at"] >= (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()]
            if project in visible and message:
                focus.insert(0, {"project_id": project, "at": now_iso()})
            distinct = {}
            for item in focus:
                distinct.setdefault(item["project_id"], item)
            state.update(schema_version=1, focus=list(distinct.values())[:5],
                         pending=recent.get("focus_tasks", []),
                         activity_ids=[a["event_id"] for a in recent.get("activities", []) if a.get("event_id")])
            channels = [a.get("source") for a in recent.get("activities", []) if a.get("source")]
            if len(channels) >= 3:
                state["recent_channel"] = max(dict.fromkeys(channels), key=channels.count)
            else:
                state.pop("recent_channel", None)
            encoded = json.dumps(state, ensure_ascii=False)
            if not row or row["state_json"] != encoded:
                self._exec("INSERT OR REPLACE INTO copilot_context VALUES (?,?,?)", (email, encoded, now_iso()))
            return state

    def take_preferences(self, email: str) -> list[str]:
        """예전에 남긴 답변 형식 낱말을 꺼내고 지운다 (copilot_memory 로 옮길 때 한 번)."""
        email = (email or "").strip().lower()
        with self._lock:
            row = self._one("SELECT state_json FROM copilot_context WHERE email=?", (email,))
            state = json.loads(row["state_json"]) if row else {}
            words = [str(v) for v in (state.get("preferences") or {}).values()]
            if words:
                state["preferences"] = {}
                self._exec("UPDATE copilot_context SET state_json=? WHERE email=?", (json.dumps(state, ensure_ascii=False), email))
        return words

    def briefing_preferences(self, email, today):
        email = email.strip().lower()
        profile = self.get_profile(email) or {}
        rows = self._rows("SELECT suggestion_key,outcome FROM suggestion_feedback WHERE user_email=? "
                          "AND suggestion_key LIKE ? ORDER BY created_at", (email, f"desk:{today}:%"))
        latest = {r["suggestion_key"]: r["outcome"] for r in rows}
        row = self._one("SELECT state_json FROM copilot_context WHERE email=?", (email,))
        state = json.loads(row["state_json"]) if row else {}
        since = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
        recent = {r["project_id"] for r in state.get("focus", []) if r["at"] >= since}
        return profile.get("action_weights", {}), {k for k, v in latest.items() if v == "dismissed"}, recent

    def close(self) -> None:
        self._conn.close()

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    def _one(self, sql: str, args: Iterable[Any] = ()) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(sql, tuple(args)).fetchone()
        return dict(row) if row else None

    @retry_locked
    def _exec(self, sql: str, args: Any = ()) -> int:
        params = args if isinstance(args, dict) else tuple(args)
        with self._lock, self._conn:
            return self._conn.execute(sql, params).rowcount

    @staticmethod
    def _decode(row: dict[str, Any]) -> dict[str, Any]:
        def _j(raw: Any, default: Any) -> Any:
            try:
                val = json.loads(raw or "")
                return val if isinstance(val, type(default)) else default
            except ValueError:
                return default

        return {
            **row,
            "strengths": _j(row.get("strengths_json"), []),
            "bottleneck_patterns": _j(row.get("bottleneck_patterns_json"), []),
            "action_weights": _j(row.get("action_weights_json"), {}),
        }

    def get_profile(self, email: str) -> Optional[dict[str, Any]]:
        em = (email or "").strip().lower()
        if not em:
            return None
        row = self._one("SELECT * FROM member_work_profiles WHERE lower(email)=lower(?)", (em,))
        return self._decode(row) if row else None

    @staticmethod
    def lead_view(profile: dict[str, Any]) -> dict[str, Any]:
        """Platform 4.87.0 (5.0 C5): 팀장 · 관리자 화면용. 개인별 제안 수락 성향(가중치 · 그 줄)을 뺀다."""
        out = {k: v for k, v in profile.items() if k not in ("action_weights", "action_weights_json")}
        md = str(out.get("profile_md") or "")
        out["profile_md"] = "".join(ln for ln in md.splitlines(keepends=True) if not ln.startswith("- **제안 선호 가중치**"))
        return out

    def list_profiles(self) -> list[dict[str, Any]]:
        rows = self._rows("SELECT * FROM member_work_profiles ORDER BY role, display_name, email")
        return [self._decode(r) for r in rows]

    def action_weight(self, email: str, suggestion_type: str) -> float:
        prof = self.get_profile(email)
        if not prof:
            return 1.0
        try:
            return float(prof["action_weights"].get(suggestion_type, 1.0))
        except (TypeError, ValueError):
            return 1.0

    def is_dismissed(self, email: str, suggestion_key: str, *, cooldown_hours: int = 72) -> bool:
        em = (email or "").strip().lower()
        if not em or not suggestion_key:
            return False
        since = (datetime.now(timezone.utc) - timedelta(hours=cooldown_hours)).isoformat()
        row = self._one(
            "SELECT outcome FROM suggestion_feedback WHERE lower(user_email)=lower(?) "
            "AND suggestion_key=? AND created_at >= ? ORDER BY created_at DESC LIMIT 1",
            (em, suggestion_key, since),
        )
        return bool(row and row["outcome"] == "dismissed")

    @retry_locked
    def record_feedback(
        self,
        email: str,
        *,
        suggestion_key: str,
        suggestion_type: str,
        outcome: str,
        project_id: str = "",
    ) -> dict[str, Any]:
        """제안 실행(`executed`) 또는 무시(`dismissed`) 기록 + 실시간 유형별 가중치 자동 학습 (토큰 0원)."""
        em = (email or "local").strip().lower()
        out = "executed" if outcome == "executed" else "dismissed"
        now = now_iso()
        self._exec(
            "INSERT INTO suggestion_feedback(id, user_email, suggestion_key, suggestion_type, outcome, project_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (f"sf_{uuid.uuid4().hex[:10]}", em, suggestion_key[:160], suggestion_type[:60], out, project_id[:120], now),
        )
        prof = self.get_profile(em)
        weights = dict(prof["action_weights"]) if prof else {}
        cur_w = float(weights.get(suggestion_type, 1.0))
        delta = 0.25 if out == "executed" else -0.30
        weights[suggestion_type] = round(max(0.25, min(2.5, cur_w + delta)), 2)

        if prof:
            self._exec(
                "UPDATE member_work_profiles SET action_weights_json=?, updated_at=? WHERE lower(email)=lower(?)",
                (json.dumps(weights, ensure_ascii=False), now, em),
            )
        else:
            u = self.engine.ops.get_user(em)
            self._exec(
                "INSERT INTO member_work_profiles(email, display_name, discipline, role, action_weights_json, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    em,
                    (u or {}).get("display_name") or em.split("@")[0],
                    (u or {}).get("discipline") or "",
                    (u or {}).get("role") or "member",
                    json.dumps(weights, ensure_ascii=False),
                    now,
                ),
            )
        return {"ok": True, "outcome": out, "suggestion_type": suggestion_type, "weight": weights[suggestion_type]}

    def update_lead_notes(self, email: str, lead_notes: str) -> dict[str, Any]:
        """팀장/관리자 전용 수동 업무 지침 메모 저장 (예: '목표 수치와 마감일을 먼저 제시하면 실행 속도가 빠름')."""
        em = (email or "").strip().lower()
        if not em:
            raise ValueError("이메일을 입력해 주세요.")
        if not self.get_profile(em):
            self.refresh_profile(em)
        self._exec(
            "UPDATE member_work_profiles SET lead_notes=?, updated_at=? WHERE lower(email)=lower(?)",
            ((lead_notes or "").strip()[:1500], now_iso(), em),
        )
        return self.refresh_profile(em)

    def refresh_profile(self, email: str) -> dict[str, Any]:
        """팀원의 최근 활동·병목·긴급업무·피드백 신호를 집계해 팀장 PC 로컬 프로필(.md 포함)을 증분 갱신한다."""
        em = (email or "").strip().lower()
        u = self.engine.ops.get_user(em) or {}
        existing = self.get_profile(em) or {}
        display_name = u.get("display_name") or existing.get("display_name") or em.split("@")[0]
        discipline = u.get("discipline") or existing.get("discipline") or ""
        role = u.get("role") or existing.get("role") or "member"
        slack_id = u.get("slack_user_id") or ""

        # 1. Slack vs 대시보드 선호 채널 분석 (최근 30일)
        since = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        logs = self.engine.ops.list_activity(since=since, limit=500)
        mine = [
            r for r in logs
            if (slack_id and r.get("slack_user_id") == slack_id)
            or (em and (r.get("actor_email") or "").lower() == em)
        ]
        slack_n = sum(1 for r in mine if (r.get("source") or "slack") == "slack")
        dash_n = sum(1 for r in mine if r.get("source") in ("dashboard", "mobile"))
        if slack_n >= dash_n * 2 and slack_n >= 2:
            preferred_channel = "slack_first"
        elif dash_n >= slack_n * 2 and dash_n >= 2:
            preferred_channel = "dashboard_first"
        else:
            preferred_channel = "balanced"

        # 2. 강점 도메인 & 활동 패턴
        strengths: list[str] = []
        disc_map = {"hw": "회로·전력 설계", "me": "기구·소재·방열", "fw": "펌웨어·제어 알고리즘", "planner": "기획·일정·보고", "lead": "과제 총괄·의사결정"}
        if discipline in disc_map:
            strengths.append(disc_map[discipline])
        file_uploads = sum(1 for r in mine if r.get("action_type") == "file_upload")
        if file_uploads >= 2:
            strengths.append(f"자료·파형 공유 활발({file_uploads}건)")
        urgent_done = 0
        urgent_store = getattr(self.engine, "urgent", None)
        if urgent_store is not None:
            for ut in urgent_store.list(include_done=True, limit=100):
                for it in ut.get("items") or []:
                    if it.get("status") == "done" and (
                        (it.get("assignee_email") or "").lower() == em
                        or (slack_id and it.get("assignee_slack_id") == slack_id)
                    ):
                        urgent_done += 1
        if urgent_done >= 1:
            strengths.append(f"#긴급업무 신속 처리({urgent_done}건 완료)")

        # 3. 자주 겪는 병목 유형
        bn_counts: dict[str, int] = {}
        bn_store = getattr(self.engine, "bottlenecks", None)
        if bn_store is not None:
            for b in bn_store.list(statuses=("open", "escalated", "resolved"), limit=200):
                if (b.get("owner_email") or "").lower() == em:
                    lbl = b.get("category_label") or b.get("category") or "기타"
                    bn_counts[lbl] = bn_counts.get(lbl, 0) + 1
        bn_patterns = [f"{k}({v}건)" for k, v in sorted(bn_counts.items(), key=lambda x: -x[1])[:3]]

        # 4. 업무 리듬 추정
        work_rhythm = "proactive" if urgent_done >= 2 and not bn_patterns else ("deadline_sensitive" if bn_patterns else "standard")
        weights = existing.get("action_weights") or {}
        lead_notes = existing.get("lead_notes") or ""

        # 5. 팀장 PC 로컬 Markdown 메모리 생성 (`workspace/_profiles/{safe_email}.md`)
        ch_label = {"slack_first": "Slack 소통 중심", "dashboard_first": "대시보드·모바일 중심", "balanced": "Slack · 대시보드 균형"}[preferred_channel]
        rhythm_label = {"proactive": "선제 완료형", "deadline_sensitive": "외부 병목·일정 선제 확인 권장", "standard": "안정적 수행형"}[work_rhythm]
        md_lines = [
            f"# 업무 성향 메모리 — {display_name} ({em})",
            f"- **직군 / 역할**: {discipline or '미지정'} / {role}",
            f"- **주요 활동 채널**: {ch_label} (최근 30일 Slack {slack_n}건 · 대시보드 {dash_n}건)",
            f"- **업무 리듬**: {rhythm_label}",
            f"- **관찰된 강점**: {', '.join(strengths) if strengths else '데이터 누적 중'}",
            f"- **주요 병목 패턴**: {', '.join(bn_patterns) if bn_patterns else '특이 병목 없음'}",
        ]
        # Platform 4.87.0 (5.0 C5): 팀장 PC 의 .md 에 팀원별 제안 수락 성향(가중치)을 적지 않는다. 가중치는 본인 제안 순서에만 쓴다
        if lead_notes:
            md_lines += ["", "## 팀장 업무 지침 메모", lead_notes]
        profile_md = "\n".join(md_lines) + "\n"

        now = now_iso()
        self._exec(
            "INSERT INTO member_work_profiles(email, display_name, discipline, role, preferred_channel, work_rhythm, "
            "strengths_json, bottleneck_patterns_json, action_weights_json, lead_notes, profile_md, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(email) DO UPDATE SET display_name=excluded.display_name, discipline=excluded.discipline, "
            "role=excluded.role, preferred_channel=excluded.preferred_channel, work_rhythm=excluded.work_rhythm, "
            "strengths_json=excluded.strengths_json, bottleneck_patterns_json=excluded.bottleneck_patterns_json, "
            "profile_md=excluded.profile_md, updated_at=excluded.updated_at",
            (
                em, display_name, discipline, role, preferred_channel, work_rhythm,
                json.dumps(strengths, ensure_ascii=False),
                json.dumps(bn_patterns, ensure_ascii=False),
                json.dumps(weights, ensure_ascii=False),
                lead_notes, profile_md, now,
            ),
        )
        try:
            (self.profiles_dir / _safe_email_file(em)).write_text(profile_md, encoding="utf-8")
        except OSError:
            log.debug("로컬 프로필 .md 저장 실패 (%s)", em, exc_info=True)
        return self.get_profile(em)  # type: ignore[return-value]

    def refresh_all_profiles(self) -> list[dict[str, Any]]:
        """활성 팀원 전체의 로컬 업무 성향 메모리를 일괄 갱신한다."""
        out: list[dict[str, Any]] = []
        for u in self.engine.ops.list_users():
            if u.get("is_active") and u.get("email"):
                out.append(self.refresh_profile(u["email"]))
        return out

    def guidance_hint_for(self, email: str) -> str:
        """제안·메일·긴급업무 지침 작성 시 참고할 1줄 맞춤형 힌트를 반환한다."""
        prof = self.get_profile(email)
        if not prof:
            return ""
        if prof.get("lead_notes"):
            return prof["lead_notes"].splitlines()[0][:140]
        parts = []
        if prof.get("strengths"):
            parts.append(prof["strengths"][0])
        if prof.get("work_rhythm") == "deadline_sensitive":
            parts.append("일정·외부 회신 선제 확인 권장")
        return " · ".join(parts)
