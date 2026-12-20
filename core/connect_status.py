"""Connect 공급자 연결 상태 — 서버 쪽 뼈대 (Platform 1.4 / Connect 0.4 대비, 기능 플래그 기본 꺼짐).

계약안: docs/CONNECT_PROVIDER_STATUS.md · 설계 결정 초안: docs/adr/006-connect-status-adapter.md

구조 (Connect 프로토콜이 아직 확정되지 않아 세 층으로 나눈다)

    [Connect 프로그램] --(프로토콜: 미확정)--> ① 변환 계층(PROTOCOL_ADAPTERS)
                                                │  내부 표준 ProviderStatus 로 바꾼다
                                                ▼
                                           ② 정규화·정책(normalize, apply_policy)
                                                │  허용 여부·usable 은 서버가 계산, 개인정보 제거
                                                ▼
                                           ③ 저장(ConnectStatusStore) → 조회 API(본인 / 관리자)

Connect 통합 담당(Codex)은 ① 에 어댑터 함수 하나를 등록하면 된다 (register_adapter).
②·③ 과 조회 API 는 프로토콜이 바뀌어도 그대로다.

기능 플래그: 환경 변수 CONNECT_STATUS_ENABLED=true 일 때만 라우트가 동작한다. 꺼져 있으면 모든 경로가 404.
허용 공급자: CONNECT_ALLOWED_PROVIDERS (쉼표 구분, 기본 "codex"). 관리자 콘솔이 생기면 그쪽 정책으로 바꾼다.
저장: 기존 DB 의 새 표 connect_provider_status (CREATE TABLE IF NOT EXISTS, user_version 은 건드리지 않는다).
"""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import Depends, HTTPException, Request

from .db_utils import connect as db_connect, retry_locked

PROVIDERS = ("codex", "claude", "antigravity", "gemini_cli")
LABELS = {"codex": "Codex (OpenAI)", "claude": "Claude Code (Anthropic)",
          "antigravity": "Antigravity (Google)", "gemini_cli": "Gemini CLI (Google)"}
AUTH_STATES = ("signed_in", "signed_out", "expired", "unsupported_account", "error", "unknown")
AUTH_METHODS = ("subscription", "api_key", "enterprise")
PLAN_SOURCES = ("official", "self_reported", "unknown")
INSTALL_SOURCES = ("official_installer", "npm", "winget", "other")
ERROR_CODES = ("not_installed", "signed_out", "expired", "unsupported_account", "device_code_disabled",
               "probe_timeout", "not_allowed", "unknown")
MESSAGES = {  # 대시보드 · Slack · Connect 공통 문구 (worker/provider_status.py 와 같게 유지)
    "not_installed": "PC에 {label}가 설치되어 있지 않습니다. 설치 안내를 따라 설치한 뒤 다시 확인하세요.",
    "signed_out": "{label}에 로그인되어 있지 않습니다. PC에서 로그인을 마친 뒤 다시 확인하세요.",
    "expired": "{label} 로그인이 만료되었습니다. PC에서 다시 로그인하세요.",
    "unsupported_account": "이 계정 유형은 {label}에서 더 이상 지원되지 않습니다. 관리자에게 대체 방법을 문의하세요.",
    "device_code_disabled": "ChatGPT 보안 설정에서 Codex 장치 코드 로그인을 켜거나 PC에서 직접 로그인하세요.",
    "probe_timeout": "확인이 시간 안에 끝나지 않았습니다. 잠시 후 다시 확인하세요.",
    "not_allowed": "이 공급자는 관리자 정책상 사용할 수 없습니다.",
    "unknown": "{label} 상태를 확인하지 못했습니다. 잠시 후 다시 확인하세요.",
}
ADMIN_FIELDS = ("provider", "label", "allowed", "installed", "version", "auth_state", "usable", "plan_source",
                "checked_at", "received_at", "last_success_at", "error_code", "message")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_SECRET = re.compile(r"(?i)(token|key|secret|bearer|password)[\"':= ]+[\w.\-]{8,}")
_DEVICE_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")


class ProtocolError(ValueError):
    """Connect 가 보낸 내용을 해석할 수 없음 (400 으로 돌려준다)."""


def enabled() -> bool:
    return os.environ.get("CONNECT_STATUS_ENABLED", "").strip().lower() in ("1", "true", "yes", "on")


