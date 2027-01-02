"""Account-bound Connect presence. These credentials never authorize worker jobs or MCP."""
from __future__ import annotations

from contextlib import closing
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import os
import secrets
import time
from urllib.parse import urlsplit
from zipfile import ZipFile, ZIP_DEFLATED

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .db_utils import connect, db_transaction
from .versions import CONNECT
from . import connect_status
from .connect_jobs import AUTO_ROUTE, PC_RECONNECT_REQUIRED, install_jobs
from .provider_admin import install_provider_admin

PAIR_TTL = 300
OFFLINE_AFTER = 90
DEVICE_TTL = 90 * 86400
ROOT = Path(__file__).resolve().parents[1] / "connect" / "windows"


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def connect_origin(ws_url: str) -> str:
    try:
        url = urlsplit(ws_url)
        if not url.hostname or url.username is not None or url.port == 0:
            return ""
    except ValueError:
        return ""
    if url.scheme == "wss":
        return "https://" + url.netloc
    if url.scheme == "ws" and url.hostname in ("localhost", "127.0.0.1", "::1"):
        return "http://" + url.netloc
    return ""


def update_source() -> bytes:
    """Connect.cs for the current release, compiled on the PC by the self-updater (same as Install.cmd)."""
    text = (ROOT / "Connect.cs").read_text(encoding="utf-8").replace("__CONNECT_VERSION__", CONNECT)
    return text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8")


def update_package(setup: bytes | None) -> tuple[str, bytes]:
    """The signed setup EXE when the operator pinned one, otherwise the source package."""
    return ("setup", setup) if setup else ("source", update_source())


def installer(origin: str) -> bytes:
    data = BytesIO()
    with ZipFile(data, "w", compression=ZIP_DEFLATED) as archive:
        for name in ("Install.cmd", "Connect.cs"):
            text = (ROOT / name).read_text(encoding="utf-8").replace("__CONNECT_VERSION__", CONNECT)
            archive.writestr(name, text.replace("\n", "\r\n").encode("utf-8"))
        archive.writestr("server.txt", origin.encode("utf-8"))
    return data.getvalue()


class DeviceInfo(BaseModel):
    hostname: str = Field(min_length=1, max_length=64, pattern=r"^[\w.\-]+$")
    version: str = Field(max_length=32, pattern=r"^\d+\.\d+\.\d+$")


def bearer(request: Request) -> str:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not value or len(value) > 128:
        raise HTTPException(401, "Connect 인증 정보가 필요합니다.")
    return value


def approved_setup() -> bytes | None:
    """Serve only an operator-pinned artifact for the current version."""
    expected = os.environ.get("CONNECT_SETUP_SHA256", "").strip().lower()
    if len(expected) != 64:
        return None
    try:
        data = (ROOT / "release" / f"RD-AX-Connect-{CONNECT}-Setup.exe").read_bytes()
    except OSError:
        return None
    return data if data.startswith(b"MZ") and sha256(data).hexdigest() == expected else None


