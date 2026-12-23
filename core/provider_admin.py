"""Team subscription policy and device-reported diagnostics. No credential or prompt fields."""
from contextlib import closing
import time
import os
import json
from datetime import datetime
from typing import Literal

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, StrictBool

from .change_log import switched
from .db_utils import connect
from . import connect_status as cs
from .versions import CONNECT

Provider = Literal["codex", "gemini", "claude", "agy"]
PROVIDER_NAMES = {"codex": "GPT", "claude": "Claude", "agy": "Gemini", "gemini": "Gemini (서버)"}


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Provider
    status: Literal["installed", "authenticated", "unknown", "not_found"]


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allowed: StrictBool
    install: StrictBool | None = None


def install_provider_admin(app, engine, need, identify, audit, eligible, offline_after):
    db = engine.settings.db_path
    prefs = engine.workers.prefs
    admin = [Depends(need("manage_users_permissions"))]
    with closing(connect(db)) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS device_success(
                device TEXT PRIMARY KEY, last_success INTEGER NOT NULL);
            CREATE TRIGGER IF NOT EXISTS clear_device_success AFTER DELETE ON connect_devices
            BEGIN DELETE FROM device_success WHERE device=OLD.id; END;
        """)

    @app.post("/api/worker/connect/report")
    def report(data: Report, request: Request):
        if not cs.enabled():
            raise HTTPException(404, "상태 공유가 꺼져 있습니다.")
        if data.provider == "gemini" and data.status == "authenticated":
            raise HTTPException(422, "설치 상태만 확인할 수 있습니다.")
        with closing(connect(db)) as conn:
            row = identify(conn, request)
            if data.provider == "agy" and data.status == "authenticated" and not prefs.allowed(row["email"], "agy"):
                raise HTTPException(422, "개인 Gemini 사용이 허용되지 않았습니다.")
            device, statuses = cs.parse_report({"schema": "rdax.windows/0.11",
                                               "device": {"id": "pc-registered-" + row["id"]},
                                               **data.model_dump()})
            store = app.state.connect_status
            store.save(row["email"], device, statuses)
            with conn:
                conn.execute("""CREATE TRIGGER IF NOT EXISTS clear_pc_status AFTER DELETE ON connect_devices
                    BEGIN DELETE FROM connect_provider_status WHERE device_id='pc-registered-'||OLD.id; END""")
                conn.execute("""DELETE FROM connect_provider_status WHERE device_id=? AND
                    NOT EXISTS (SELECT 1 FROM connect_devices WHERE id=?)""", (device["id"], row["id"]))
        return {"ok": True}

    @app.put("/api/admin/providers/{email}/{provider}", dependencies=admin)
    def policy(email: str, provider: Provider, body: Policy, request: Request):
        email = email.lower().strip()
        if not engine.ops.get_user(email) and email not in engine.settings.lead_emails:
            raise HTTPException(404, "등록된 팀원이 아닙니다.")
        if provider == "agy" and (body.allowed or body.install) and os.getenv("RDAX_AGY_TERMS_CONFIRMED") != "1":
            raise HTTPException(409, "Antigravity 약관 검토와 서버 설정이 필요합니다.")
        before = prefs.allowed(email, provider), prefs.install_policy(email).get(provider)
        if body.install is not None:
            if provider == "gemini":
                raise HTTPException(400, "서버용 Gemini CLI는 PC 설치 대상이 아닙니다.")
            prefs.set_install(email, provider, body.install)
        prefs.set_allowed(email, provider, body.allowed)
        audit(request, "개인 구독 권한 변경", "", f"{email} {provider} allowed={body.allowed} install={body.install}")
        changes = [*switched("사용", before[0], prefs.allowed(email, provider)),
                   *switched("PC 자동 설치", before[1], prefs.install_policy(email).get(provider))]
        if changes:
            engine.changes.record(area="team", entity="ai_access", label="개인 AI 권한", action="update", changes=changes,
                                  title=f"{engine.changes.name_of(email)} · {PROVIDER_NAMES[provider]}", need="manage_users_permissions")
        return {"allowed": body.allowed}

    @app.get("/api/admin/providers", dependencies=admin)
    def overview(response: Response):
        response.headers["Cache-Control"] = "no-store"
        now = int(time.time())
        people = {u["email"]: u["display_name"] for u in engine.ops.list_users() if u["is_active"]}
        for email in engine.settings.lead_emails:
            if eligible(email):
                people.setdefault(email, email.split("@")[0])
        devices = {}
        with closing(connect(db)) as conn:
            rows = conn.execute("""
                SELECT d.email,d.id,d.hostname,d.version,d.seen,s.last_success
                FROM connect_devices d
                LEFT JOIN device_success s ON d.id=s.device
                WHERE d.expires>? ORDER BY d.seen DESC""", (now,))
            for row in rows:
                device = devices.setdefault(row["email"], {}).setdefault(row["id"], {
                    "hostname": row["hostname"], "version": row["version"], "seen": row["seen"],
                    "online": now - row["seen"] < offline_after, "reports": {},
                    "last_success": row["last_success"]})
        if cs.enabled():
            for row in app.state.connect_status.rows():
                if not row["device_id"].startswith("pc-registered-"):
                    continue
                device = devices.get(row["user_email"], {}).get(row["device_id"][14:])
                if device is None:
                    continue
                st = json.loads(row["status_json"])
                name = {"gemini_cli": "gemini", "antigravity": "agy"}.get(row["provider"], row["provider"])
                status = {"signed_in": "authenticated", "error": "unknown"}.get(st["auth_state"], "installed")
                device["reports"][name] = {"status": status if st["installed"] else "not_found",
                                           "checked": int(datetime.fromisoformat(row["received_at"]).timestamp())}
        members = []
        for email, name in people.items():
            hosted = engine.hosted_cli.profiles(email)
            members.append({
                "email": email, "name": name, "eligible": eligible(email),
                "devices": list(devices.get(email, {}).values()),
                "hosted": [{key: p[key] for key in ("engine", "installed", "status", "last_verified_at", "last_used_at")}
                           for p in hosted],
                "policy": {p: prefs.allowed(email, p) for p in ("codex", "gemini", "claude", "agy")},
                "install": prefs.install_policy(email),
                "enabled": bool(prefs.get(email)["enabled"]),
            })
        return {"members": members, "version": CONNECT, "hosted_enabled": engine.hosted_cli.enabled}
