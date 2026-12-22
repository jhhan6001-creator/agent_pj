"""Engine 2.6.0 관리자 계정·접속 관제 · 로컬 DB/멀티모달 파이프라인 모니터링 · 저활용 영역 자동 진단 엔진.

1. 계정 허가제 & 실시간 접속·기기 영구 추적 (`AccessSessionStore`):
   - 한 번 허가(`is_active=1`)받은 팀원이 PC나 스마트폰으로 대시보드에 접속하면 재설정 없이 계속 접근하면서
     기기 유형(`desktop` | `mobile` | `tablet` | `local_host`), 마지막 접속 시각, 방문 경로, 누적 요청 수,
     온라인 여부(기본 10분 이내 활성)를 SQLite(`user_access_sessions`)에 영구 기록한다.
   - 관리자는 누가 언제 어떤 기기(PC/스마트폰/Connect 워커)로 접속 중인지, 승인 대기(`pending`) 인원이 누구인지,
     Slack 활동과 웹 대시보드 활동을 합쳐 한눈에 점검할 수 있다.
2. AX 파이프라인 · 로컬 DB · 멀티모달 자산 · 벤치마크 통합 관제 (`system_overview`):
   - 내 컴퓨터(서버) 저장소 상태: `blackboard.db` 용량·테이블별 레코드 수, `qdrant_local` 벡터 저장소 용량·문서/청크 수,
     `workspace/` 전체 용량 및 멀티모달 자산 분포(`PDF`, `PPTX`, `이미지 PNG/JPG`, `벡터 회로도 SVG`,
     `대화형 시뮬레이터 HTML`, `실험 셋팅 XLSX`, `Slack 기억 MD`, `공학 온톨로지 엔티티/관계`).
   - 벤치마크 점수 추이(`workspace/_benchmarks/`) + 파이프라인 단계별 성공률·초회 통과율·반려율·MCP 서버 상태 통합 제공.
3. 저활용 영역 자동 분석 & 업데이트/패치 권고 엔진 (`analyze_underutilization`):
   - 실제 텔레메트리·산출물·RAG 히트·접속 기록을 바탕으로 시스템에서 가장 활용이 안 되거나 병목이 생기는 사각지대를 자동 진단하고,
     우선순위(`HIGH` / `MEDIUM` / `LOW`)별 구체적 패치·업데이트 권고안을 생성한다.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from .benchmark_harness import list_benchmark_history
from .db_utils import connect as db_connect, retry_locked
from .versions import CONNECT, ENGINE, PLATFORM

log = logging.getLogger("rdax.monitor")

ONLINE_WINDOW_SECONDS = 600  # 최근 10분 이내 요청 = 현재 접속 중(online)
_TOUCH_THROTTLE_SECONDS = 20.0  # 동일 사용자·기기 DB 쓰기 부하 방지 (메모리는 즉시 갱신)

_MOBILE_UA = re.compile(r"(iphone|ipod|android.*mobile|windows phone|mobile)", re.I)
_TABLET_UA = re.compile(r"(ipad|tablet|android(?!.*mobile))", re.I)
PRESENCE_SECONDS = 150  # 화면은 30초마다 계정 상태를 다시 묻는다. 뒤로 간 탭의 느린 주기(1분)까지 접속 중으로 본다

_SESSION_SCHEMA = """
CREATE TABLE IF NOT EXISTS user_access_sessions (
    email           TEXT NOT NULL,
    device_kind     TEXT NOT NULL,
    user_agent      TEXT NOT NULL DEFAULT '',
    client_ip       TEXT NOT NULL DEFAULT '',
    first_seen_at   TEXT NOT NULL,
    last_seen_at    TEXT NOT NULL,
    last_path       TEXT NOT NULL DEFAULT '',
    hit_count       INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (email, device_kind)
);
CREATE INDEX IF NOT EXISTS idx_user_access_last_seen ON user_access_sessions(last_seen_at DESC);
"""


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now_utc().replace(microsecond=0).isoformat()


def _parse_iso(val: str) -> Optional[datetime]:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(val)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def detect_device_kind(user_agent: str, *, local_direct: bool = False) -> str:
    ua = (user_agent or "").strip()
    if _MOBILE_UA.search(ua):
        return "mobile"
    if _TABLET_UA.search(ua):
        return "tablet"
    if local_direct and not ua:
        return "local_host"
    return "desktop"


def _dir_stats(root: Path) -> dict[str, int]:
    """폴더 내 총 바이트 크기와 파일 개수 집계 (없으면 0)."""
    if not root.exists():
        return {"bytes": 0, "files": 0}
    if root.is_file():
        try:
            return {"bytes": root.stat().st_size, "files": 1}
        except OSError:
            return {"bytes": 0, "files": 0}
    total_bytes = 0
    total_files = 0
    for p in root.rglob("*"):
        try:
            if p.is_file():
                total_files += 1
                total_bytes += p.stat().st_size
        except OSError:
            continue
    return {"bytes": total_bytes, "files": total_files}


class SystemMonitor:
    """계정 접속 관제 + 로컬 DB/멀티모달 파이프라인 모니터링 + 저활용 영역 진단기."""

    def __init__(self, engine: Any):
        self.engine = engine
        self.db_path = Path(engine.settings.db_path)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        with self._lock, self._conn:
            self._conn.executescript(_SESSION_SCHEMA)
        # 메모리 실시간 캐시: {(email, device_kind): {"last_mono": float, "last_iso": str, "path": str, "ip": str, "ua": str, "pending_hits": int}}
        self._live: dict[tuple[str, str], dict[str, Any]] = {}
        self._viewing: dict[str, tuple[str, float]] = {}  # 이메일 → 보고 있는 과제 (Platform 4.28.0, 메모리에만)

    def close(self) -> None:
        self._conn.close()

    # =====================================================================
    # 1. 실시간 대시보드 접속 · 기기(PC/모바일) 추적 및 계정 허가 현황
    # =====================================================================
    def record_access(
        self,
        *,
        email: str,
        path: str = "",
        user_agent: str = "",
        client_ip: str = "",
        local_direct: bool = False,
        force_flush: bool = False,
    ) -> None:
        clean_email = (email or "").strip().lower()
        if not clean_email:
            return
        device = detect_device_kind(user_agent, local_direct=local_direct)
        now_m = time.monotonic()
        stamp = _now_iso()
        key = (clean_email, device)

        should_flush = force_flush
        with self._lock:
            cur = self._live.get(key)
            if cur is None:
                self._live[key] = {
                    "last_mono": now_m,
                    "last_iso": stamp,
                    "path": (path or "")[:160],
                    "ip": (client_ip or "")[:64],
                    "ua": (user_agent or "")[:200],
                    "pending_hits": 1,
                }
                should_flush = True
            else:
                cur["last_iso"] = stamp
                cur["path"] = (path or cur["path"])[:160]
                cur["ip"] = (client_ip or cur["ip"])[:64]
                cur["ua"] = (user_agent or cur["ua"])[:200]
                cur["pending_hits"] += 1
                if now_m - cur["last_mono"] >= _TOUCH_THROTTLE_SECONDS:
                    cur["last_mono"] = now_m
                    should_flush = True

        if should_flush:
            self._flush_key(key)

    @retry_locked
    def _flush_key(self, key: tuple[str, str]) -> None:
        with self._lock:
            snap = dict(self._live.get(key) or {})
            if not snap:
                return
            hits = max(1, int(snap.get("pending_hits", 1)))
            self._live[key]["pending_hits"] = 0
        email, device = key
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO user_access_sessions(email, device_kind, user_agent, client_ip, first_seen_at, last_seen_at, last_path, hit_count) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(email, device_kind) DO UPDATE SET "
                "user_agent=CASE WHEN excluded.user_agent != '' THEN excluded.user_agent ELSE user_access_sessions.user_agent END, "
                "client_ip=CASE WHEN excluded.client_ip != '' THEN excluded.client_ip ELSE user_access_sessions.client_ip END, "
                "last_seen_at=excluded.last_seen_at, "
                "last_path=CASE WHEN excluded.last_path != '' THEN excluded.last_path ELSE user_access_sessions.last_path END, "
                "hit_count=user_access_sessions.hit_count + excluded.hit_count",
                (email, device, snap["ua"], snap["ip"], snap["last_iso"], snap["last_iso"], snap["path"], hits),
            )

    def flush_all(self) -> None:
        with self._lock:
            keys = [k for k, v in self._live.items() if v.get("pending_hits", 0) > 0]
        for k in keys:
            self._flush_key(k)

    def set_viewing(self, email: str, project_id: str) -> None:
        """화면이 알려 준 「지금 보고 있는 과제」 (과제 밖이면 빈 값)."""
        with self._lock:
            self._viewing[email] = (project_id, time.monotonic())

    def present(self, *, window_s: int = PRESENCE_SECONDS) -> dict[str, dict[str, str]]:
        """Platform 4.28.0: 지금 대시보드를 켜 둔 사람 → 마지막 시각 · 보고 있는 과제. 기기 · IP 는 넘기지 않는다."""
        now, since = time.monotonic(), _now_utc() - timedelta(seconds=window_s)
        out: dict[str, dict[str, str]] = {}
        with self._lock:
            for (email, _device), cur in self._live.items():
                seen = _parse_iso(cur["last_iso"])
                if seen and seen >= since and cur["last_iso"] > out.get(email, {}).get("last_at", ""):
                    project_id, opened = self._viewing.get(email, ("", 0.0))
                    out[email] = {"last_at": cur["last_iso"], "project_id": project_id if now - opened <= window_s else ""}
        return out

    def list_sessions(self) -> list[dict[str, Any]]:
        self.flush_all()
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM user_access_sessions ORDER BY last_seen_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def admin_users_overview(self, *, online_window_s: int = ONLINE_WINDOW_SECONDS) -> dict[str, Any]:
        """관리자용 전체 팀원 계정·허가 상태·실시간 웹/모바일/Connect 접속·Slack 활동 통합 뷰."""
        now = _now_utc()
        ops = self.engine.ops
        settings = self.engine.settings
        sessions = self.list_sessions()
        by_email: dict[str, list[dict[str, Any]]] = {}
        for s in sessions:
            dt = _parse_iso(s["last_seen_at"])
            is_online = bool(dt and (now - dt).total_seconds() <= online_window_s)
            by_email.setdefault(s["email"], []).append({**s, "online": is_online})

        pulse = ops.team_pulse(days=14, now=now)
        pulse_by_email = {m["email"].lower(): m for m in pulse["members"] if m.get("email")}
        pulse_by_slack = {m["slack_user_id"]: m for m in pulse["members"] if m.get("slack_user_id")}

        lead_set = {e.lower() for e in settings.lead_emails}
        users_out: list[dict[str, Any]] = []
        seen_emails: set[str] = set()

        for u in ops.list_users():
            em = u["email"].lower()
            seen_emails.add(em)
            dev_list = by_email.get(em, [])
            p_info = pulse_by_email.get(em) or pulse_by_slack.get(u.get("slack_user_id", ""), {})
            worker_st = self.engine.workers.status(em) if getattr(self.engine, "workers", None) else {"online": False, "connections": []}
            hosted_st = self.engine.hosted_cli.status(em) if getattr(self.engine, "hosted_cli", None) else {"active_label": ""}
            web_online = any(d["online"] for d in dev_list)
            pc_worker_online = bool(worker_st.get("online"))
            account_status = "active" if u["is_active"] else ops.access_state(em)
            last_web = max((d["last_seen_at"] for d in dev_list), default="")
            last_slack = p_info.get("last_at") or ""
            users_out.append({
                "email": em,
                "display_name": u["display_name"],
                "role": u["role"],
                "is_designated_admin": (u["role"] == "lead") or (em in lead_set),
                "discipline": u["discipline"],
                "slack_user_id": u["slack_user_id"],
                "is_active": u["is_active"],
                "account_status": account_status,  # active | pending | rejected | suspended
                "online_now": web_online or pc_worker_online,
                "web_online": web_online,
                "connect_pc_online": pc_worker_online,
                "connect_pc_count": len(worker_st.get("connections") or []),
                "ai_subscription_label": hosted_st.get("active_label") or worker_st.get("active_label") or "",
                "registered_devices": [d["device_kind"] for d in dev_list],
                "devices": dev_list,
                "last_web_seen_at": last_web,
                "last_slack_seen_at": last_slack,
                "last_slack_summary": p_info.get("last_summary", ""),
                "slack_7d_count": p_info.get("week_count", 0),
                "web_total_hits": sum(int(d.get("hit_count", 0)) for d in dev_list),
            })

        # 로컬 직접 접속('local') 또는 아직 users 표에 없으나 세션 기록이 있는 계정 표시
        for em, dev_list in by_email.items():
            if em in seen_emails:
                continue
            web_online = any(d["online"] for d in dev_list)
            users_out.append({
                "email": em,
                "display_name": "로컬 관리자(직접 접속)" if em == "local" else em.split("@")[0],
                "role": "lead" if (em == "local" or em in lead_set) else settings.default_role,
                "is_designated_admin": em == "local" or em in lead_set,
                "discipline": "lead" if (em == "local" or em in lead_set) else "",
                "slack_user_id": "",
                "is_active": True,
                "account_status": "active",
                "online_now": web_online,
                "web_online": web_online,
                "connect_pc_online": False,
                "connect_pc_count": 0,
                "ai_subscription_label": "",
                "registered_devices": [d["device_kind"] for d in dev_list],
                "devices": dev_list,
                "last_web_seen_at": max((d["last_seen_at"] for d in dev_list), default=""),
                "last_slack_seen_at": "",
                "last_slack_summary": "",
                "slack_7d_count": 0,
                "web_total_hits": sum(int(d.get("hit_count", 0)) for d in dev_list),
            })

        users_out.sort(key=lambda x: (not x["online_now"], x["account_status"] != "pending", not x["is_designated_admin"], x["email"]))

        return {
            "generated_at": _now_iso(),
            "access_policy": {
                "require_cf_access": bool(settings.require_cf_access),
                "approval_required": bool(ops.approval_required()),
                "lead_emails_env": list(settings.lead_emails),
                "default_role": settings.default_role,
                "persistent_access_note": "한 번 승인(active)된 이메일은 PC·스마트폰 브라우저(Cloudflare Access 세션)와 Connect PC 토큰으로 재설정 없이 지속 접근합니다.",
                "how_to_designate_admin": [
                    "방법 1 (.env 영구 지정): .env 파일에 LEAD_EMAILS=admin1@company.com,admin2@company.com 등록 (실수로 강등·삭제 불가 보호 적용)",
                    "방법 2 (관리자 콘솔/API 동적 지정): 관리자 계정으로 PUT /api/admin/users/{email} 에 {\"role\": \"lead\", \"is_active\": true} 저장",
                    "방법 3 (호스트 PC 로컬 직접 접속): 서버 PC에서 http://127.0.0.1:8000 접속 시 LOCAL_DEV_ROLE=lead 로 즉시 관리자 권한 부여",
                ],
            },
            "summary": {
                "total_accounts": len(users_out),
                "online_now": sum(1 for u in users_out if u["online_now"]),
                "web_online": sum(1 for u in users_out if u["web_online"]),
                "connect_pc_online": sum(1 for u in users_out if u["connect_pc_online"]),
                "pending_approvals": sum(1 for u in users_out if u["account_status"] == "pending"),
                "admins_count": sum(1 for u in users_out if u["is_designated_admin"]),
                "mobile_registered_users": sum(1 for u in users_out if "mobile" in u["registered_devices"]),
            },
            "users": users_out,
        }

    # =====================================================================
    # 2. AX 파이프라인 · 로컬 DB · 멀티모달 데이터 · 벤치마크 통합 관제
    # =====================================================================
    def _table_counts(self) -> dict[str, int]:
        tables = (
            "projects", "artifacts", "runs", "execution_events", "learned_rules",
            "users", "team_activity_logs", "milestones_and_meetings", "rag_catalog",
            "engineering_entities", "engineering_relations", "user_access_sessions",
        )
        out: dict[str, int] = {}
        with self._lock:
            for tb in tables:
                try:
                    row = self._conn.execute(f"SELECT COUNT(*) AS c FROM {tb}").fetchone()
                    out[tb] = int(row["c"]) if row else 0
                except Exception:  # noqa: BLE001
                    out[tb] = 0
        return out

    def _workspace_multimodal_inventory(self) -> dict[str, Any]:
        ws = Path(self.engine.settings.workspace_dir)
        counts = {
            "pdf_docs": 0,
            "pptx_decks": 0,
            "raster_images": 0,      # .png / .jpg / .jpeg (논문 도면, 컨셉 예상도, 시뮬레이션 그래프, 현장 사진)
            "schematics_svg": 0,     # Engine 2.4 회로도/블록도 .svg
            "simulators_html": 0,    # Engine 2.4 대화형 시뮬레이터 .html
            "excel_workbooks": 0,    # WBS 및 Engine 2.4 실험 셋팅 .xlsx
            "memory_markdown": 0,    # Engine 2.3 Slack 원본/축약/멀티모달/온톨로지 .md
            "artifact_reports": 0,   # 에이전트 보고서 .md
            "csv_lab_logs": 0,       # 계측 CSV
        }
        recent_files: list[dict[str, Any]] = []
        total_bytes = 0
        if ws.exists():
            all_files: list[tuple[float, Path]] = []
            for p in ws.rglob("*"):
                if not p.is_file():
                    continue
                try:
                    st = p.stat()
                except OSError:
                    continue
                total_bytes += st.st_size
                all_files.append((st.st_mtime, p))
                suf = p.suffix.lower()
                parts = {x.lower() for x in p.parts}
                if suf == ".pdf":
                    counts["pdf_docs"] += 1
                elif suf == ".pptx":
                    counts["pptx_decks"] += 1
                elif suf in (".png", ".jpg", ".jpeg"):
                    counts["raster_images"] += 1
                elif suf == ".svg":
                    counts["schematics_svg"] += 1
                elif suf == ".html" and "_shares" not in parts:
                    counts["simulators_html"] += 1
                elif suf == ".xlsx":
                    counts["excel_workbooks"] += 1
                elif suf == ".csv":
                    counts["csv_lab_logs"] += 1
                elif suf == ".md":
                    if "memory" in parts:
                        counts["memory_markdown"] += 1
                    elif "artifacts" in parts:
                        counts["artifact_reports"] += 1

            all_files.sort(key=lambda x: x[0], reverse=True)
            for mtime, fp in all_files[:20]:
                try:
                    rel = str(fp.relative_to(ws)).replace("\\", "/")
                    size_b = fp.stat().st_size
                except OSError:
                    continue
                recent_files.append({
                    "path": rel,
                    "name": fp.name,
                    "ext": fp.suffix.lower().lstrip("."),
                    "bytes": size_b,
                    "modified_at": datetime.fromtimestamp(mtime, tz=timezone.utc).replace(microsecond=0).isoformat(),
                })

        return {
            "workspace_dir": str(ws),
            "total_bytes": total_bytes,
            "counts": counts,
            "recent_files": recent_files,
        }

    # =====================================================================
    # 2-B. AX 시스템 공용 API 토큰 사용량 · 비용 · 한도 대비 소진율 정밀 관제
    # =====================================================================
    def shared_api_usage_overview(self, *, days: int = 30) -> dict[str, Any]:
        """AX 시스템에 부여된 공용 API(`billed_to='team'`)의 토큰 사용량·비용·일일 한도 소진율 및
        제공사/모델/에이전트/과제별 내역과 개인 구독 오프로딩 비율을 정밀 집계한다 (API 키 원문 비노출)."""
        settings = self.engine.settings
        since = (_now_utc() - timedelta(days=max(1, days))).isoformat()
        local_midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        today_since = local_midnight.astimezone(timezone.utc).isoformat()

        configured_providers = []
        for prov in ("claude", "openai", "gemini"):
            configured_providers.append({
                "provider": prov,
                "key_configured": bool(settings.has_key(prov)),  # type: ignore[arg-type]
                "default_model": settings.models.get(prov, ""),  # type: ignore[arg-type]
            })

        with self._lock:
            # 오늘(로컬 자정 기준) 공용 API 사용량
            today_team = self._conn.execute(
                "SELECT COALESCE(SUM(input_tokens), 0) AS in_tok, COALESCE(SUM(output_tokens), 0) AS out_tok, "
                "COALESCE(SUM(cost_usd), 0.0) AS cost, COUNT(*) AS calls "
                "FROM execution_events WHERE julianday(created_at) >= julianday(?) "
                "AND (billed_to = 'team' OR billed_to = '' OR billed_to IS NULL) "
                "AND (input_tokens > 0 OR output_tokens > 0 OR cost_usd > 0)",
                (today_since,),
            ).fetchone()

            # 최근 N일 공용 API vs 개인(구독/BYOK) 총계
            payer_rows = self._conn.execute(
                "SELECT CASE WHEN billed_to IS NULL OR billed_to = '' OR billed_to = 'team' THEN 'team' ELSE 'personal' END AS bucket, "
                "COALESCE(SUM(input_tokens), 0) AS in_tok, COALESCE(SUM(output_tokens), 0) AS out_tok, "
                "COALESCE(SUM(cost_usd), 0.0) AS cost, COUNT(*) AS calls "
                "FROM execution_events WHERE julianday(created_at) >= julianday(?) "
                "AND (input_tokens > 0 OR output_tokens > 0 OR cost_usd > 0) GROUP BY bucket",
                (since,),
            ).fetchall()

            # 최근 N일 공용 API 제공사별
            by_prov_rows = self._conn.execute(
                "SELECT provider, COALESCE(SUM(input_tokens), 0) AS in_tok, COALESCE(SUM(output_tokens), 0) AS out_tok, "
                "COALESCE(SUM(cost_usd), 0.0) AS cost, COUNT(*) AS calls "
                "FROM execution_events WHERE julianday(created_at) >= julianday(?) "
                "AND (billed_to = 'team' OR billed_to = '' OR billed_to IS NULL) "
                "AND (input_tokens > 0 OR output_tokens > 0 OR cost_usd > 0) "
                "GROUP BY provider ORDER BY cost DESC, (in_tok + out_tok) DESC",
                (since,),
            ).fetchall()

            # 최근 N일 공용 API 모델별
            by_model_rows = self._conn.execute(
                "SELECT provider, model, COALESCE(SUM(input_tokens), 0) AS in_tok, COALESCE(SUM(output_tokens), 0) AS out_tok, "
                "COALESCE(SUM(cost_usd), 0.0) AS cost, COUNT(*) AS calls "
                "FROM execution_events WHERE julianday(created_at) >= julianday(?) "
                "AND (billed_to = 'team' OR billed_to = '' OR billed_to IS NULL) "
                "AND (input_tokens > 0 OR output_tokens > 0 OR cost_usd > 0) "
                "GROUP BY provider, model ORDER BY cost DESC, (in_tok + out_tok) DESC",
                (since,),
            ).fetchall()

            # 최근 N일 공용 API 에이전트(단계)별
            by_agent_rows = self._conn.execute(
                "SELECT agent_id, COALESCE(SUM(input_tokens), 0) AS in_tok, COALESCE(SUM(output_tokens), 0) AS out_tok, "
                "COALESCE(SUM(cost_usd), 0.0) AS cost, COUNT(*) AS calls "
                "FROM execution_events WHERE julianday(created_at) >= julianday(?) "
                "AND (billed_to = 'team' OR billed_to = '' OR billed_to IS NULL) "
                "AND (input_tokens > 0 OR output_tokens > 0 OR cost_usd > 0) "
                "GROUP BY agent_id ORDER BY cost DESC, (in_tok + out_tok) DESC",
                (since,),
            ).fetchall()

            # 최근 N일 공용 API 과제별
            by_proj_rows = self._conn.execute(
                "SELECT project_id, COALESCE(SUM(input_tokens), 0) AS in_tok, COALESCE(SUM(output_tokens), 0) AS out_tok, "
                "COALESCE(SUM(cost_usd), 0.0) AS cost, COUNT(*) AS calls "
                "FROM execution_events WHERE julianday(created_at) >= julianday(?) "
                "AND (billed_to = 'team' OR billed_to = '' OR billed_to IS NULL) "
                "AND (input_tokens > 0 OR output_tokens > 0 OR cost_usd > 0) "
                "GROUP BY project_id ORDER BY cost DESC, (in_tok + out_tok) DESC LIMIT 20",
                (since,),
            ).fetchall()

            # 일자별 공용 API vs 개인 시계열
            daily_rows = self._conn.execute(
                "SELECT substr(created_at, 1, 10) AS day, "
                "CASE WHEN billed_to IS NULL OR billed_to = '' OR billed_to = 'team' THEN 'team' ELSE 'personal' END AS bucket, "
                "COALESCE(SUM(input_tokens), 0) AS in_tok, COALESCE(SUM(output_tokens), 0) AS out_tok, "
                "COALESCE(SUM(cost_usd), 0.0) AS cost, COUNT(*) AS calls "
                "FROM execution_events WHERE julianday(created_at) >= julianday(?) "
                "AND (input_tokens > 0 OR output_tokens > 0 OR cost_usd > 0) "
                "GROUP BY day, bucket ORDER BY day",
                (since,),
            ).fetchall()

        buckets = {"team": {"in_tok": 0, "out_tok": 0, "cost": 0.0, "calls": 0},
                   "personal": {"in_tok": 0, "out_tok": 0, "cost": 0.0, "calls": 0}}
        for r in payer_rows:
            b = buckets[r["bucket"]]
            b["in_tok"] = int(r["in_tok"] or 0)
            b["out_tok"] = int(r["out_tok"] or 0)
            b["cost"] = round(float(r["cost"] or 0.0), 6)
            b["calls"] = int(r["calls"] or 0)

        team_total_tok = buckets["team"]["in_tok"] + buckets["team"]["out_tok"]
        pers_total_tok = buckets["personal"]["in_tok"] + buckets["personal"]["out_tok"]
        grand_tok = team_total_tok + pers_total_tok
        offload_pct = round(100.0 * pers_total_tok / grand_tok, 1) if grand_tok > 0 else 0.0

        today_in = int(today_team["in_tok"] or 0) if today_team else 0
        today_out = int(today_team["out_tok"] or 0) if today_team else 0
        today_cost = round(float(today_team["cost"] or 0.0), 6) if today_team else 0.0
        today_calls = int(today_team["calls"] or 0) if today_team else 0

        daily_limit = float(settings.daily_cost_limit_usd or 0.0)
        fallback_limit = float(settings.team_fallback_daily_limit_usd or 0.0)
        used_pct = round(100.0 * today_cost / daily_limit, 1) if daily_limit > 0 else 0.0
        remaining_usd = round(max(0.0, daily_limit - today_cost), 6) if daily_limit > 0 else None

        daily_map: dict[str, dict[str, Any]] = {}
        for r in daily_rows:
            d = daily_map.setdefault(r["day"], {
                "day": r["day"],
                "shared_cost_usd": 0.0,
                "shared_tokens": 0,
                "shared_calls": 0,
                "personal_cost_usd": 0.0,
                "personal_tokens": 0,
                "personal_calls": 0,
            })
            tok = int(r["in_tok"] or 0) + int(r["out_tok"] or 0)
            if r["bucket"] == "team":
                d["shared_cost_usd"] = round(float(r["cost"] or 0.0), 6)
                d["shared_tokens"] = tok
                d["shared_calls"] = int(r["calls"] or 0)
            else:
                d["personal_cost_usd"] = round(float(r["cost"] or 0.0), 6)
                d["personal_tokens"] = tok
                d["personal_calls"] = int(r["calls"] or 0)

        def _fmt_row(r: Any, key_field: str) -> dict[str, Any]:
            in_t = int(r["in_tok"] or 0)
            out_t = int(r["out_tok"] or 0)
            return {
                key_field: r[key_field] or "unknown",
                "input_tokens": in_t,
                "output_tokens": out_t,
                "total_tokens": in_t + out_t,
                "cost_usd": round(float(r["cost"] or 0.0), 6),
                "calls": int(r["calls"] or 0),
            }

        return {
            "generated_at": _now_iso(),
            "days": days,
            "mock_llm": bool(settings.mock_llm),
            "system_api_for_final": bool(settings.system_api_for_final),
            "configured_shared_providers": configured_providers,
            "budget_guard": {
                "daily_cost_limit_usd": daily_limit,
                "team_fallback_daily_limit_usd": fallback_limit,
                "today_shared_cost_usd": today_cost,
                "remaining_daily_budget_usd": remaining_usd,
                "daily_budget_used_pct": used_pct,
                "is_blocked": bool(daily_limit > 0 and today_cost >= daily_limit),
            },
            "today_shared": {
                "input_tokens": today_in,
                "output_tokens": today_out,
                "total_tokens": today_in + today_out,
                "cost_usd": today_cost,
                "calls": today_calls,
            },
            "period_shared": {
                "input_tokens": buckets["team"]["in_tok"],
                "output_tokens": buckets["team"]["out_tok"],
                "total_tokens": team_total_tok,
                "cost_usd": buckets["team"]["cost"],
                "calls": buckets["team"]["calls"],
            },
            "period_personal_offload": {
                "input_tokens": buckets["personal"]["in_tok"],
                "output_tokens": buckets["personal"]["out_tok"],
                "total_tokens": pers_total_tok,
                "cost_usd": buckets["personal"]["cost"],
                "calls": buckets["personal"]["calls"],
                "token_offload_ratio_pct": offload_pct,
            },
            "by_provider": [_fmt_row(r, "provider") for r in by_prov_rows],
            "by_model": [
                {
                    "provider": r["provider"] or "unknown",
                    "model": r["model"] or "unknown",
                    "input_tokens": int(r["in_tok"] or 0),
                    "output_tokens": int(r["out_tok"] or 0),
                    "total_tokens": int(r["in_tok"] or 0) + int(r["out_tok"] or 0),
                    "cost_usd": round(float(r["cost"] or 0.0), 6),
                    "calls": int(r["calls"] or 0),
                }
                for r in by_model_rows
            ],
            "by_agent": [_fmt_row(r, "agent_id") for r in by_agent_rows],
            "by_project": [_fmt_row(r, "project_id") for r in by_proj_rows],
            "daily_series": list(daily_map.values()),
        }

    def system_overview(self, *, days: int = 30) -> dict[str, Any]:
        """관리자용 AX 파이프라인 · 로컬 DB · 멀티모달 데이터 · 벤치마크 통합 관제 스냅샷."""
        settings = self.engine.settings
        sqlite_stats = _dir_stats(self.db_path)
        for wal_ext in ("-wal", "-shm"):
            wp = Path(str(self.db_path) + wal_ext)
            if wp.is_file():
                try:
                    sqlite_stats["bytes"] += wp.stat().st_size
                except OSError:
                    pass
        qdrant_dir = Path(settings.qdrant_path) if settings.qdrant_path else (Path(settings.data_dir) / "qdrant_local")
        qdrant_stats = _dir_stats(qdrant_dir)
        kb_raw_stats = _dir_stats(Path(settings.data_dir).parent / "knowledge_base")
        ws_inv = self._workspace_multimodal_inventory()
        table_counts = self._table_counts()

        # RAG 카탈로그 요약
        rag_docs = self.engine.ops.list_rag_docs(include_test=True)
        rag_by_cat: dict[str, int] = {}
        rag_total_chunks = 0
        rag_total_hits = 0
        for d in rag_docs:
            cat = d.get("category", "other")
            rag_by_cat[cat] = rag_by_cat.get(cat, 0) + 1
            rag_total_chunks += int(d.get("chunk_count") or 0)
            rag_total_hits += int(d.get("hit_count") or 0)

        # 파이프라인 KPI & 에이전트별 실행 통계
        kpis = self.engine.improver.kpis(days=days)
        bench_hist = list_benchmark_history(self.engine, limit=10)
        latest_bench = bench_hist[0] if bench_hist else None

        # 에이전트별 실행/통과/반려 분포
        since = (_now_utc() - timedelta(days=days)).isoformat()
        with self._lock:
            ev_rows = self._conn.execute(
                "SELECT agent_id, status, COUNT(*) AS cnt FROM execution_events "
                "WHERE created_at >= ? AND agent_id != '' GROUP BY agent_id, status",
                (since,),
            ).fetchall()
        agent_stats: dict[str, dict[str, int]] = {}
        for r in ev_rows:
            st_map = agent_stats.setdefault(r["agent_id"], {"passed": 0, "rejected": 0, "escalated": 0, "failed": 0, "running": 0})
            if r["status"] in st_map:
                st_map[r["status"]] += int(r["cnt"])

        return {
            "generated_at": _now_iso(),
            "versions": {"platform": PLATFORM, "engine": ENGINE, "connect": CONNECT},
            "storage": {
                "data_dir": str(settings.data_dir),
                "sqlite_db_path": str(self.db_path),
                "sqlite_bytes": sqlite_stats["bytes"],
                "qdrant_dir": str(qdrant_dir),
                "qdrant_bytes": qdrant_stats["bytes"],
                "qdrant_files": qdrant_stats["files"],
                "knowledge_base_bytes": kb_raw_stats["bytes"],
                "knowledge_base_files": kb_raw_stats["files"],
                "workspace_bytes": ws_inv["total_bytes"],
                "total_managed_bytes": sqlite_stats["bytes"] + qdrant_stats["bytes"] + kb_raw_stats["bytes"] + ws_inv["total_bytes"],
                "table_counts": table_counts,
            },
            "multimodal_assets": ws_inv,
            "knowledge_pipeline": {
                "total_documents": len(rag_docs),
                "active_documents": sum(1 for d in rag_docs if d.get("status") == "active"),
                "quarantined_documents": sum(1 for d in rag_docs if d.get("status") == "quarantined"),
                "total_chunks": rag_total_chunks,
                "total_search_hits": rag_total_hits,
                "by_category": rag_by_cat,
                "ontology_entities": table_counts.get("engineering_entities", 0),
                "ontology_relations": table_counts.get("engineering_relations", 0),
            },
            "benchmark": {
                "latest": latest_bench,
                "history": [
                    {
                        "timestamp": b.get("timestamp"),
                        "engine_version": b.get("engine_version"),
                        "total_score": b.get("total_score"),
                        "max_score": b.get("max_score", 100),
                        "delta": b.get("delta_from_previous", 0),
                        "mock_llm": b.get("mock_llm", True),
                    }
                    for b in bench_hist
                ],
            },
            "pipeline_health": {
                "days": days,
                "kpis": kpis,
                "agent_breakdown": agent_stats,
                "active_runs": len(self.engine._active),  # noqa: SLF001
            },
            "shared_api_usage": self.shared_api_usage_overview(days=days),
        }

    # =====================================================================
    # 3. 저활용 영역(Underutilized Areas) 자동 진단 & 업데이트/패치 권고 엔진
    # =====================================================================
    def analyze_underutilization(self, *, days: int = 30) -> dict[str, Any]:
        """모니터링 데이터를 분석해 활용도가 낮거나 개선 패치가 시급한 영역을 우선순위별로 도출한다."""
        overview = self.system_overview(days=days)
        users_view = self.admin_users_overview()
        findings: list[dict[str, Any]] = []

        # (A) 에이전트별 활용 불균형 진단
        core_agents = ("researcher", "strategist", "planner", "hw_eng", "fw_eng", "me_eng", "pmo_wbs", "ppt_builder")
        ab = overview["pipeline_health"]["agent_breakdown"]
        agent_runs = {ag: sum(ab.get(ag, {}).values()) for ag in core_agents}
        total_agent_events = sum(agent_runs.values())
        unused_agents = [ag for ag, cnt in agent_runs.items() if cnt == 0]
        if unused_agents:
            findings.append({
                "id": "underused_agents",
                "area": "agent_pipeline",
                "priority": "HIGH" if len(unused_agents) >= 4 else "MEDIUM",
                "title": f"최근 {days}일간 미활용 전문 에이전트 {len(unused_agents)}종 감지",
                "metric": f"미실행: {', '.join(unused_agents)}",
                "evidence": f"전체 에이전트 이벤트 {total_agent_events}건 중 해당 에이전트 호출 0건",
                "recommended_patch": "Router 프롬프트의 Tier1/Playbook 트리거 키워드를 보강하거나 Slack 빠른 제안 프롬프트에 해당 직군 시나리오 버튼을 추가하세요.",
                "auto_action": "/api/admin/recursive-improve",
            })

        # (B) Engine 2.4 공학 스튜디오(회로도·시뮬레이터·실험셋팅) 및 멀티모달 활용도 진단
        mm = overview["multimodal_assets"]["counts"]
        studio_count = mm["schematics_svg"] + mm["simulators_html"] + mm["excel_workbooks"]
        if mm["artifact_reports"] >= 2 and studio_count == 0:
            findings.append({
                "id": "underused_engineering_studio",
                "area": "graphical_outputs",
                "priority": "HIGH",
                "title": "텍스트 보고서 대비 그래픽 회로도·웹 시뮬레이터·실험 시트 활용률 0%",
                "metric": f"보고서 {mm['artifact_reports']}건 vs 회로도/시뮬레이터/엑셀 0건",
                "evidence": "산출물이 Markdown 텍스트 위주로만 생성되어 엔지니어 체감 시각화가 부족함",
                "recommended_patch": "HW/FW/ME 프롬프트에서 회로·제어·열 과제 시 schematic_spec / simulation_spec / lab_setup_spec 기본 출력을 강제하도록 규칙을 추가하세요.",
                "auto_action": "/api/admin/improvements",
            })

        # (C) 지식창고(RAG) 사각지대 — 적재만 되고 검색 히트가 0인 문서 비율
        rag_docs = [d for d in self.engine.ops.list_rag_docs(include_test=True) if d.get("status") == "active"]
        zero_hit_docs = [d for d in rag_docs if int(d.get("hit_count") or 0) == 0]
        if not rag_docs:
            findings.append({
                "id": "empty_rag_knowledge",
                "area": "knowledge_rag",
                "priority": "HIGH",
                "title": "사내 지식창고(RAG) 적재 문서 0건 — 근거 기반 추론 미활용",
                "metric": "적재 문서 0건 / 검색 히트 0회",
                "evidence": "논문·데이터시트·과거 테스트 리포트가 적재되지 않아 LLM 일반 지식에만 의존 중",
                "recommended_patch": "Slack 채널에 핵심 데이터시트·논문 PDF를 업로드하거나 scripts/seed_knowledge.py 로 기본 기술 문서를 적재하세요.",
                "auto_action": "/api/admin/rag/stats",
            })
        elif len(zero_hit_docs) >= max(2, int(len(rag_docs) * 0.6)):
            ratio = round(100 * len(zero_hit_docs) / len(rag_docs))
            sample_names = ", ".join(d["source_file"] for d in zero_hit_docs[:3])
            findings.append({
                "id": "cold_rag_documents",
                "area": "knowledge_rag",
                "priority": "MEDIUM",
                "title": f"적재된 RAG 문서의 {ratio}%({len(zero_hit_docs)}/{len(rag_docs)}건)가 한 번도 인용되지 않음",
                "metric": f"히트 0건 문서: {sample_names}",
                "evidence": "검색어와 문서 내 전문 용어/약어 불일치로 벡터·어휘 검색에서 누락될 가능성",
                "recommended_patch": "config/query_synonyms.json 또는 파이프라인 RETRIEVAL 동의어 사전에 부품명·한영 약어를 추가해 검색 재현율을 높이세요.",
                "auto_action": "/api/admin/pipeline-tuning",
            })

        # (D) 리뷰 반려율이 높은 병목 에이전트 진단
        for ag, st in ab.items():
            if ag in ("router", "reviewer", "human_gate"):
                continue
            reviewed = st.get("passed", 0) + st.get("rejected", 0) + st.get("escalated", 0)
            rej = st.get("rejected", 0) + st.get("escalated", 0)
            if reviewed >= 2 and (rej / reviewed) >= 0.4:
                findings.append({
                    "id": f"high_rejection_{ag}",
                    "area": "quality_review",
                    "priority": "HIGH",
                    "title": f"[{ag}] 리뷰 반려율 {round(100 * rej / reviewed)}% — 프롬프트/경험규칙 패치 필요",
                    "metric": f"검토 {reviewed}회 중 반려/에스컬레이션 {rej}회",
                    "evidence": "동일한 물리·근거 누락으로 재실행 토큰이 반복 소모됨",
                    "recommended_patch": "승인 대기 중인 learned_rules 를 승격하거나 재귀 개선 사이클(POST /api/admin/recursive-improve)을 실행해 직군 체크리스트를 패치하세요.",
                    "auto_action": "/api/admin/recursive-improve",
                })

        # (E) 계정·팀원 온보딩 및 허가 대기/미접속 진단
        u_list = users_view["users"]
        pending_users = [u["email"] for u in u_list if u["account_status"] == "pending"]
        if pending_users:
            findings.append({
                "id": "pending_user_approvals",
                "area": "account_access",
                "priority": "HIGH",
                "title": f"대시보드 가입 승인 대기 팀원 {len(pending_users)}명",
                "metric": ", ".join(pending_users[:5]),
                "evidence": "허가제 대기 상태라 해당 팀원이 대시보드와 Connect 기능을 사용할 수 없음",
                "recommended_patch": "관리자 계정 탭에서 본인 확인 후 즉시 승인(POST /api/admin/users/{email}/approve)하세요.",
                "auto_action": "/api/admin/users",
            })
        inactive_active_users = [
            u["display_name"] for u in u_list
            if u["is_active"] and u["email"] != "local" and u["web_total_hits"] == 0 and u["slack_7d_count"] == 0
        ]
        if inactive_active_users:
            findings.append({
                "id": "dormant_members",
                "area": "team_adoption",
                "priority": "MEDIUM",
                "title": f"승인 후 웹·Slack 활용 기록이 없는 팀원 {len(inactive_active_users)}명",
                "metric": ", ".join(inactive_active_users[:5]),
                "evidence": "Connect PC 연결이나 모바일 홈화면 추가가 안 되어 개인 구독 AI 라우팅이 미활용됨",
                "recommended_patch": "팀원에게 Connect 설치 및 스마트폰 대시보드 북마크(한 번 로그인 후 영구 유지) 가이드를 공유하세요.",
                "auto_action": "/api/admin/monitor/users",
            })

        # (F) 벤치마크 미실행 또는 점수 저하 진단
        latest_bench = overview["benchmark"]["latest"]
        if latest_bench is None:
            findings.append({
                "id": "benchmark_never_run",
                "area": "benchmark",
                "priority": "MEDIUM",
                "title": "AX Engine 품질 벤치마크 측정 이력 없음",
                "metric": "측정 0회",
                "evidence": "엔진 버전 업그레이드 전후 정량 품질 비교 기준선이 아직 저장되지 않음",
                "recommended_patch": "POST /api/admin/benchmark/run 을 실행해 100점 만점 기준선 점수를 기록하세요.",
                "auto_action": "/api/admin/benchmark/run",
            })
        elif int(latest_bench.get("total_score", 100)) < 80:
            findings.append({
                "id": "benchmark_low_score",
                "area": "benchmark",
                "priority": "HIGH",
                "title": f"최근 AX Engine 벤치마크 점수 {latest_bench['total_score']}/100점 — 목표(80점) 미달",
                "metric": f"직전 대비 {latest_bench.get('delta_from_previous', 0):+d}점",
                "evidence": json.dumps(latest_bench.get("scores", {}), ensure_ascii=False),
                "recommended_patch": "점수가 깎인 세부 항목(notes)을 확인하고 해당 에이전트 스키마·검산식을 보완하세요.",
                "auto_action": "/api/admin/benchmark/history",
            })

        # (G) AX 공용 API 일일 예산 소진 경보 & 개인 구독 오프로딩 저활용 진단
        api_usage = overview["shared_api_usage"]
        bg = api_usage["budget_guard"]
        if bg["daily_cost_limit_usd"] > 0 and bg["daily_budget_used_pct"] >= 80.0:
            findings.append({
                "id": "shared_api_budget_warning",
                "area": "shared_api_cost",
                "priority": "HIGH",
                "title": f"오늘 AX 공용 API 일일 한도의 {bg['daily_budget_used_pct']}% 소진 (${bg['today_shared_cost_usd']:.2f} / ${bg['daily_cost_limit_usd']:.2f})",
                "metric": f"잔여 한도 ${(bg['remaining_daily_budget_usd'] or 0.0):.2f}",
                "evidence": "공용 API 비용 차단기 발동 직전 상태",
                "recommended_patch": "팀원들이 초반 탐색·아이디어 분석에 Connect PC 개인 구독을 연결해 쓰도록 안내하거나 .env 의 DAILY_COST_LIMIT_USD 를 조정하세요.",
                "auto_action": "/api/admin/monitor/api-usage",
            })
        shared_calls = api_usage["period_shared"]["calls"]
        offload_pct = api_usage["period_personal_offload"]["token_offload_ratio_pct"]
        if shared_calls >= 5 and offload_pct < 25.0:
            findings.append({
                "id": "low_personal_offload",
                "area": "shared_api_cost",
                "priority": "MEDIUM",
                "title": f"개인 구독 토큰 분담률 {offload_pct}% — 공용 API 의존도 높음",
                "metric": f"공용 API 호출 {shared_calls}회 (${api_usage['period_shared']['cost_usd']:.4f})",
                "evidence": "초반 아이디어 탐색·컨텍스트 증류까지 공용 폴백 키로 처리되고 있음",
                "recommended_patch": "팀원별 [내 AI 연결]에서 PC Connect(GPT/Claude) 연결 상태를 점검해 탐색 단계 토큰을 개인 구독으로 분산하세요.",
                "auto_action": "/api/admin/monitor/api-usage",
            })

        prio_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        findings.sort(key=lambda x: prio_rank.get(x["priority"], 3))

        # 기능별 활용률 스코어보드 (0~100%)
        utilization_rates = {
            "agent_coverage_pct": round(100 * (len(core_agents) - len(unused_agents)) / len(core_agents)),
            "rag_hit_coverage_pct": round(100 * (len(rag_docs) - len(zero_hit_docs)) / len(rag_docs)) if rag_docs else 0,
            "studio_visual_ratio_pct": min(100, round(100 * studio_count / max(1, mm["artifact_reports"]))),
            "ontology_populated": overview["knowledge_pipeline"]["ontology_entities"] > 0,
            "active_member_ratio_pct": (
                round(100 * (len(u_list) - len(inactive_active_users)) / max(1, len(u_list))) if u_list else 100
            ),
        }

        return {
            "generated_at": _now_iso(),
            "days": days,
            "utilization_scoreboard": utilization_rates,
            "finding_counts": {
                "total": len(findings),
                "high": sum(1 for f in findings if f["priority"] == "HIGH"),
                "medium": sum(1 for f in findings if f["priority"] == "MEDIUM"),
                "low": sum(1 for f in findings if f["priority"] == "LOW"),
            },
            "recommendations": findings,
        }