def allowed_providers() -> set[str]:
    raw = os.environ.get("CONNECT_ALLOWED_PROVIDERS", "codex")
    return {p.strip() for p in raw.split(",") if p.strip() in PROVIDERS}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _clean_text(value: Any, limit: int = 300) -> Optional[str]:
    if value in (None, ""):
        return None
    text = _SECRET.sub(r"\1=[hidden]", _EMAIL.sub("[email]", str(value)))
    return " ".join(text.split())[:limit]


def _iso(value: Any) -> Optional[str]:
    """ISO 8601 문자열 또는 Unix 초 → ISO 8601(UTC). 해석 못 하면 None."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(value, timezone.utc).replace(microsecond=0).isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _pick(value: Any, allowed: tuple[str, ...], default: Optional[str]) -> Optional[str]:
    return value if value in allowed else default


# ------------------------------------------------------------------ ② 정규화 · 정책
def normalize(item: dict[str, Any]) -> dict[str, Any]:
    """어댑터가 만든 dict → 내부 표준 ProviderStatus. 모르는 필드는 버리고 값은 허용 목록으로 제한한다."""
    provider = item.get("provider")
    if provider not in PROVIDERS:
        raise ProtocolError(f"알 수 없는 공급자입니다: {str(provider)[:30]}")
    auth = item.get("auth") if isinstance(item.get("auth"), dict) else {}
    plan = item.get("plan") if isinstance(item.get("plan"), dict) else {}
    limits = []
    for w in (item.get("limits") or [])[:4]:
        if not isinstance(w, dict) or not isinstance(w.get("used_percent"), (int, float)):
            continue
        limits.append({"window_minutes": w.get("window_minutes") if isinstance(w.get("window_minutes"), int) else None,
                       "used_percent": max(0, min(100, int(w["used_percent"]))),
                       "resets_at": _iso(w.get("resets_at")), "source": "official"})
    installed = item.get("installed")
    plan_source = _pick(plan.get("source"), PLAN_SOURCES, "unknown")
    return {
        "provider": provider,
        "installed": installed if isinstance(installed, bool) else None,
        "version": _clean_text(item.get("version"), 40),
        "install_source": _pick(item.get("install_source"), INSTALL_SOURCES, None),
        "auth_state": _pick(auth.get("state"), AUTH_STATES, "unknown"),
        "auth_method": _pick(auth.get("method"), AUTH_METHODS, None),
        "plan_value": _clean_text(plan.get("value"), 60) if plan_source != "unknown" else None,
        "plan_source": plan_source,
        "limits": limits,
        "checked_at": _iso(item.get("checked_at")) or now_iso(),
        "check_kind": "active" if item.get("check_kind") == "active" else "passive",
        "error_code": _pick(item.get("error_code"), ERROR_CODES, None),
        "message": _clean_text(item.get("message")),
    }


def apply_policy(status: dict[str, Any], allowed: set[str]) -> dict[str, Any]:
    """허용 여부와 usable 은 PC 가 보낸 값이 아니라 서버가 정한다."""
    out = dict(status)
    out["allowed"] = status["provider"] in allowed
    if not out["allowed"]:
        out["error_code"], out["message"] = "not_allowed", None
    elif out["error_code"] == "not_allowed":  # PC 쪽 정책값은 따르지 않는다
        out["error_code"], out["message"] = None, None
    out["usable"] = bool(out["allowed"] and out["installed"] and out["auth_state"] == "signed_in")
    if out["error_code"] and not out["message"]:
        out["message"] = MESSAGES[out["error_code"]].format(label=LABELS[out["provider"]])
    out["label"] = LABELS[out["provider"]]
    return out


# ------------------------------------------------------------------ ① 변환 계층 (프로토콜별)
Adapter = Callable[[dict[str, Any]], "tuple[dict[str, Any], list[dict[str, Any]]]"]
PROTOCOL_ADAPTERS: dict[str, Adapter] = {}


def register_adapter(schema: str, fn: Adapter) -> None:
    """Connect 프로토콜이 정해지면 여기에 (schema 이름 → 변환 함수) 를 등록한다.

    변환 함수는 원문 본문을 받아 (device, providers) 를 돌려준다.
    device: {"id", "name", "os", "connect_version"} (없는 값은 생략 가능)
    providers: normalize() 가 받는 dict 목록 (계약안 2장 필드)
    """
    PROTOCOL_ADAPTERS[schema] = fn


def adapt_provider_status_v0(body: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """schema "rdax.provider-status/0": worker/provider_status.py --json 출력을 그대로 감싼 형태.

    {"schema": "rdax.provider-status/0", "device": {...}, "providers": [check_all() 결과]}
    """
    providers = body.get("providers")
    if not isinstance(providers, list):
        raise ProtocolError("providers 목록이 필요합니다.")
    device = body.get("device") if isinstance(body.get("device"), dict) else {}
    return device, providers


register_adapter("rdax.provider-status/0", adapt_provider_status_v0)


def adapt_windows(body: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    providers = {"codex": "codex", "claude": "claude", "agy": "antigravity", "gemini": "gemini_cli"}
    name, status = body.get("provider"), body.get("status")
    if not isinstance(name, str) or name not in providers or status not in ("installed", "authenticated", "unknown", "not_found"):
        raise ProtocolError("지원되지 않는 상태입니다.")
    if status == "authenticated" and name not in ("codex", "claude") and not (name == "agy" and body.get("schema") == "rdax.windows/0.11"):
        raise ProtocolError("로그인 확인을 지원하지 않습니다.")
    state = {"authenticated": "signed_in", "unknown": "error"}.get(status, "unknown")
    device = body.get("device")
    if not isinstance(device, dict) or not device.get("id"):
        raise ProtocolError("기기 등록이 필요합니다.")
    return {"id": device["id"], "os": "Windows"}, [
        {"provider": providers[name], "installed": status != "not_found", "auth": {"state": state}}]


register_adapter("rdax.windows/0.5", adapt_windows)
register_adapter("rdax.windows/0.11", adapt_windows)


def parse_report(body: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not isinstance(body, dict):
        raise ProtocolError("JSON 객체가 필요합니다.")
    schema = str(body.get("schema") or "")
    fn = PROTOCOL_ADAPTERS.get(schema)
    if fn is None:
        raise ProtocolError(f"지원하지 않는 형식입니다: {schema[:40] or '(없음)'}. 지원: {', '.join(sorted(PROTOCOL_ADAPTERS))}")
    device, items = fn(body)
    device_id = str(device.get("id") or "default")
    if not _DEVICE_ID.fullmatch(device_id):
        raise ProtocolError("기기 ID 형식이 올바르지 않습니다.")
    clean_device = {"id": device_id, "name": _clean_text(device.get("name"), 60),
                    "os": _clean_text(device.get("os"), 60), "connect_version": _clean_text(device.get("connect_version"), 30)}
    seen: dict[str, dict[str, Any]] = {}
    for item in items[: len(PROVIDERS) * 2]:
        if isinstance(item, dict):
            st = normalize(item)
            seen[st["provider"]] = st
    if not seen:
        raise ProtocolError("공급자 상태가 하나도 없습니다.")
    return clean_device, list(seen.values())


# ------------------------------------------------------------------ ③ 저장
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS connect_provider_status (
    user_email      TEXT NOT NULL,
    device_id       TEXT NOT NULL,
    provider        TEXT NOT NULL,
    status_json     TEXT NOT NULL,
    device_json     TEXT NOT NULL DEFAULT '{}',
    checked_at      TEXT NOT NULL,
    received_at     TEXT NOT NULL,
    last_success_at TEXT,
    PRIMARY KEY (user_email, device_id, provider)
)
"""


