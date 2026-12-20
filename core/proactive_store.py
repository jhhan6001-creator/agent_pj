"""Platform 4.2.0 · 능동형 코파일럿 Layer 1 저장소 (행동 메타데이터 · 전이 행렬 · 상시 지시 · 추론 캐시).

- `data/blackboard.db` 에 4개 표를 둔다. 행동 로그와 캐시에는 화면 · 과제 · 항목 ID 와 체류 ms · 횟수만 남긴다.
  프롬프트 원문 · 첨부 본문 · 화면 텍스트는 저장하지 않는다 (상시 지시는 사용자가 직접 등록한 문장만 보관).
- 최근 30분 화면 흐름은 사용자별 인메모리 링버퍼(`deque(maxlen=120)`)로 먼저 읽고, 서버 재시작 직후에는 DB 로 폴백한다.
- 노출 · 무응답 카운터는 메모리에만 둔다 (재시작 시 초기화 = 보수적으로 다시 시작).
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .db_utils import connect as db_connect, retry_locked

ROUTES = frozenset({"home", "projects", "urgent", "calendar", "research", "improve", "models", "more", "office",
                    "settings", "project"})
TABS = frozenset({"", "main", "brief", "plan", "spec", "files", "flow", "docs", "rules", "reference"})
ENTITY_TYPES = frozenset({"", "file", "stage", "bottleneck", "urgent", "project", "evidence", "collab", "meeting"})
EVENT_KINDS = frozenset({"dwell", "nav", "click", "action", "idle"})
MAX_EVENTS_PER_CALL = 20
MAX_DWELL_MS = 3_600_000
RING_SIZE = 120
DIRECTIVE_CAP = 15
DIRECTIVE_MAX_CHARS = 200
_ID = re.compile(r"^[A-Za-z0-9_.:\-]{1,120}$")
_STATE = re.compile(r"^[a-z]{2,16}:[a-z]{2,16}$")
_ACTION = re.compile(r"^[a-z][a-z0-9_]{1,59}$")

# 키워드 추출: 조사 · 지시 어미 · 범용 낱말을 걷어 낸 2글자 이상 명사형 토큰
_PARTICLES = ("에서는", "으로는", "에서", "으로", "에게", "께서", "이랑", "까지", "부터", "보다", "처럼", "하고",
              "은", "는", "이", "가", "을", "를", "에", "의", "로", "도", "만", "와", "과", "랑", "께")
_STOP = frozenset({
    "앞으로", "항상", "늘", "계속", "매번", "언제나", "알려줘", "알려", "알려주세요", "챙겨줘", "챙겨", "챙겨주세요",
    "우선", "먼저", "관련", "관련된", "건", "것", "거", "좀", "꼭", "바로", "있으면", "생기면", "올라오면", "나오면",
    "들어오면", "오면", "되면", "해줘", "해주세요", "주세요", "줘", "보여줘", "확인", "확인해줘", "체크", "부탁",
    "부탁해", "내", "나", "제", "저", "우리", "팀", "the", "and", "for", "please", "always",
})


TRANSITION_HALF_LIFE_S = 30 * 86400.0   # Engine 4.2.0 · Markov 전이 반감기 30일
FEEDBACK_HALF_LIFE_DAYS = 21.0           # Engine 4.2.0 · 실행/무시 반응 반감기 21일


def _decay(age_s: float, half_life_s: float) -> float:
    """2^(−age/반감기). 미래 시각(시계 오차)은 감쇠 없이 1.0."""
    if half_life_s <= 0:
        return 1.0
    return 0.5 ** (max(0.0, float(age_s)) / half_life_s)


def _iso_ts(v: Any, default: float) -> float:
    """ISO 8601 문자열 → epoch 초. 읽을 수 없으면 default (= 감쇠 없음)."""
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except (TypeError, ValueError):
        return default


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean_id(v: Any) -> str:
    s = str(v or "").strip()
    return s if _ID.match(s) else ""


def extract_keywords(text: str, limit: int = 8) -> list[str]:
    """한글 · 영문 · 숫자 토큰을 뽑아 조사와 지시 어미를 떼고, 2글자 이상만 순서대로 남긴다 (토큰 0원)."""
    out: list[str] = []
    for tok in re.findall(r"[0-9A-Za-z가-힣][0-9A-Za-z가-힣._\-]*", text or ""):
        t = tok.strip("._-").lower()
        if re.fullmatch(r"[가-힣]+", t):
            for p in _PARTICLES:
                if len(t) > len(p) + 1 and t.endswith(p):
                    t = t[: -len(p)]
                    break
        if len(t) < 2 or t in _STOP or t in out:
            continue
        out.append(t)
        if len(out) >= limit:
            break
    return out


class ProactiveStore:
    """능동형 코파일럿 Layer 1 저장소. 모든 조회 · 변경은 호출자가 넘긴 본인 email 로 한정한다."""

    def __init__(self, engine: Any):
        self.engine = engine
        self.db_path = Path(engine.settings.db_path)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        self._conn.executescript(Path(__file__).with_name("copilot_schema.sql").read_text(encoding="utf8"))
        self._ring: dict[str, deque] = defaultdict(lambda: deque(maxlen=RING_SIZE))
        self._key_seen: dict[str, dict[str, tuple[int, float]]] = defaultdict(dict)  # email → key → (연속 노출, 마지막 시각)
        self._ignores: dict[str, int] = defaultdict(int)  # email → 연속 무응답 L3 제안 수
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS user_behavior_events (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    route TEXT NOT NULL DEFAULT 'home',
                    project_id TEXT NOT NULL DEFAULT '',
                    tab TEXT NOT NULL DEFAULT '',
                    entity_type TEXT NOT NULL DEFAULT '',
                    entity_id TEXT NOT NULL DEFAULT '',
                    event_kind TEXT NOT NULL DEFAULT 'dwell',
                    dwell_ms INTEGER NOT NULL DEFAULT 0,
                    interactions INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_ube_email_time ON user_behavior_events(email, created_at DESC);

                CREATE TABLE IF NOT EXISTS user_transition_matrix (
                    email TEXT NOT NULL,
                    from_state TEXT NOT NULL,
                    to_action TEXT NOT NULL,
                    count INTEGER NOT NULL DEFAULT 1,
                    last_at TEXT NOT NULL,
                    PRIMARY KEY (email, from_state, to_action)
                );

                CREATE TABLE IF NOT EXISTS user_watch_directives (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    raw_text TEXT NOT NULL,
                    scope_route TEXT NOT NULL DEFAULT '',
                    scope_project_id TEXT NOT NULL DEFAULT '',
                    keywords_json TEXT NOT NULL DEFAULT '[]',
                    priority INTEGER NOT NULL DEFAULT 1,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_uwd_email_active ON user_watch_directives(email, active, updated_at DESC);

                CREATE TABLE IF NOT EXISTS proactive_inference_cache (
                    email TEXT NOT NULL,
                    state_hash TEXT NOT NULL,
                    ranked_json TEXT NOT NULL,
                    llm_result_json TEXT NOT NULL DEFAULT '',
                    provider TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    PRIMARY KEY (email, state_hash)
                );
            """)
            # 계정 삭제 시 본인 행동 기록 · 지시 · 캐시 정리 (users 표가 있는 운영 DB 에서만)
            has_users = self._conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
            if has_users:
                self._conn.execute("""
                    CREATE TRIGGER IF NOT EXISTS forget_proactive_user AFTER DELETE ON users BEGIN
                        DELETE FROM user_behavior_events WHERE email = lower(OLD.email);
                        DELETE FROM user_transition_matrix WHERE email = lower(OLD.email);
                        DELETE FROM user_watch_directives WHERE email = lower(OLD.email);
                        DELETE FROM proactive_inference_cache WHERE email = lower(OLD.email);
                    END
                """)

    # ------------------------------------------------------------ 공통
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
        with self._lock, self._conn:
            return self._conn.execute(sql, tuple(args)).rowcount

    @retry_locked
    def _many(self, sql: str, rows: list[tuple]) -> None:
        with self._lock, self._conn:
            self._conn.executemany(sql, rows)

    @staticmethod
    def _em(email: str) -> str:
        return (email or "").strip().lower()

    # ------------------------------------------------------------ 행동 이벤트
    @staticmethod
    def clean_event(raw: Any) -> Optional[dict[str, Any]]:
        """화이트리스트 · 길이 · 범위 검증. 맞지 않는 값은 버리거나 기본값으로 바꾼다 (본문 필드는 받지 않는다)."""
        if not isinstance(raw, dict):
            return None
        route = str(raw.get("route") or "home").strip().lower()
        if route not in ROUTES:
            return None
        kind = str(raw.get("event_kind") or "dwell").strip().lower()
        if kind not in EVENT_KINDS:
            return None
        tab = str(raw.get("tab") or "").strip().lower()
        etype = str(raw.get("entity_type") or "").strip().lower()
        try:
            dwell = int(float(raw.get("dwell_ms") or 0))
        except (TypeError, ValueError):
            dwell = 0
        try:
            inter = int(float(raw.get("interactions") or 0))
        except (TypeError, ValueError):
            inter = 0
        return {
            "route": route,
            "project_id": _clean_id(raw.get("project_id")),
            "tab": tab if tab in TABS else "",
            "entity_type": etype if etype in ENTITY_TYPES else "",
            "entity_id": _clean_id(raw.get("entity_id")) if etype in ENTITY_TYPES and etype else "",
            "event_kind": kind,
            "dwell_ms": max(0, min(MAX_DWELL_MS, dwell)),
            "interactions": max(0, min(10_000, inter)),
        }

    def record_events(self, email: str, events: Iterable[Any]) -> list[dict[str, Any]]:
        em = self._em(email)
        if not em:
            return []
        clean = [e for e in (self.clean_event(x) for x in list(events or [])[:MAX_EVENTS_PER_CALL]) if e]
        if not clean:
            return []
        stamp = now_iso()
        ts = time.time()
        self._many(
            "INSERT INTO user_behavior_events(id, email, route, project_id, tab, entity_type, entity_id, event_kind, "
            "dwell_ms, interactions, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [(f"ube_{uuid.uuid4().hex[:14]}", em, e["route"], e["project_id"], e["tab"], e["entity_type"], e["entity_id"],
              e["event_kind"], e["dwell_ms"], e["interactions"], stamp) for e in clean])
        with self._lock:
            ring = self._ring[em]
            for e in clean:
                ring.append({**e, "ts": ts})
        return clean

    @retry_locked
    def prune_old(self, days: int = 14) -> dict[str, int]:
        cut = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        with self._lock, self._conn:
            ev = self._conn.execute("DELETE FROM user_behavior_events WHERE created_at < ?", (cut,)).rowcount
            ca = self._conn.execute("DELETE FROM proactive_inference_cache WHERE expires_at < ?", (time.time(),)).rowcount
        return {"events": ev, "cache": ca}

    def recent_session_snapshot(self, email: str, window_minutes: int = 30) -> dict[str, Any]:
        """현재 화면(가장 최근 이벤트의 route · project_id · tab · 항목)과 같은 화면에 연달아 머문 누적 ms, 최근 방문 이력."""
        em = self._em(email)
        now = time.time()
        since = now - window_minutes * 60
        with self._lock:
            evs = [dict(e) for e in self._ring.get(em, ()) if e["ts"] >= since]
        if not evs and em:
            cut = (datetime.now(timezone.utc) - timedelta(minutes=window_minutes)).isoformat()
            for r in reversed(self._rows(
                    "SELECT route, project_id, tab, entity_type, entity_id, event_kind, dwell_ms, interactions, created_at "
                    "FROM user_behavior_events WHERE email=? AND created_at >= ? ORDER BY created_at DESC LIMIT ?",
                    (em, cut, RING_SIZE))):
                try:
                    r["ts"] = datetime.fromisoformat(r.pop("created_at")).timestamp()
                except ValueError:
                    continue
                evs.append(r)
        active = [e for e in evs if e["event_kind"] != "idle"]
        cur = {"route": "home", "project_id": "", "tab": "", "entity_type": "", "entity_id": "", "dwell_ms": 0}
        if active:
            last = active[-1]
            view = (last["route"], last["project_id"], last["tab"])
            dwell = 0
            entity = ("", "")
            for e in reversed(active):
                if (e["route"], e["project_id"], e["tab"]) != view:
                    break
                dwell += int(e["dwell_ms"])
                if not entity[1] and e.get("entity_id"):
                    entity = (e["entity_type"], e["entity_id"])
            cur = {"route": view[0], "project_id": view[1], "tab": view[2], "entity_type": entity[0],
                   "entity_id": entity[1], "dwell_ms": min(dwell, MAX_DWELL_MS),
                   "recent_interaction": any(e.get("interactions", 0) for e in active if now-e["ts"] <= 60)}
        history = [{"route": e["route"], "project_id": e["project_id"], "tab": e["tab"], "ts": e["ts"]} for e in active]
        return {"current": cur, "history": history, "count": len(evs)}

    # ------------------------------------------------------------ Markov 전이
    def record_transition(self, email: str, from_state: str, to_action: str) -> bool:
        """전이 1회 기록. Engine 4.2.0 부터 지수 감쇠 누적: count = 이전 count × 2^(−Δ/반감기) + 1 (반감기 30일).

        오래된 습관이 최근 습관을 영원히 누르지 않도록 하는 sliding-window 류 비정상(non-stationary) 대응이다.
        count 열은 실수 값을 그대로 보관한다 (SQLite 형 친화성상 INTEGER 열에도 REAL 이 저장된다).
        """
        em = self._em(email)
        fs = (from_state or "").strip().lower()
        ta = (to_action or "").strip().lower()
        if not em or not _STATE.match(fs) or not _ACTION.match(ta):
            return False
        route, tab = fs.split(":", 1)
        if route not in ROUTES or (tab not in TABS and tab != "main"):
            return False
        now_s = time.time()
        with self._lock:
            row = self._one("SELECT count, last_at FROM user_transition_matrix WHERE email=? AND from_state=? AND to_action=?",
                            (em, fs, ta))
            prev = 0.0
            if row:
                prev = float(row["count"] or 0) * _decay(now_s - _iso_ts(row["last_at"], now_s), TRANSITION_HALF_LIFE_S)
            self._exec(
                "INSERT INTO user_transition_matrix(email, from_state, to_action, count, last_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(email, from_state, to_action) DO UPDATE SET count = excluded.count, last_at = excluded.last_at",
                (em, fs, ta, round(prev + 1.0, 6), now_iso()))
        return True

    def transition_probs(self, email: str, from_state: str, candidate_types: Iterable[str],
                         alpha: float = 0.5) -> dict[str, float]:
        """P(type | from_state) = (c + α) / (Σc + α·K) — c 는 지금 시각까지 감쇠한 전이 수, 후보 유형 K개 위 Laplace 평활."""
        types = list(dict.fromkeys(t for t in candidate_types if t))
        if not types:
            return {}
        rows = self._rows("SELECT to_action, count, last_at FROM user_transition_matrix WHERE email=? AND from_state=?",
                          (self._em(email), (from_state or "").lower()))
        now_s = time.time()
        counts = {r["to_action"]: float(r["count"] or 0) * _decay(now_s - _iso_ts(r["last_at"], now_s), TRANSITION_HALF_LIFE_S)
                  for r in rows}
        total = sum(counts.get(t, 0.0) for t in types)
        denom = total + alpha * len(types)
        return {t: (counts.get(t, 0.0) + alpha) / denom for t in types}

    def feedback_counts(self, email: str) -> dict[str, dict[str, int]]:
        """suggestion_feedback(업무 성향 메모리) 의 본인 유형별 실행 · 무시 횟수 (90일, 감쇠 없음 · 호환용)."""
        out: dict[str, dict[str, int]] = {}
        for t, v in self._feedback_rows(email).items():
            out[t] = {"executed": len(v["executed"]), "dismissed": len(v["dismissed"])}
        return out

    def feedback_stats(self, email: str, half_life_days: float = FEEDBACK_HALF_LIFE_DAYS) -> dict[str, dict[str, float]]:
        """유형별 감쇠 가중 실행 · 무시 수 (90일 창, 반감기 21일). 최근 반응일수록 Beta 사후분포에 크게 반영된다."""
        now_s = time.time()
        hl = max(1.0, float(half_life_days)) * 86400.0
        out: dict[str, dict[str, float]] = {}
        for t, v in self._feedback_rows(email).items():
            out[t] = {k: sum(_decay(now_s - ts, hl) for ts in v[k]) for k in ("executed", "dismissed")}
        return out

    def _feedback_rows(self, email: str) -> dict[str, dict[str, list[float]]]:
        cut = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
        try:
            rows = self._rows(
                "SELECT suggestion_type, outcome, created_at FROM suggestion_feedback "
                "WHERE lower(user_email)=? AND created_at >= ? AND outcome IN ('executed','dismissed')",
                (self._em(email), cut))
        except Exception:  # noqa: BLE001 - 표가 아직 없으면 빈 기록
            return {}
        now_s = time.time()
        out: dict[str, dict[str, list[float]]] = defaultdict(lambda: {"executed": [], "dismissed": []})
        for r in rows:
            out[r["suggestion_type"]][r["outcome"]].append(_iso_ts(r["created_at"], now_s))
        return dict(out)

    # ------------------------------------------------------------ 상시 지시
    @staticmethod
    def _directive_out(r: dict[str, Any]) -> dict[str, Any]:
        try:
            kws = json.loads(r.get("keywords_json") or "[]")
        except ValueError:
            kws = []
        return {"id": r["id"], "raw_text": r["raw_text"], "scope_route": r["scope_route"],
                "scope_project_id": r["scope_project_id"], "keywords": kws if isinstance(kws, list) else [],
                "priority": int(r["priority"]), "active": bool(r["active"]),
                "created_at": r["created_at"], "updated_at": r["updated_at"]}

    def list_directives(self, email: str, active_only: bool = True) -> list[dict[str, Any]]:
        sql = "SELECT * FROM user_watch_directives WHERE email=?" + (" AND active=1" if active_only else "")
        return [self._directive_out(r) for r in self._rows(sql + " ORDER BY priority DESC, updated_at DESC", (self._em(email),))]

    def add_directive(self, email: str, raw_text: str, scope_route: str = "", scope_project_id: str = "",
                      priority: int = 1) -> dict[str, Any]:
        em = self._em(email)
        text = re.sub(r"\s+", " ", str(raw_text or "")).strip()[:DIRECTIVE_MAX_CHARS]
        if not em or len(text) < 2 or any(not c.isprintable() for c in text):
            raise ValueError("지시 문장을 2자 이상 일반 텍스트로 입력하세요.")
        route = (scope_route or "").strip().lower()
        if route and route not in ROUTES:
            route = ""
        pid = _clean_id(scope_project_id)
        prio = 2 if int(priority or 1) >= 2 else 1
        with self._lock:
            same = self._one("SELECT * FROM user_watch_directives WHERE email=? AND raw_text=? AND scope_project_id=?",
                             (em, text, pid))
            if same:
                self._exec("UPDATE user_watch_directives SET active=1, priority=MAX(priority, ?), updated_at=? WHERE id=?",
                           (prio, now_iso(), same["id"]))
                return self._directive_out(self._one("SELECT * FROM user_watch_directives WHERE id=?", (same["id"],)))
            n = self._one("SELECT COUNT(*) AS n FROM user_watch_directives WHERE email=? AND active=1", (em,))["n"]
            if n >= DIRECTIVE_CAP:
                raise ValueError(f"상시 지시는 {DIRECTIVE_CAP}건까지 켜 둘 수 있습니다. 쓰지 않는 지시를 끄거나 지우세요.")
            did = f"uwd_{uuid.uuid4().hex[:12]}"
            stamp = now_iso()
            self._exec(
                "INSERT INTO user_watch_directives(id, email, raw_text, scope_route, scope_project_id, keywords_json, "
                "priority, active, created_at, updated_at) VALUES (?,?,?,?,?,?,?,1,?,?)",
                (did, em, text, route, pid, json.dumps(extract_keywords(text), ensure_ascii=False), prio, stamp, stamp))
            return self._directive_out(self._one("SELECT * FROM user_watch_directives WHERE id=?", (did,)))

    def toggle_directive(self, email: str, directive_id: str, active: bool) -> Optional[dict[str, Any]]:
        em = self._em(email)
        with self._lock:
            row = self._one("SELECT * FROM user_watch_directives WHERE id=? AND email=?", (directive_id, em))
            if not row:
                return None
            if active and not row["active"]:
                n = self._one("SELECT COUNT(*) AS n FROM user_watch_directives WHERE email=? AND active=1", (em,))["n"]
                if n >= DIRECTIVE_CAP:
                    raise ValueError(f"상시 지시는 {DIRECTIVE_CAP}건까지 켜 둘 수 있습니다.")
            self._exec("UPDATE user_watch_directives SET active=?, updated_at=? WHERE id=? AND email=?",
                       (1 if active else 0, now_iso(), directive_id, em))
            return self._directive_out(self._one("SELECT * FROM user_watch_directives WHERE id=?", (directive_id,)))

    def delete_directive(self, email: str, directive_id: str) -> bool:
        return self._exec("DELETE FROM user_watch_directives WHERE id=? AND email=?",
                          (directive_id, self._em(email))) > 0

    def clear_cache(self, email: str) -> int:
        """지시 변경 · 기억 삭제 때 파생 캐시를 지운다 (다음 판단은 새로 계산)."""
        return self._exec("DELETE FROM proactive_inference_cache WHERE email=?", (self._em(email),))

    def forget_user(self, email: str, *, include_directives: bool = True) -> dict[str, int]:
        """개인 기억 삭제 (4.5.0): 화면 행동 · 전이 · 추론 캐시와 (선택) 상시 지시. 다른 사용자 행은 건드리지 않는다."""
        em = self._em(email)
        from .copilot_learning import forget
        forget(self,em)
        out = {"behavior_events": self._exec("DELETE FROM user_behavior_events WHERE email=?", (em,)),
               "transitions": self._exec("DELETE FROM user_transition_matrix WHERE email=?", (em,)),
               "inference_cache": self._exec("DELETE FROM proactive_inference_cache WHERE email=?", (em,))}
        if include_directives:
            out["directives"] = self._exec("DELETE FROM user_watch_directives WHERE email=?", (em,))
        return out

    def directive_version(self, email: str) -> str:
        row = self._one("SELECT COUNT(*) AS n, COALESCE(MAX(updated_at), '') AS u FROM user_watch_directives "
                        "WHERE email=? AND active=1", (self._em(email),))
        return hashlib.sha1(f"{row['n']}|{row['u']}".encode()).hexdigest()[:8] if row else ""

    # ------------------------------------------------------------ 추론 캐시
    def get_cached(self, email: str, state_hash: str) -> Optional[dict[str, Any]]:
        row = self._one("SELECT * FROM proactive_inference_cache WHERE email=? AND state_hash=? AND expires_at > ?",
                        (self._em(email), state_hash, time.time()))
        return self._cache_out(row) if row else None

    @staticmethod
    def _cache_out(row: dict[str, Any]) -> dict[str, Any]:
        try:
            ranked = json.loads(row["ranked_json"] or "{}")
        except ValueError:
            ranked = {}
        try:
            llm = json.loads(row["llm_result_json"] or "null")
        except ValueError:
            llm = None
        return {"state_hash": row["state_hash"], "ranked": ranked if isinstance(ranked, dict) else {},
                "llm_result": llm if isinstance(llm, dict) else None, "provider": row["provider"],
                "model": row["model"], "created_at": row["created_at"], "expires_at": row["expires_at"]}

    def put_cached(self, email: str, state_hash: str, ranked: dict[str, Any], llm_result: Optional[dict[str, Any]],
                   provider: str = "", model: str = "", ttl_s: int = 600) -> None:
        now = time.time()
        self._exec(
            "INSERT OR REPLACE INTO proactive_inference_cache(email, state_hash, ranked_json, llm_result_json, provider, "
            "model, created_at, expires_at) VALUES (?,?,?,?,?,?,?,?)",
            (self._em(email), state_hash, json.dumps(ranked, ensure_ascii=False),
             json.dumps(llm_result, ensure_ascii=False) if llm_result else "", provider[:20], model[:60], now, now + ttl_s))

    def latest_cached_for_view(self, email: str, route: str, project_id: str, max_age_s: int = 600) -> Optional[dict[str, Any]]:
        rows = self._rows(
            "SELECT * FROM proactive_inference_cache WHERE email=? AND expires_at > ? AND created_at >= ? "
            "AND llm_result_json != '' ORDER BY created_at DESC LIMIT 20",
            (self._em(email), time.time(), time.time() - max_age_s))
        for r in rows:
            out = self._cache_out(r)
            view = out["ranked"]
            if view.get("route") == route and view.get("project_id", "") == (project_id or "") and out["llm_result"]:
                return out
        return None

    # ------------------------------------------------------------ 노출 · 무응답 (메모리)
    def record_impression(self, email: str, suggestion_keys: Iterable[str], *, pushed: bool = False,
                          min_gap_s: float = 600.0) -> None:
        """키별 연속 노출 횟수 (같은 키는 10분에 한 번만 센다). pushed=True 는 L3 선제 제안 1회 = 무응답 후보 1회."""
        em = self._em(email)
        if not em:
            return
        now = time.time()
        with self._lock:
            seen = self._key_seen[em]
            for k in list(dict.fromkeys(suggestion_keys)):
                n, at = seen.get(k, (0, 0.0))
                if now - at >= min_gap_s:
                    seen[k] = (n + 1, now)
            if len(seen) > 400:
                for k, _v in sorted(seen.items(), key=lambda kv: kv[1][1])[:200]:
                    seen.pop(k, None)
            if pushed:
                self._ignores[em] += 1

    def impressions(self, email: str, key: str) -> int:
        with self._lock:
            return self._key_seen.get(self._em(email), {}).get(key, (0, 0.0))[0]

    def consecutive_ignores(self, email: str) -> int:
        with self._lock:
            return self._ignores.get(self._em(email), 0)

    def reset_on_feedback(self, email: str, key: str, outcome: str) -> None:
        """실행 → 무응답 카운터 0 · 그 키 노출 0. 무시 → 그 키 노출만 0 (72시간 제외는 업무 성향 메모리가 맡는다)."""
        em = self._em(email)
        with self._lock:
            self._key_seen.get(em, {}).pop(key, None)
            if outcome == "executed":
                self._ignores[em] = 0
