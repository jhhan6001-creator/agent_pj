"""실행 텔레메트리 & 학습 규칙 저장소 (명세서 v0.4 4.1).

data/blackboard.db 에 테이블 3개를 추가한다.
- execution_events : 에이전트 노드별 상태 변화 + 토큰/비용 (대시보드 실시간 흐름도·비용 차트)
- pipeline_runs    : 실행(run) 단위 TaskPlan DAG (흐름도 노드·엣지 복원용)
- learned_rules    : 팀 경험 규칙 승격함. approved 규칙은 에이전트/리뷰어 시스템 프롬프트에 자동 주입

여러 프로세스(본체 + blackboard MCP 서버)가 같은 DB 를 쓰므로 WAL 모드 + busy_timeout 을 건다.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from . import change_log
from .change_log import Entity, Field, tracking
from .db_utils import connect as db_connect, retry_locked

EVENT_STATUSES = ("queued", "running", "reviewing", "rejected", "passed", "escalated", "waiting", "failed",
                  "cancelled", "blocked")
RULE_DOMAINS = ("general", "hw", "fw", "me", "regulatory")
RULE_STATUSES = ("proposed", "approved", "archived")
RULE_STATUS_ALIASES = {"pending": "proposed"}  # v0.62: 옛 이름(pending) 도 받아 준다
RULE_PROMPT_LIMIT = 12
RULE_SIMILARITY = 0.82  # 같은 domain 안에서 이 이상 비슷하면 같은 규칙으로 보고 evidence_count 만 올린다

RULE = Entity("rule", "설계 · 검토 기준", "team", "learned_rules", (
    Field("rule_text", "내용", "long"),
    Field("domain", "분야", "choice", {"general": "공통", "hw": "회로", "fw": "펌웨어", "me": "기구", "regulatory": "규제"}),
    Field("status", "상태", "choice", {"proposed": "승인 대기", "pending": "승인 대기", "approved": "적용 중", "archived": "보관"})),
    pk="rule_id", title="rule_text", project="")


def normalize_rule_status(status: Optional[str]) -> Optional[str]:
    if not status:
        return None
    s = status.strip().lower()
    return RULE_STATUS_ALIASES.get(s, s)


def normalize_rule_text(text: str) -> str:
    """비교용 정규화: 소문자 · 공백/구두점 제거 · 전각 기호 통일."""
    import re
    import unicodedata

    t = unicodedata.normalize("NFKC", text or "").lower()
    t = t.replace("℃", "°c")
    return re.sub(r"[\s\.,;:!?'\"`~()\[\]{}<>·…\-_/]+", "", t)


def rule_similarity(a: str, b: str) -> float:
    import difflib

    na, nb = normalize_rule_text(a), normalize_rule_text(b)
    if not na or not nb:
        return 0.0
    if na == nb or (min(len(na), len(nb)) >= 12 and (na in nb or nb in na)):
        return 1.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


_SCHEMA = """
CREATE TABLE IF NOT EXISTS execution_events (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id        TEXT NOT NULL,
    project_id    TEXT NOT NULL,
    agent_id      TEXT NOT NULL,
    task_id       TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL,
    provider      TEXT NOT NULL DEFAULT '',
    model         TEXT NOT NULL DEFAULT '',
    input_tokens  INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd      REAL NOT NULL DEFAULT 0,
    message       TEXT NOT NULL DEFAULT '',
    data_json     TEXT NOT NULL DEFAULT '{}',
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_exec_project ON execution_events(project_id, id);
CREATE INDEX IF NOT EXISTS idx_exec_run ON execution_events(run_id, id);
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id      TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL,
    thread_id   TEXT NOT NULL DEFAULT '',
    playbook_id TEXT NOT NULL DEFAULT '',
    intent      TEXT NOT NULL DEFAULT '',
    plan_json   TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'running',
    started_at  TEXT NOT NULL,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_project ON pipeline_runs(project_id, started_at);
CREATE TABLE IF NOT EXISTS learned_rules (
    rule_id           TEXT PRIMARY KEY,
    domain            TEXT NOT NULL,
    rule_text         TEXT NOT NULL,
    source_project_id TEXT NOT NULL DEFAULT '',
    status            TEXT NOT NULL DEFAULT 'pending',
    created_at        TEXT NOT NULL
);
"""

# 100만 토큰당 USD (입력, 출력). 모델 ID 앞부분이 맞는 첫 항목을 쓴다. 정확한 단가는 각 제공사 요금표 기준으로
# 조정하세요. 모르는 모델은 제공사 기본값으로 계산한다.
PRICE_PER_MTOK: list[tuple[str, float, float]] = [
    # 2026-12 기준 공개 단가 (Anthropic 요금표, Gemini 3.1 Pro 는 200K 토큰 이하 기준)
    ("claude-opus-5-5", 4.0, 20.0),
    ("claude-opus", 5.0, 25.0),
    ("claude-sonnet-5", 2.0, 10.0),
    ("claude-sonnet", 3.0, 15.0),
    ("claude-haiku-5-5", 0.1, 0.5),
    ("claude-haiku", 1.0, 5.0),
    ("claude-fable-5-2", 8.0, 40.0),
    ("claude-fable", 10.0, 50.0),
    ("gemini-3.1-pro", 2.0, 12.0),
    ("gemini-2.5-pro", 1.25, 10.0),
    ("gemini-3.8-flash", 0.3, 2.5),
    ("gemini-3.5-flash-lite", 0.1, 0.4),
    ("gemini-embedding", 0.15, 0.0),
    ("gpt-5.5", 1.25, 10.0),
    ("gpt-5", 1.25, 10.0),
    ("text-embedding", 0.02, 0.0),
]
PROVIDER_DEFAULT_PRICE: dict[str, tuple[float, float]] = {
    "claude": (2.0, 10.0), "gemini": (1.25, 10.0), "openai": (1.25, 10.0),
}


def cost_usd(provider: str, model: str, input_tokens: int, output_tokens: int) -> float:
    if not provider or provider in ("mock", "python", "worker", "hosted_cli"):  # v0.85 worker · v0.92 hosted_cli = 개인 구독 (추가 비용 0)
        return 0.0
    m = (model or "").lower()
    if "mock" in m:
        return 0.0
    price = next(((i, o) for prefix, i, o in PRICE_PER_MTOK if m.startswith(prefix)), None)
    if price is None:
        price = PROVIDER_DEFAULT_PRICE.get(provider, (0.0, 0.0))
    return round((input_tokens * price[0] + output_tokens * price[1]) / 1_000_000, 6)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now().isoformat()


class Telemetry:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)  # v0.61: WAL + synchronous=NORMAL + busy_timeout=5000
        with self._conn:
            self._conn.executescript(_SCHEMA)
        # v0.62: is_test · evidence_count 등 새 컬럼 (이미 적용됐으면 건너뜀)
        from .db_v08_migration import ensure_billed_to, migrate

        migrate(self.db_path)
        with self._lock, self._conn:  # v0.8: billed_to (팀 공용 키 'team' / 팀원 개인 키 이메일)
            ensure_billed_to(self._conn)
            # Platform 4.28.0: 이 실행을 시킨 사람. 이전 실행은 빈 값(기록 없음)으로 둔다
            have = {r[1] for r in self._conn.execute("PRAGMA table_info(pipeline_runs)")}
            for col in ("requested_by", "requested_name"):
                if col not in have:
                    self._conn.execute(f"ALTER TABLE pipeline_runs ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")

    def close(self) -> None:
        self._conn.close()

    # ------------------------------------------------------------ 실행 이벤트
    @retry_locked
    def record_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """이벤트를 저장하고 id·created_at·cost_usd 가 채워진 dict 를 돌려준다."""
        ev = dict(event)
        ev.setdefault("run_id", "")
        ev.setdefault("project_id", "")
        ev.setdefault("agent_id", "")
        ev.setdefault("task_id", "")
        ev.setdefault("status", "running")
        ev.setdefault("provider", "")
        ev.setdefault("model", "")
        ev["input_tokens"] = int(ev.get("input_tokens") or 0)
        ev["output_tokens"] = int(ev.get("output_tokens") or 0)
        if not ev.get("cost_usd"):
            ev["cost_usd"] = cost_usd(ev["provider"], ev["model"], ev["input_tokens"], ev["output_tokens"])
        ev.setdefault("message", "")
        ev.setdefault("data", {})
        ev["billed_to"] = str(ev.get("billed_to") or "team")  # v0.8 BYOK
        ev["created_at"] = ev.get("created_at") or _now_iso()
        if "is_test" not in ev:  # v0.62
            from .blackboard import is_test_project

            ev["is_test"] = is_test_project(ev["project_id"])
        ev["is_test"] = bool(ev["is_test"])
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO execution_events(run_id, project_id, agent_id, task_id, status, provider, model, "
                "input_tokens, output_tokens, cost_usd, message, data_json, created_at, is_test, billed_to) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (ev["run_id"], ev["project_id"], ev["agent_id"], ev["task_id"], ev["status"], ev["provider"],
                 ev["model"], ev["input_tokens"], ev["output_tokens"], ev["cost_usd"], ev["message"],
                 json.dumps(ev["data"], ensure_ascii=False, default=str), ev["created_at"], int(ev["is_test"]),
                 ev["billed_to"]),
            )
        ev["id"] = cur.lastrowid
        return ev

    @staticmethod
    def _event_row(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["data"] = json.loads(d.pop("data_json") or "{}")
        return d

    def list_events(self, project_id: Optional[str] = None, run_id: Optional[str] = None,
                    limit: int = 200) -> list[dict[str, Any]]:
        sql = "SELECT * FROM execution_events WHERE 1=1"
        args: list[Any] = []
        if project_id:
            sql += " AND project_id = ?"
            args.append(project_id)
        if run_id:
            sql += " AND run_id = ?"
            args.append(run_id)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        return [self._event_row(r) for r in reversed(rows)]

    # ------------------------------------------------------------ 실행 단위 (DAG)
    @retry_locked
    def start_run(self, project_id: str, thread_id: str, plan: dict[str, Any]) -> str:
        run_id = f"run_{_now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:6]}"
        with self._lock, self._conn:
            who, _agent = change_log.resolve_who(self._conn)
            self._conn.execute(
                "INSERT INTO pipeline_runs(run_id, project_id, thread_id, playbook_id, intent, plan_json, status, started_at, "
                "requested_by, requested_name) VALUES (?, ?, ?, ?, ?, ?, 'running', ?, ?, ?)",
                (run_id, project_id, thread_id or "", plan.get("playbook_id") or "", plan.get("intent_summary") or "",
                 json.dumps(plan, ensure_ascii=False, default=str), _now_iso(), who.email, who.name),
            )
        return run_id

    @retry_locked
    def finish_run(self, run_id: str, status: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE pipeline_runs SET status = ?, finished_at = ? WHERE run_id = ?",
                               (status, _now_iso(), run_id))

    def get_run(self, run_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM pipeline_runs WHERE run_id = ?", (run_id,)).fetchone()
        return self._run_row(row) if row else None

    def latest_run(self, project_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM pipeline_runs WHERE project_id = ? ORDER BY started_at DESC, rowid DESC LIMIT 1",
                (project_id,)).fetchone()
        return self._run_row(row) if row else None

    def list_runs(self, project_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM pipeline_runs WHERE project_id = ? ORDER BY started_at DESC, rowid DESC LIMIT ?",
                (project_id, limit)).fetchall()
        return [self._run_row(r) for r in rows]

    @staticmethod
    def _run_row(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["plan"] = json.loads(d.pop("plan_json") or "{}")
        return d

    # ------------------------------------------------------------ 비용 집계
    def cost_summary(self, days: int = 30) -> dict[str, Any]:
        since = (_now() - timedelta(days=days)).isoformat()
        q = ("SELECT {key} AS k, SUM(input_tokens) AS input_tokens, SUM(output_tokens) AS output_tokens, "
             "SUM(cost_usd) AS cost_usd, COUNT(*) AS calls FROM execution_events "
             "WHERE julianday(created_at) >= julianday(?) AND (input_tokens > 0 OR output_tokens > 0) "
             "GROUP BY {key} ORDER BY {key}")
        with self._lock:
            by_model = self._conn.execute(q.format(key="provider || ':' || model"), (since,)).fetchall()
            by_project = self._conn.execute(q.format(key="project_id"), (since,)).fetchall()
            daily_rows = self._conn.execute(
                "SELECT substr(created_at, 1, 10) AS day, provider, SUM(input_tokens) AS input_tokens, "
                "SUM(output_tokens) AS output_tokens, SUM(cost_usd) AS cost_usd FROM execution_events "
                "WHERE julianday(created_at) >= julianday(?) AND (input_tokens > 0 OR output_tokens > 0) "
                "GROUP BY day, provider ORDER BY day", (since,)).fetchall()
        daily: dict[str, dict[str, Any]] = {}
        for r in daily_rows:
            d = daily.setdefault(r["day"], {"day": r["day"], "cost_usd": 0.0, "tokens": 0})
            prov = r["provider"] or "?"
            d[prov] = round((d.get(prov) or 0) + (r["cost_usd"] or 0), 6)
            d["cost_usd"] = round(d["cost_usd"] + (r["cost_usd"] or 0), 6)
            d["tokens"] += (r["input_tokens"] or 0) + (r["output_tokens"] or 0)
            d[f"{prov}_tokens"] = (d.get(f"{prov}_tokens") or 0) + (r["input_tokens"] or 0) + (r["output_tokens"] or 0)

        def rows(rs: list[sqlite3.Row]) -> list[dict[str, Any]]:
            return [{"key": r["k"], "input_tokens": r["input_tokens"] or 0, "output_tokens": r["output_tokens"] or 0,
                     "cost_usd": round(r["cost_usd"] or 0, 6), "calls": r["calls"]} for r in rs]

        today = _now().strftime("%Y-%m-%d")
        return {
            "days": days,
            "today_cost_usd": round(daily.get(today, {}).get("cost_usd", 0.0), 6),
            "total_cost_usd": round(sum(d["cost_usd"] for d in daily.values()), 6),
            "daily": list(daily.values()),
            "by_model": rows(by_model),
            "by_project": rows(by_project),
        }

    def token_source_summary(self, days: int = 30) -> dict[str, Any]:
        """Core PR 5: 토큰 출처별 분리 집계. actual(제공사 사용량) · estimated(Connect 등 로컬 추정) ·
        unavailable(사용량 정보 없음) · cache_hit(캐시 재사용, 호출 0회)를 섞지 않는다. 추정치는 비용에 넣지 않는다."""
        since = (_now() - timedelta(days=days)).isoformat()
        with self._lock:
            rows = self._conn.execute(
                "SELECT COALESCE(json_extract(data_json, '$.token_source'), '') AS src, "
                "COALESCE(json_extract(data_json, '$.cache_hit'), 0) AS hit, COUNT(*) AS calls, "
                "SUM(input_tokens) AS in_tok, SUM(output_tokens) AS out_tok, SUM(cost_usd) AS cost, "
                "SUM(COALESCE(json_extract(data_json, '$.estimated_input_tokens'), 0)) AS est_in, "
                "SUM(COALESCE(json_extract(data_json, '$.estimated_output_tokens'), 0)) AS est_out "
                "FROM execution_events WHERE julianday(created_at) >= julianday(?) "
                "AND json_extract(data_json, '$.token_source') IS NOT NULL GROUP BY src, hit", (since,)).fetchall()
        out: dict[str, Any] = {k: {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
                               for k in ("actual", "estimated", "unavailable", "cache_hit")}
        for r in rows:
            key = "cache_hit" if r["hit"] else (r["src"] if r["src"] in out else "unavailable")
            d = out[key]
            d["calls"] += int(r["calls"] or 0)
            if key == "estimated":
                d["input_tokens"] += int(r["est_in"] or 0) or int(r["in_tok"] or 0)
                d["output_tokens"] += int(r["est_out"] or 0) or int(r["out_tok"] or 0)
            else:
                d["input_tokens"] += int(r["in_tok"] or 0)
                d["output_tokens"] += int(r["out_tok"] or 0)
            d["cost_usd"] = round(d["cost_usd"] + float(r["cost"] or 0), 6)
        out["days"] = days
        return out

    # ------------------------------------------------------------ v0.61: 일일 비용 차단기
    def today_cost_usd(self, billed_to: Optional[str] = "team", agent_id: Optional[str] = None) -> float:
        """이 PC 시각 기준 오늘 0시부터 지금까지 누적 API 비용(USD).
        v0.8: 기본은 팀 공용 키로 낸 비용만 (팀원 개인 키 BYOK 비용은 본인 부담이라 팀 한도에서 뺀다).
        billed_to=None 이면 전체, 이메일이면 그 팀원 개인 키 비용."""
        local_midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        since = local_midnight.astimezone(timezone.utc).isoformat()
        sql = "SELECT COALESCE(SUM(cost_usd), 0) FROM execution_events WHERE julianday(created_at) >= julianday(?)"
        args: list[Any] = [since]
        if billed_to is not None:
            sql += " AND billed_to = ?"
            args.append(billed_to)
        if agent_id is not None:  # Engine 2.12.0: 즉답 경로(agent_id=quick_ask)만 따로 집계
            sql += " AND agent_id = ?"
            args.append(agent_id)
        with self._lock:
            row = self._conn.execute(sql, args).fetchone()
        return round(float(row[0] or 0.0), 6)

    def cost_by_payer(self, days: int = 30) -> list[dict[str, Any]]:
        """v0.8: 누가 냈는지 (team / 팀원 이메일) 별 비용."""
        since = (_now() - timedelta(days=days)).isoformat()
        with self._lock:
            rows = self._conn.execute(
                "SELECT billed_to, SUM(cost_usd) AS cost_usd, SUM(input_tokens + output_tokens) AS tokens, "
                "COUNT(*) AS calls FROM execution_events WHERE julianday(created_at) >= julianday(?) "
                "AND (input_tokens > 0 OR output_tokens > 0) GROUP BY billed_to ORDER BY cost_usd DESC",
                (since,)).fetchall()
        return [{"billed_to": r["billed_to"] or "team", "cost_usd": round(r["cost_usd"] or 0, 6),
                 "tokens": r["tokens"] or 0, "calls": r["calls"]} for r in rows]

    def agent_activity(self, hours: int = 24, include_test: bool = False) -> dict[str, Any]:
        """v0.8 에이전트 가동 텔레메트리: 에이전트별 최근 N시간 1시간 단위 가동 블록 + 마지막 상태."""
        now = _now()
        since = (now - timedelta(hours=hours)).isoformat()
        sql = ("SELECT agent_id, status, created_at, run_id, project_id, message FROM execution_events "
               "WHERE julianday(created_at) >= julianday(?)")
        if not include_test:
            sql += " AND is_test = 0"
        with self._lock:
            rows = self._conn.execute(sql + " ORDER BY id", (since,)).fetchall()
        agents: dict[str, dict[str, Any]] = {}
        for r in rows:
            a = agents.setdefault(r["agent_id"], {"agent_id": r["agent_id"], "hours": [0] * hours, "errors": [0] * hours,
                                                  "last_status": "", "last_at": "", "last_message": "",
                                                  "last_run_id": "", "last_project_id": "", "started_at": ""})
            try:
                dt = datetime.fromisoformat(r["created_at"])
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            idx = hours - 1 - int((now - dt).total_seconds() // 3600)
            if 0 <= idx < hours:
                a["hours"][idx] += 1
                if r["status"] in ("failed", "escalated"):
                    a["errors"][idx] += 1
            if r["status"] in ("running", "reviewing") and a["last_status"] not in ("running", "reviewing"):
                a["started_at"] = r["created_at"]
            a.update(last_status=r["status"], last_at=r["created_at"], last_message=(r["message"] or "")[:160],
                     last_run_id=r["run_id"], last_project_id=r["project_id"])
        return {"hours": hours, "generated_at": now.isoformat(), "agents": list(agents.values())}

    # ------------------------------------------------------------ 학습 규칙 (v0.62: proposed/approved/archived + 근거 누적)
    @retry_locked
    def add_rule(self, domain: str, rule_text: str, source_project_id: str = "",
                 status: str = "proposed", source_run_id: str = "", evidence_count: int = 1) -> dict[str, Any]:
        """규칙을 그대로 새로 등록한다 (중복 검사 없음). 학습 루프는 propose_rule() 을 쓴다."""
        text = (rule_text or "").strip()
        if not text:
            raise ValueError("rule_text 가 비어 있습니다.")
        domain = domain if domain in RULE_DOMAINS else "general"
        status = normalize_rule_status(status) or "proposed"
        status = status if status in RULE_STATUSES else "proposed"
        rule = {"rule_id": f"rule_{uuid.uuid4().hex[:10]}", "domain": domain, "rule_text": text[:1000],
                "source_project_id": source_project_id or "", "status": status, "created_at": _now_iso(),
                "evidence_count": max(1, int(evidence_count)), "source_run_id": source_run_id or ""}
        with self._lock, self._conn, tracking(self._conn, RULE.at(rule["rule_id"])):
            self._conn.execute(
                "INSERT INTO learned_rules(rule_id, domain, rule_text, source_project_id, status, created_at, "
                "evidence_count, source_run_id) VALUES (:rule_id, :domain, :rule_text, :source_project_id, :status, "
                ":created_at, :evidence_count, :source_run_id)", rule)
        return rule

    def find_similar_rule(self, domain: str, rule_text: str,
                          threshold: float = RULE_SIMILARITY) -> Optional[dict[str, Any]]:
        """같은 domain 에서 비슷한 규칙(보관된 것 제외)을 찾는다."""
        best: Optional[dict[str, Any]] = None
        best_score = 0.0
        for r in self.list_rules(domain=domain):
            if r["status"] == "archived":
                continue
            score = rule_similarity(rule_text, r["rule_text"])
            if score >= threshold and score > best_score:
                best, best_score = r, score
        return best

    @retry_locked
    def propose_rule(self, domain: str, rule_text: str, source_project_id: str = "",
                     source_run_id: str = "") -> dict[str, Any]:
        """v0.62 학습 루프: 비슷한 규칙이 있으면 evidence_count += 1, 없으면 status=proposed 로 새로 등록.
        반환 dict 의 created 가 False 면 기존 규칙에 근거가 누적된 것."""
        text = (rule_text or "").strip()
        if not text:
            raise ValueError("rule_text 가 비어 있습니다.")
        domain = domain if domain in RULE_DOMAINS else "general"
        same = self.find_similar_rule(domain, text)
        if same is not None:
            with self._lock, self._conn:
                self._conn.execute("UPDATE learned_rules SET evidence_count = evidence_count + 1 WHERE rule_id = ?",
                                   (same["rule_id"],))
                row = self._conn.execute("SELECT * FROM learned_rules WHERE rule_id = ?", (same["rule_id"],)).fetchone()
            return {**dict(row), "created": False}
        return {**self.add_rule(domain, text, source_project_id, "proposed", source_run_id), "created": True}

    def list_rules(self, status: Optional[str] = None, domain: Optional[str] = None) -> list[dict[str, Any]]:
        """status / domain 으로 거른 규칙 목록. 근거가 많은 순(evidence_count DESC) → 최신 순."""
        sql = "SELECT * FROM learned_rules WHERE 1=1"
        args: list[Any] = []
        status = normalize_rule_status(status)
        if status:
            sql += " AND status = ?"
            args.append(status)
        if domain:
            sql += " AND domain = ?"
            args.append(domain)
        sql += " ORDER BY evidence_count DESC, created_at DESC"
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, args).fetchall()]

    @retry_locked
    def update_rule(self, rule_id: str, *, domain: Optional[str] = None,
                    rule_text: Optional[str] = None) -> Optional[dict[str, Any]]:
        """v0.85: 설계·검토 기준 수정 (팀장)."""
        sets: dict[str, Any] = {}
        if domain is not None:
            if domain not in RULE_DOMAINS:
                raise ValueError(f"domain 은 {RULE_DOMAINS} 중 하나여야 합니다.")
            sets["domain"] = domain
        if rule_text is not None:
            if not rule_text.strip():
                raise ValueError("기준 내용이 비어 있습니다.")
            sets["rule_text"] = rule_text.strip()
        with self._lock, self._conn, tracking(self._conn, RULE.at(rule_id)):
            if sets:
                cur = self._conn.execute(f"UPDATE learned_rules SET {', '.join(k + ' = ?' for k in sets)} WHERE rule_id = ?",
                                         (*sets.values(), rule_id))
                if cur.rowcount == 0:
                    return None
            row = self._conn.execute("SELECT * FROM learned_rules WHERE rule_id = ?", (rule_id,)).fetchone()
        return dict(row) if row else None

    @retry_locked
    def delete_rule(self, rule_id: str) -> bool:
        with self._lock, self._conn, tracking(self._conn, RULE.at(rule_id)):
            return self._conn.execute("DELETE FROM learned_rules WHERE rule_id = ?", (rule_id,)).rowcount > 0

    @retry_locked
    def set_rule_status(self, rule_id: str, status: str) -> Optional[dict[str, Any]]:
        status = normalize_rule_status(status) or ""
        if status not in RULE_STATUSES:
            raise ValueError(f"status 는 {RULE_STATUSES} 중 하나여야 합니다.")
        with self._lock, self._conn, tracking(self._conn, RULE.at(rule_id)):
            cur = self._conn.execute("UPDATE learned_rules SET status = ? WHERE rule_id = ?", (status, rule_id))
            if cur.rowcount == 0:
                return None
            row = self._conn.execute("SELECT * FROM learned_rules WHERE rule_id = ?", (rule_id,)).fetchone()
        return dict(row)

    def approved_rules(self, domains: Optional[list[str]] = None,
                       limit: int = RULE_PROMPT_LIMIT) -> list[dict[str, Any]]:
        """승인된 규칙을 근거 많은 순으로 최대 limit 건. domains 를 주면 그 직군 + general 만."""
        rules = self.list_rules("approved")
        if domains is not None:
            allowed = set(domains) | {"general"}
            rules = [r for r in rules if r["domain"] in allowed]
        return rules[:limit]

    def rules_prompt(self, domains: Optional[list[str]] = None, limit: int = RULE_PROMPT_LIMIT) -> str:
        """시스템 프롬프트에 덧붙일 [팀 누적 경험 규칙] 블록. 없으면 빈 문자열."""
        rules = self.approved_rules(domains, limit)
        if not rules:
            return ""
        lines = [f"- [{r['domain']}] {r['rule_text']}" + (f" (근거 {r['evidence_count']}회)"
                                                         if int(r.get("evidence_count") or 1) > 1 else "")
                 for r in rules]
        return ("\n\n[팀 누적 경험 규칙]\n<team_learned_rules>\n팀장이 승인한 팀 경험 규칙이다. 반드시 지켜라.\n"
                + "\n".join(lines) + "\n</team_learned_rules>")


AGENT_RULE_DOMAINS: dict[str, list[str]] = {
    "hw_eng": ["general", "regulatory", "hw"],
    "fw_eng": ["general", "regulatory", "fw"],
    "me_eng": ["general", "regulatory", "me"],
}


def domains_for_agent(agent_id: str) -> list[str]:
    return AGENT_RULE_DOMAINS.get(agent_id, ["general", "regulatory"])