class ConnectStatusStore:
    """처음 쓸 때 연결하고 표를 만든다. 기능 플래그가 꺼져 있으면 DB 를 전혀 건드리지 않는다."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        self._db: Any = None

    @property
    def _conn(self) -> Any:
        with self._lock:
            if self._db is None:
                self._db = db_connect(self.db_path)
                with self._db:
                    self._db.execute(SCHEMA_SQL)
            return self._db

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    @retry_locked
    def save(self, email: str, device: dict[str, Any], statuses: list[dict[str, Any]]) -> None:
        email = (email or "").lower()
        received = now_iso()
        with self._lock, self._conn:
            for st in statuses:
                self._conn.execute(
                    "INSERT INTO connect_provider_status(user_email, device_id, provider, status_json, device_json, "
                    "checked_at, received_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(user_email, device_id, provider) DO UPDATE SET status_json = excluded.status_json, "
                    "device_json = excluded.device_json, checked_at = excluded.checked_at, received_at = excluded.received_at",
                    (email, device["id"], st["provider"], json.dumps(st, ensure_ascii=False),
                     json.dumps(device, ensure_ascii=False), st["checked_at"], received))

    @retry_locked
    def record_success(self, email: str, provider: str, device_id: str = "default", at: Optional[str] = None) -> None:
        """실제 작업이 그 공급자로 성공했을 때 호출한다 (점검 성공과 구분). 아직 엔진에 연결하지 않았다."""
        with self._lock, self._conn:
            self._conn.execute("UPDATE connect_provider_status SET last_success_at = ? "
                               "WHERE user_email = ? AND device_id = ? AND provider = ?",
                               (at or now_iso(), (email or "").lower(), device_id, provider))

    def rows(self, email: Optional[str] = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM connect_provider_status"
        args: tuple[Any, ...] = ()
        if email is not None:
            sql += " WHERE user_email = ?"
            args = ((email or "").lower(),)
        with self._lock:
            found = self._conn.execute(sql + " ORDER BY user_email, device_id, provider", args).fetchall()
        return [dict(r) for r in found]


def view(row: dict[str, Any], allowed: set[str], *, admin: bool) -> dict[str, Any]:
    """저장된 행 → 화면용. 허용 정책은 조회 시점 기준으로 다시 적용한다 (정책 변경이 바로 보이도록)."""
    st = apply_policy(json.loads(row["status_json"]), allowed)
    st.update(received_at=row["received_at"], last_success_at=row.get("last_success_at"),
              device=json.loads(row.get("device_json") or "{}"))
    if admin:  # 계약안 5장: 관리자에게는 요금제 값·한도를 기본으로 보이지 않는다 (합의 전까지 보수적으로)
        st = {k: st[k] for k in ADMIN_FIELDS} | {"device": st["device"], "user_email": row["user_email"]}
    return st


def summary(views: list[dict[str, Any]]) -> dict[str, Any]:
    return {"providers": len(views), "usable": sum(1 for v in views if v["usable"]),
            "attention": sum(1 for v in views if v["allowed"] and not v["usable"])}


# ------------------------------------------------------------------ API
def register_routes(app: Any, *, store: ConnectStatusStore, me_or_403: Callable[[Any], tuple[Any, str]],
                    device_identity: Callable[[Any], str], admin_dep: Any, audit: Any = None, policy: Callable = None) -> None:
    """FastAPI 라우트 세 개. 기능 플래그가 꺼져 있으면 모두 404 (존재를 드러내지 않는다)."""
    def effective(email):
        return policy(email) if policy else allowed_providers()

    def flag() -> None:
        if not enabled():
            raise HTTPException(404, "Not Found")

    @app.post("/api/connect/provider-status", dependencies=[Depends(flag)])
    async def connect_report(request: Request) -> dict[str, Any]:
        email = device_identity(request)
        try:
            body = await request.json()
        except ValueError as exc:
            raise HTTPException(400, "JSON 본문이 필요합니다.") from exc
        try:
            device, statuses = parse_report(body)
        except ProtocolError as exc:
            raise HTTPException(400, str(exc)) from exc
        if device["id"].startswith("pc-registered-"):
            raise HTTPException(400, "등록 기기 전용 ID입니다.")
        store.save(email, device, statuses)
        if audit is not None:
            audit.info("%s | Connect 공급자 상태 수신 | %s | %d건", email, device["id"], len(statuses))
        allowed = effective(email)
        return {"ok": True, "device_id": device["id"],
                "providers": [apply_policy(s, allowed) for s in statuses]}

    @app.get("/api/me/connect/providers", dependencies=[Depends(flag)])
    async def my_connect_providers(request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        allowed = effective(email)
        views = [view(r, allowed, admin=False) for r in store.rows(email)]
        return {"enabled": True, "allowed_providers": sorted(allowed), "items": views, "summary": summary(views)}

    @app.get("/api/admin/connect/providers", dependencies=[Depends(flag), Depends(admin_dep)])
    async def admin_connect_providers() -> dict[str, Any]:
        allowed = allowed_providers()
        views = [view(r, effective(r["user_email"]), admin=True) for r in store.rows()]
        return {"enabled": True, "allowed_providers": sorted(allowed), "items": views, "summary": summary(views)}
