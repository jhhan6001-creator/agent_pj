"""v0.5: 127.0.0.1 고정, Cloudflare Access 검증, Rate Limit, /health, supervisor, PowerPoint 정리, 작업 스케줄러."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from core.api_server import create_app
from core.versions import CURRENT
from core.config import load_settings
from core.ppt_watch import mark_was_running, render_marker, stale_markers
from core.security import AccessJWTVerifier, RateLimiter
from scripts.supervisor import ManagedProcess, PowerPointJanitor, SingleInstance, Supervisor

from .conftest import make_engine
from .test_v04 import POC_MSG, FakeSlack, _wait

ROOT = Path(__file__).resolve().parent.parent
TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD = {**TUNNEL, "Cf-Access-Authenticated-User-Email": "lead@example.com"}


# ------------------------------------------------------------------ 바인딩 고정
def test_hosts_forced_to_loopback(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("", encoding="utf-8")
    monkeypatch.setenv("DASHBOARD_HOST", "0.0.0.0")
    monkeypatch.setenv("MCP_HOST", "0.0.0.0")
    monkeypatch.delenv("ALLOW_EXTERNAL_BIND", raising=False)
    s = load_settings(env)
    assert s.dashboard_host == "127.0.0.1" and s.mcp_host == "127.0.0.1"
    monkeypatch.setenv("ALLOW_EXTERNAL_BIND", "1")
    assert load_settings(env).dashboard_host == "0.0.0.0"
    monkeypatch.setenv("REQUIRE_CF_ACCESS", "true")
    monkeypatch.setenv("CF_ACCESS_TEAM_DOMAIN", "https://team.cloudflareaccess.com/")
    s = load_settings(env)
    assert s.require_cf_access and s.cf_access_team_domain == "team.cloudflareaccess.com"


# ------------------------------------------------------------------ /health + Cloudflare Access
def test_health_endpoint(settings):
    with TestClient(create_app(make_engine(settings), FakeSlack())) as client:
        h = client.get("/health").json()
        assert h["status"] == "ok" and h["version"] == CURRENT.platform_version
        assert CURRENT.model_dump().items() <= h.items()
        assert CURRENT.model_dump().items() <= client.get("/api/health").json().items()
        assert h["mcp_ports"] == list(range(8001, 8009))  # v0.61: rag_admin 통합 → 8001~8008
        assert h["slack_connected"] is True and isinstance(h["uptime_sec"], int)
    with TestClient(create_app(make_engine(settings))) as client:
        assert client.get("/health").json()["slack_connected"] is False


def test_cf_access_required(settings):
    settings.require_cf_access = True
    app = create_app(make_engine(settings))
    with TestClient(app) as client:
        # 이 PC 에서 직접 접속 → 우회 허용
        assert client.get("/api/projects").status_code == 200
        assert client.get("/api/me").json()["local"] is True
        # 터널 경유인데 Access 이메일 없음 → 거부 (API, 정적 파일, 화면 모두)
        assert client.get("/api/projects", headers=TUNNEL).status_code == 403
        assert client.get("/", headers=TUNNEL).status_code == 403
        assert "Cloudflare Access" in client.get("/api/projects", headers=TUNNEL).json()["detail"]
        # 헬스체크는 항상 열림
        assert client.get("/health", headers=TUNNEL).status_code == 200
        # Access 로그인한 사용자 → 허용 + 이메일 확인
        assert client.get("/api/projects", headers=LEAD).status_code == 200
        assert client.get("/api/me", headers=LEAD).json() == {"email": "lead@example.com", "local": False,
                                                             "cf_access_required": True}
        # WebSocket 도 같은 규칙
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws/events", headers=TUNNEL) as ws:
                ws.receive_json()
        with client.websocket_connect("/ws/events", headers=LEAD) as ws:
            assert ws.receive_json()["type"] == "hello"
    # 다른 PC(사내망)에서 직접 들어온 요청도 이메일 없으면 거부
    with TestClient(app, client=("10.0.0.5", 5555)) as remote:
        assert remote.get("/api/projects").status_code == 403


def test_cf_access_off_allows_tunnel(settings):
    with TestClient(create_app(make_engine(settings))) as client:
        assert client.get("/api/projects", headers=TUNNEL).status_code == 200


def test_cf_access_jwt_verification():
    jwt = pytest.importorskip("jwt")
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    v = AccessJWTVerifier("team.cloudflareaccess.com", "aud-123")

    class FakeJwks:
        def get_signing_key_from_jwt(self, token):
            return type("K", (), {"key": key.public_key()})()

    v._client = FakeJwks()
    claims = {"email": "lead@example.com", "aud": ["aud-123"], "iss": "https://team.cloudflareaccess.com",
              "exp": int(time.time()) + 60}
    assert v.verify_sync(jwt.encode(claims, key, algorithm="RS256")) == "lead@example.com"
    assert v.verify_sync(jwt.encode({**claims, "aud": ["other"]}, key, algorithm="RS256")) is None
    assert v.verify_sync("garbage") is None


# ------------------------------------------------------------------ Rate Limit
def test_rate_limiter_window():
    now = [0.0]
    rl = RateLimiter(2, 60, clock=lambda: now[0])
    assert rl.check("a")[0] and rl.check("a")[0]
    ok, retry = rl.check("a")
    assert not ok and 1 <= retry <= 61
    assert rl.check("b")[0]  # 사용자별로 따로 센다
    now[0] = 61
    assert rl.check("a")[0]
    assert RateLimiter(0).check("x") == (True, 0)


def test_rate_limit_api(settings):
    settings.rate_limit_per_min = 2
    settings.lead_emails = ("lead@example.com", "lead2@example.com")  # v0.6: 재실행은 팀장 권한
    with TestClient(create_app(make_engine(settings))) as client:
        url = "/api/projects/p1/runs/nope/tasks/t1/rerun"
        assert client.post(url, headers=LEAD).status_code == 404
        assert client.post(url, headers=LEAD).status_code == 404
        r = client.post(url, headers=LEAD)
        assert r.status_code == 429 and "분당 2회" in r.json()["detail"]
        # 다른 사용자는 영향 없음 / 조회(GET)는 제한 없음
        other = {**TUNNEL, "Cf-Access-Authenticated-User-Email": "lead2@example.com"}
        assert client.post(url, headers=other).status_code == 404
        assert client.get("/api/projects", headers=LEAD).status_code == 200


def test_approve_slack_audit_with_email(settings):
    settings.require_cf_access = True
    settings.lead_emails = ("lead@example.com",)  # v0.6: 승인은 팀장 권한
    engine = make_engine(settings)
    slack = FakeSlack()
    with TestClient(create_app(engine, slack)) as client:
        client.post("/api/projects/C0999/command", json={"message": POC_MSG}, headers=LEAD)
        _wait(client, "C0999", lambda p: p["signal"] == "gate_waiting" and not p["busy"])
        engine.set_gate_meta("C0999", thread_id="1733.0001", slack_ts="1733.0009")
        with client.websocket_connect("/ws/events", headers=LEAD) as ws:
            assert ws.receive_json()["type"] == "hello"
            assert client.post("/api/projects/C0999/gate/approve", headers=LEAD).status_code == 200
            ev = ws.receive_json()
            assert ev["type"] == "audit" and ev["user"] == "lead@example.com" and ev["action"] == "승인"
        _wait(client, "C0999", lambda p: p["signal"] == "ok" and not p["busy"])
        assert any("🖥️ lead@example.com님이 대시보드에서 승인했습니다" in s[2] for s in slack.sent)


# ------------------------------------------------------------------ supervisor
def _sleeper(tmp_path: Path, name: str, health=None) -> ManagedProcess:
    return ManagedProcess(name, [sys.executable, "-c", "import time; print('hi', flush=True); time.sleep(60)"],
                          health=health, startup_grace_s=0, log_dir=tmp_path)


def test_supervisor_restarts_dead_process(tmp_path):
    p = _sleeper(tmp_path, "core_engine")
    sup = Supervisor([p], restart_delay_s=0.1, log_dir=tmp_path)
    try:
        sup.start_all()
        first = p.proc.pid
        log_file = tmp_path / "core_engine.log"
        deadline = time.time() + 10  # 하위 프로세스 출력이 로그 파일로 옮겨지는지 확인
        while "hi" not in log_file.read_text(encoding="utf-8") and time.time() < deadline:
            time.sleep(0.05)
        p.proc.kill()
        p.proc.wait()
        sup.tick()
        assert p.next_start_at is not None and not p.alive()
        time.sleep(0.15)
        sup.tick()
        assert p.alive() and p.proc.pid != first and p.restarts == 1
        assert (tmp_path / "supervisor_status.json").exists()
    finally:
        sup.stop_all()
    assert not p.alive()
    assert "hi" in log_file.read_text(encoding="utf-8")


def test_supervisor_restarts_after_three_health_failures(tmp_path):
    healthy = [True]
    p = _sleeper(tmp_path, "core_engine", health=lambda: healthy[0])
    sup = Supervisor([p], restart_delay_s=0.1, fail_threshold=3, log_dir=tmp_path)
    try:
        sup.start_all()
        sup.tick()
        assert p.fails == 0 and p.healthy_once
        healthy[0] = False
        sup.tick()
        sup.tick()
        assert p.alive() and p.fails == 2
        sup.tick()  # 3회 연속 실패 → 강제 종료 후 재시작 예약
        assert not p.alive() and p.next_start_at is not None
        healthy[0] = True
        time.sleep(0.15)
        sup.tick()
        assert p.alive() and p.restarts == 1 and p.fails == 0
    finally:
        sup.stop_all()


def test_supervisor_crash_loop_backoff(tmp_path):
    p = ManagedProcess("core_engine", [sys.executable, "-c", "raise SystemExit(2)"], log_dir=tmp_path)
    sup = Supervisor([p], restart_delay_s=5, max_backoff_s=300, log_dir=tmp_path)
    p.start()
    p.proc.wait()
    now = time.time()
    sup.tick(now)
    assert p.last_exit == 2 and p.next_start_at == pytest.approx(now + 5)
    p.quick_crashes = 3
    p.next_start_at = None
    sup.tick(now)
    assert p.next_start_at == pytest.approx(now + 40)
    sup.stop_all()


def test_supervisor_run_stop_file(tmp_path):
    p = _sleeper(tmp_path, "mcp_gateway")
    sup = Supervisor([p], interval_s=0.2, log_dir=tmp_path)
    import threading

    t = threading.Thread(target=sup.run, daemon=True)
    t.start()
    deadline = time.time() + 10
    while not p.alive() and time.time() < deadline:
        time.sleep(0.05)
    assert p.alive()
    sup.stop_file.write_text("1", encoding="utf-8")
    t.join(10)
    assert not t.is_alive() and not p.alive()


def test_single_instance_lock(tmp_path):
    a, b = SingleInstance(tmp_path / "x.lock"), SingleInstance(tmp_path / "x.lock")
    assert a.acquire()
    assert not b.acquire()
    a.release()
    assert b.acquire()
    b.release()


# ------------------------------------------------------------------ PowerPoint 좀비 정리
def test_render_marker_lifecycle(tmp_path):
    with render_marker(tmp_path) as m:
        mark_was_running(m, False)
        files = list((tmp_path / "locks").glob("ppt_render_*.json"))
        assert len(files) == 1 and '"was_running": false' in files[0].read_text(encoding="utf-8")
        assert stale_markers(tmp_path, 300) == []
        assert len(stale_markers(tmp_path, 300, now=time.time() + 301)) == 1
    assert not list((tmp_path / "locks").glob("*.json"))


def test_powerpoint_janitor(tmp_path):
    killed: list[str] = []
    procs = [{"pid": "111", "status": "Unknown"}]
    j = PowerPointJanitor(tmp_path, hang_s=300, lister=lambda: procs, killer=killed.append, alive=lambda pid: True)
    with render_marker(tmp_path) as m:
        mark_was_running(m, True)  # 사용자가 직접 연 PowerPoint 에 붙은 경우 → 건드리지 않음
        assert j.check(time.time() + 400) == []
    with render_marker(tmp_path) as m:
        mark_was_running(m, False)
        assert j.check(time.time() + 10) == []          # 5분 전에는 정리 안 함
        assert j.check(time.time() + 400) == ["111"]    # 5분 넘게 렌더링이 멈춤 → 정리
    # '응답 없음' 이 5분 이상 계속될 때만
    killed.clear()
    procs[:] = [{"pid": "222", "status": "Not Responding"}]
    t0 = time.time()
    assert j.check(t0) == [] and j.check(t0 + 200) == []
    procs[:] = [{"pid": "222", "status": "Running"}]
    assert j.check(t0 + 250) == []  # 회복되면 초기화
    procs[:] = [{"pid": "222", "status": "응답 없음"}]
    assert j.check(t0 + 260) == [] and j.check(t0 + 600) == ["222"]


# ------------------------------------------------------------------ 작업 스케줄러 / 배치
def test_task_scheduler_scripts():
    ps1 = (ROOT / "scripts" / "register_task_scheduler.ps1").read_bytes()
    assert ps1.startswith(b"\xef\xbb\xbf")  # Windows PowerShell 5.1 에서 한글이 깨지지 않도록 BOM
    text = ps1.decode("utf-8-sig")
    for needle in ("RD-AX-Core-24H", "-AtLogOn", 'ExecutionTimeLimit = "PT0S"', "-RestartCount 3",
                   "New-TimeSpan -Minutes 1", "DisallowStartIfOnBatteries = $false", "StopIfGoingOnBatteries = $false",
                   "start_rd_ax_24h.bat", "-LogonType Interactive"):
        assert needle in text, needle
    bat = (ROOT / "scripts" / "start_rd_ax_24h.bat").read_text(encoding="ascii")
    assert "scripts\\supervisor.py" in bat and ".venv\\Scripts\\python.exe" in bat