def install_connect_routes(app, settings, me_or_403, allowed, rate_limited, engine, need, audit, file_access=None):
    from . import tool_roundtrip
    db = settings.db_path
    dashboard = settings.public_url.rstrip("/")
    setup = approved_setup()

    def client_info():
        return {"latest": CONNECT, "dashboard": dashboard, "reporting": connect_status.enabled()}

    origin = connect_origin(settings.worker_ws_url)
    with closing(connect(db)) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS connect_pairs(
                email TEXT PRIMARY KEY, code_hash TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS connect_devices(
                id TEXT PRIMARY KEY, email TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE,
                hostname TEXT NOT NULL, version TEXT NOT NULL, expires INTEGER NOT NULL, seen INTEGER NOT NULL);
            CREATE INDEX IF NOT EXISTS connect_owner ON connect_devices(email);
            CREATE TRIGGER IF NOT EXISTS connect_on_deactivate AFTER UPDATE OF is_active ON users
            WHEN NEW.is_active=0 BEGIN
                DELETE FROM connect_pairs WHERE email=lower(OLD.email);
                DELETE FROM connect_devices WHERE email=lower(OLD.email);
            END;
            CREATE TRIGGER IF NOT EXISTS connect_on_delete AFTER DELETE ON users BEGIN
                DELETE FROM connect_pairs WHERE email=lower(OLD.email);
                DELETE FROM connect_devices WHERE email=lower(OLD.email);
            END;
        """)

    def owner(request: Request) -> str:
        _, email = me_or_403(request)
        if not allowed(email):
            raise HTTPException(403, "등록된 팀원 계정으로 로그인해 주세요.")
        return email.lower()

    @app.get("/api/me/connect")
    def devices(request: Request, response: Response):
        email = owner(request)
        response.headers["Cache-Control"] = "no-store"
        now = int(time.time())
        with closing(connect(db)) as conn:
            rows = conn.execute("SELECT id, hostname, version, seen, expires, enabled AS ax_consent, "
                                "COALESCE(last_success, 0) AS last_used "
                                "FROM connect_devices LEFT JOIN connect_consent ON connect_consent.device=id "
                                "LEFT JOIN device_success ON device_success.device=id "
                                "WHERE email=? AND expires>? ORDER BY seen DESC", (email, now)).fetchall()
            approvals = {r["id"]: jobs.approvals(conn, r["id"]) for r in rows}
            pair = conn.execute("SELECT expires FROM connect_pairs WHERE email=?", (email,)).fetchone()
        route = prefs.selected_pc(email)
        reconnect = route == PC_RECONNECT_REQUIRED
        logins = jobs.ai.device_accounts(email)
        return {"route": "" if reconnect else route, "route_requires_pc": reconnect, "auto_route": route == AUTO_ROUTE,
                "claude_allowed": prefs.allowed(email, "claude"), "agy_allowed": prefs.allowed(email, "agy"),
                "agy_availability": prefs.agy_availability(email),
                "install_allowed": prefs.install_policy(email),
                "checks": jobs.checks(email), "accounts": jobs.ai.accounts(email), "models": jobs.ai.models(email),
                "model_options": jobs.ai.options(email), "priority": jobs.ai.priority(email),
                "version": CONNECT, "setup": bool(setup), "reporting": connect_status.enabled(), "server": origin, "codex_allowed": prefs.allowed(email, "codex"), "pending": bool(pair and pair[0] > now),
                "devices": [{**dict(r), "ax_consent": None if r["ax_consent"] is None else bool(r["ax_consent"]),
                             "approval": approvals[r["id"]], "accounts": logins.get(r["id"], {}),
                             "job": jobs.status(r["id"]), "online": now - r["seen"] < OFFLINE_AFTER,
                             "logins": {p: v["logged_in"] for p, v in logins.get(r["id"], {}).items()}} for r in rows]}

    @app.get("/api/me/connect/setup")
    def download_setup(request: Request):
        owner(request)
        if not setup:
            raise HTTPException(404, "승인된 설치 파일이 없습니다.")
        return Response(setup, media_type="application/octet-stream", headers={
            "Content-Disposition": f'attachment; filename="RD-AX-Connect-{CONNECT}-Setup.exe"',
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @app.get("/api/me/connect/download")
    def package(request: Request):
        owner(request)
        if not origin:
            raise HTTPException(503, "PUBLIC_WORKER_URL에 보안 연결 주소를 설정해 주세요.")
        return Response(installer(origin), media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="RD-AX-Connect-{CONNECT}-Windows.zip"',
            "Cache-Control": "no-store",
        })

    @app.post("/api/me/connect/pair", dependencies=[Depends(rate_limited)])
    def issue(request: Request, response: Response):
        email = owner(request)
        if not origin:
            raise HTTPException(503, "Connect 서버 주소를 확인해 주세요.")
        now = int(time.time())
        code = secrets.token_hex(10).upper()
        with closing(connect(db)) as conn, db_transaction(conn):
            conn.execute("DELETE FROM connect_pairs WHERE expires<=?", (now,))
            conn.execute("DELETE FROM connect_devices WHERE expires<=?", (now,))
            conn.execute("INSERT OR REPLACE INTO connect_pairs VALUES (?,?,?)", (email, digest(code), now + PAIR_TTL))
        response.headers["Cache-Control"] = "no-store"
        return {"code": code, "expires_in": PAIR_TTL}

    @app.delete("/api/me/connect/pair")
    def cancel_pair(request: Request):
        email = owner(request)
        with closing(connect(db)) as conn, conn:
            conn.execute("DELETE FROM connect_pairs WHERE email=?", (email,))
        return {"ok": True}

    def delete_device(conn, email, device_id):
        if not conn.execute("DELETE FROM connect_devices WHERE id=? AND email=?", (device_id, email)).rowcount:
            raise HTTPException(404, "등록된 기기를 찾을 수 없습니다.")
        conn.execute("DELETE FROM connect_pairs WHERE email=? AND "
                     "NOT EXISTS (SELECT 1 FROM connect_devices WHERE email=? AND expires>?)",
                     (email, email, int(time.time())))

    @app.delete("/api/me/connect/devices/{device_id}")
    def revoke(device_id: str, request: Request):
        email = owner(request)
        with jobs.lock:
            with closing(connect(db)) as conn, conn:
                delete_device(conn, email, device_id)
            jobs.forget(device_id)
        return {"ok": True}

    @app.post("/api/worker/connect/claim", dependencies=[Depends(rate_limited)])
    def claim(info: DeviceInfo, request: Request, response: Response):
        code = bearer(request)
        token = "rdc_" + secrets.token_urlsafe(32)
        with closing(connect(db)) as conn, db_transaction(conn):
            now = int(time.time())
            row = conn.execute("SELECT email FROM connect_pairs WHERE code_hash=? AND expires>?",
                               (digest(code), now)).fetchone()
            if not row or not allowed(row["email"]):
                raise HTTPException(401, "연결 코드가 만료되었거나 올바르지 않습니다.")
            email = row["email"]
            conn.execute("DELETE FROM connect_pairs WHERE email=?", (email,))
            conn.execute("INSERT INTO connect_devices VALUES (?,?,?,?,?,?,?)",
                         (secrets.token_hex(16), email, digest(token), info.hostname,
                          info.version, now + DEVICE_TTL, now))
        response.headers["Cache-Control"] = "no-store"
        return {**client_info(), "email": email, "token": token}

    def identify(conn, request: Request):
        token = bearer(request)
        row = conn.execute("SELECT email, id, version FROM connect_devices WHERE token_hash=? AND expires>?",
                           (digest(token), int(time.time()))).fetchone()
        if not row or not allowed(row["email"]):
            raise HTTPException(401, "등록이 만료되거나 해제되었습니다.")
        return row

    @app.post("/api/worker/connect/ping")
    def ping(info: DeviceInfo, request: Request):
        with closing(connect(db)) as conn:
            row = identify(conn, request)
            with conn:
                updated = conn.execute("UPDATE connect_devices SET seen=?, hostname=?, version=? WHERE id=?",
                                       (int(time.time()), info.hostname, info.version, row["id"]))
                if not updated.rowcount:
                    raise HTTPException(401, "등록이 해제되었습니다.")
        with jobs.lock:
            job = jobs.current(row["id"])
            ready = job and job.state == "pending" and prefs.allowed(row["email"], job.provider)
        flash = getattr(app.state, "fw_flash", None)
        # Connect 0.9 는 kind 를 보고 계정 작업은 바로, 질문은 승인 창을 띄워 처리한다
        return {**client_info(), "tool_roundtrip": tool_roundtrip.enabled(), "agy_allowed": prefs.allowed(row["email"], "agy"),
                "flash": bool(flash and flash.ready_for(row["id"])),  # Connect 0.15: 이 PC에 보드 기록 요청이 있을 때만
                "install_allowed": prefs.install_policy(row["email"]), "email": row["email"], "job": job.id if ready else None,
                "kind": job.kind if ready else None, "provider": job.provider if ready else None,
                "ax": bool(ready and job.ax), "auto": bool(ready and job.auto)}

    package_kind, package = update_package(setup)
    package_hash = sha256(package).hexdigest()

    @app.post("/api/worker/connect/update")
    def update_manifest(request: Request, response: Response):
        """Connect 0.8+: tray 「업데이트 확인」. Hash and size are checked by the PC before replacing itself."""
        response.headers["Cache-Control"] = "no-store"
        with closing(connect(db)) as conn:
            row = identify(conn, request)
        return {**client_info(), "email": row["email"], "package": package_kind,
                "sha256": package_hash, "size": len(package)}

    @app.post("/api/worker/connect/update/file")
    def update_file(request: Request):
        with closing(connect(db)) as conn:
            identify(conn, request)
        return Response(package, media_type="application/octet-stream", headers={
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "X-Connect-Version": CONNECT, "X-Connect-Package": package_kind})

    @app.post("/api/worker/connect/disconnect")
    def disconnect(request: Request):
        with jobs.lock:
            with closing(connect(db)) as conn, conn:
                row = identify(conn, request)
                delete_device(conn, row["email"], row["id"])
            jobs.forget(row["id"])
        return {"ok": True}

    prefs = engine.workers.prefs
    if file_access:
        tool_roundtrip.install(app,settings,owner,identify,*file_access,need,rate_limited,prefs,OFFLINE_AFTER)
    install_provider_admin(app, engine, need, identify, audit, allowed, OFFLINE_AFTER)
    jobs, engine.llm.connect_run = install_jobs(app, db, owner, identify, rate_limited, OFFLINE_AFTER, prefs, allowed,
                                                notify=engine.events.broadcast)
    engine.connect_route_status = jobs.route_status  # Platform 4.86.0: 개인방 내 AI 경로 판정 (5.0 단위 06)
    engine.connect_thumbnail_available = jobs.thumbnail_available
    engine.connect_thumbnail_run = jobs.run_thumbnail
    engine.llm.connect_proactive = jobs.try_run_proactive  # 4.2.0: 능동형 코파일럿 유휴 추론 슬롯 (공용 API 폴백 없음)
    engine.connect_scheduled = jobs.try_run_scheduled  # Engine 4.13.0: 주간보고 예약 작성 (본인 PC · 본인 구독만)
    hosted = getattr(engine, "hosted_cli", None)
    if hosted is not None:  # Platform 1.9.0: 서버 GPT 로그인 실행에도 같은 모델 · 노력 정도
        hosted.model_pref = lambda email: jobs.ai.model(email, "codex")
    return identify  # Platform 4.63.0: 보드 기록 주소도 같은 기기 토큰 검사를 쓴다
