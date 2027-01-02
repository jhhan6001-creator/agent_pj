"""Platform 4.93.0: 운영 전환 · 사용자 복구 · 측정 (5.0 설계안 작업 단위 14, ADR 095).

완료 조건: 이전 과제 열람, 새 대화 보존, 구 UI 복귀. 통합개발기준 단위 14 행: 중지 징후 재현 시 해당 경로만 꺼지고 읽기 유지.
계정 · 과제 · 대화는 모두 합성이다. 모델은 모의 LLM 이다."""
from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from core import rollout_audit, rollout_metrics
from core.api_server import create_app
from core.background_jobs import BackgroundJobs
from core.rollout import SIGNALS, SWITCHES, Paused, RolloutStore

from .conftest import make_engine
from .personal_route import use_personal
from .test_platform_4900_share_snapshot import world  # noqa: F401 — 07 의 합성 방 · 답 (단위 08 목적지 관문 시험용)

LEAD, KIM, LEE = "lead@example.com", "kim@example.com", "lee@example.com"
P = "synth-p17"


def H(email: str) -> dict[str, str]:
    return {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": email}


# ================================================================ 저장소 (순수)
@pytest.fixture
def store(tmp_path):
    return RolloutStore(tmp_path / "r.db", environ={})


def test_defaults_on_and_turning_off_needs_a_reason(store):
    assert all(store.state(k) == SWITCHES[k].default for k in SWITCHES)  # 4.100.0: 24 는 시범 명단만에서 시작
    assert [k for k in SWITCHES if SWITCHES[k].default != "on"] == ["history_learning"]
    assert store.allowed("rooms", "") and store.blocked("POST", "/api/me/rooms", KIM) is None
    with pytest.raises(ValueError):
        store.set_state("rooms", "off", by=LEAD, reason=" ")
    with pytest.raises(ValueError):
        store.set_state("rooms", "maybe", by=LEAD, reason="x")
    v = store.set_state("rooms", "off", by=LEAD, reason="합성 시험: 개인방 점검")
    assert v["state"] == "off" and v["changed_by"] == LEAD
    assert store.events()[0]["before"] == "on" and store.events()[0]["after"] == "off"


def test_only_writes_of_that_feature_are_blocked_reads_and_exempt_paths_pass(store):
    store.set_state("rooms", "off", by=LEAD, reason="합성")
    assert store.blocked("POST", "/api/me/rooms", KIM) == "rooms"
    assert store.blocked("DELETE", "/api/me/rooms/r_1", KIM) == "rooms"
    assert store.blocked("POST", "/api/me/room-memories", KIM) == "rooms"
    assert store.blocked("POST", "/api/me/rooms/keep", KIM) == "rooms"
    store.set_state("assets", "off", by=LEAD, reason="합성")
    assert store.blocked("POST", "/api/me/assets", KIM) == "assets" and store.blocked("GET", "/api/me/assets/a_1/file", KIM) is None
    for method, path in (("GET", "/api/me/rooms"), ("GET", "/api/me/rooms/r_1/export"),
                         ("POST", "/api/me/rooms/r_1/read"), ("POST", "/api/me/rooms/r_1/turns/t_1/stop"), ("POST", "/api/me/rooms/preview"),
                         ("POST", "/api/projects/P1/command"), ("PUT", "/api/me/ui-prefs")):
        assert store.blocked(method, path, KIM) is None, (method, path)
    store.set_state("planar", "off", by=LEAD, reason="합성")  # 13 의 평면 검토: 기록 · 재검사 · 결정만 멈추고 보기는 그대로
    for path in ("/api/projects/P1/planar/reviews", "/api/projects/P1/planar/reviews/v1/recheck",
                 "/api/projects/P1/planar/reviews/v1/decisions", "/api/projects/P1/planar/decisions/d1/reapply"):
        assert store.blocked("POST", path, KIM) == "planar", path
    assert store.blocked("POST", "/api/projects/P1/planar/view", KIM) is None
    assert store.blocked("GET", "/api/projects/P1/planar/reviews/v1", KIM) is None


def test_pilot_opens_only_to_the_list_and_env_override_wins(tmp_path):
    s = RolloutStore(tmp_path / "r.db", environ={})
    s.set_pilot([KIM, "  LEE@example.com ", "이상한값"], by=LEAD)
    assert s.pilot() == [KIM, LEE]
    s.set_state("share", "pilot", by=LEAD, reason="소수 공개 16.4 ④")
    assert s.allowed("share", KIM) and not s.allowed("share", LEAD) and not s.allowed("share", "")
    with pytest.raises(ValueError):
        s.set_pilot([f"u{i}@example.com" for i in range(31)], by=LEAD)
    forced = RolloutStore(tmp_path / "r.db", environ={"RDAX_ROLLOUT_OFF": "share, nope"})
    assert forced.state("share") == "off" and forced.switch_view("share")["forced_by_env"]
    assert forced.state("rooms") == "on"


def test_signal_turns_off_only_its_paths(store):
    out = store.report_signal("cross_account", by=LEAD, note="합성 장면 B")
    assert set(out["turned_off"]) == set(SIGNALS["cross_account"].switches)
    untouched = set(SWITCHES) - set(SIGNALS["cross_account"].switches)
    assert all(store.state(k) == "on" for k in untouched)  # 다른 기능 · 읽기는 그대로
    again = store.report_signal("cross_account", by=LEAD)
    assert again["turned_off"] == [] and set(again["already_off"]) == set(SIGNALS["cross_account"].switches)
    assert [e["source"] for e in store.events()] == ["signal"] * len(SIGNALS["cross_account"].switches)
    assert len(store.signals()) == 2


def test_classic_choice_and_forced_classic(store):
    assert store.classic_for(KIM)["classic"] is False
    store.set_ui_choice(KIM, True)
    assert store.classic_for(KIM) == {"classic": True, "forced": False, "why": "", "choice": True}
    store.set_state("new_ui", "pilot", by=LEAD, reason="시범")
    store.set_pilot([KIM], by=LEAD)
    assert store.classic_for(LEE)["forced"] and store.classic_for(LEE)["classic"]
    assert store.classic_for(KIM)["classic"] is True and not store.classic_for(KIM)["forced"]  # 명단 안이면 본인 선택
    store.set_ui_choice(KIM, False)
    assert store.classic_for(KIM)["classic"] is False
    store.set_state("new_ui", "off", by=LEAD, reason="화면 장애")
    assert store.classic_for(KIM)["forced"] and store.for_user(KIM)["paused"] == []  # new_ui 는 화면이라 멈춘 기능 목록에 없다
    assert store.classic_counts() == {"chose_classic": 0, "chose_any": 1}


def test_background_jobs_gate_refuses_before_writing_anything(tmp_path):
    s = RolloutStore(tmp_path / "r.db", environ={})
    bg = BackgroundJobs(db_path=tmp_path / "r.db")
    bg.gate = lambda owner: s.gate("new_delegation", owner)
    s.set_state("new_delegation", "off", by=LEAD, reason="권한 넘는 실행 재현")
    with pytest.raises(Paused) as e:
        bg.start(owner=KIM, project_id="P1", title="[가상] 작업")
    assert e.value.body()["detail"]["switch"] == "new_delegation" and bg.for_owner(KIM) == []
    s.set_state("new_delegation", "on", by=LEAD)
    assert bg.start(owner=KIM, project_id="P1", title="[가상] 작업")["status"] == "running"


# ================================================================ 서버
@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="가상 팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="가상 김", role="member", discipline="hw")
    engine.ops.upsert_user(LEE, display_name="가상 이", role="member", discipline="me")
    engine.bb.get_project(P, "[합성] P17 저전력 구강기기")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        use_personal(engine, c.app)  # 06 뒤 개인방 기본 경로는 내 연결이다. 합성 연결로 답을 받는다
        yield c


def wait_done(c, rid: str, tid: str, who: str) -> dict:
    for _ in range(300):
        t = c.get(f"/api/me/rooms/{rid}/turns/{tid}", headers=H(who)).json()["turn"]
        if t["status"] != "pending":
            return t
        time.sleep(0.02)
    raise AssertionError("답이 끝나지 않았습니다")


def switch(c, key: str, state: str, reason: str = "합성 시험") -> dict:
    r = c.put(f"/api/admin/rollout/switches/{key}", headers=H(LEAD), json={"state": state, "reason": reason})
    assert r.status_code == 200, r.text
    return r.json()


def test_admin_only(client):
    for method, url, body in (("get", "/api/admin/rollout", None), ("put", "/api/admin/rollout/switches/rooms", {"state": "off", "reason": "x"}),
                              ("put", "/api/admin/rollout/pilot", {"emails": []}), ("post", "/api/admin/rollout/signals", {"signal": "cross_account"}),
                              ("get", "/api/admin/rollout/metrics", None), ("get", "/api/admin/rollout/audit", None)):
        r = getattr(client, method)(url, headers=H(KIM), **({"json": body} if body is not None else {}))
        assert r.status_code == 403, (url, r.status_code)
    assert client.engine.rollout.state("rooms") == "on"
    ov = client.get("/api/admin/rollout", headers=H(LEAD)).json()
    assert [s["key"] for s in ov["switches"]] == list(SWITCHES) and len(ov["signals"]) == len(SIGNALS)


def test_new_conversation_kept_through_pause_and_return(client):
    """완료 조건 「새 대화 보존」: 개인방 쓰기를 멈췄다가 켜도 5.0 대화는 그대로 있고, 멈춘 동안 보낸 글은 돌려받는다."""
    c = client
    r = c.post("/api/me/rooms", json={"text": "에자일 뜻이 뭐야?"}, headers={**H(KIM), "X-Request-Id": "rq_keep_000001"}).json()
    rid, tid = r["room"]["room_id"], r["assistant"]["turn_id"]
    wait_done(c, rid, tid, KIM)
    before = c.get(f"/api/me/rooms/{rid}", headers=H(KIM)).json()
    switch(c, "rooms", "off", "초안 유실 점검")
    blocked = c.post(f"/api/me/rooms/{rid}/turns", headers=H(KIM), json={"text": "멈춘 동안 보낸 질문", "parent_id": tid})
    assert blocked.status_code == 423
    d = blocked.json()["detail"]
    assert d["code"] == "paused" and d["switch"] == "rooms" and d["saved"] is False
    assert d["draft"] == {"text": "멈춘 동안 보낸 질문", "parent_id": tid}  # 보낸 내용을 그대로 돌려준다
    assert c.delete(f"/api/me/rooms/{rid}", headers=H(KIM)).status_code == 423  # 지우기도 멈춘다(보존)
    # 읽기 · 찾기 · 내보내기 · 읽음 표시는 그대로
    assert c.get("/api/me/rooms", headers=H(KIM)).json()["rooms"][0]["room_id"] == rid
    assert c.get(f"/api/me/rooms/{rid}", headers=H(KIM)).json() == before
    assert c.get(f"/api/me/rooms/{rid}/export", headers=H(KIM)).status_code == 200
    assert c.post(f"/api/me/rooms/{rid}/read", headers=H(KIM), json={"turn_id": tid}).status_code == 200
    mine = c.get("/api/me/rollout", headers=H(KIM)).json()
    assert [p["key"] for p in mine["paused"]] == ["rooms"] and "reason" not in json.dumps(mine["paused"])
    switch(c, "rooms", "on")
    after = c.get(f"/api/me/rooms/{rid}", headers=H(KIM)).json()
    assert [t["turn_id"] for t in after["turns"]] == [t["turn_id"] for t in before["turns"]]
    assert c.post(f"/api/me/rooms/{rid}/turns", headers=H(KIM), json={"text": "다시 켠 뒤 질문", "parent_id": tid}).status_code == 200
    assert client.engine.rollout.blocked_counts()["rooms"] == 2


def test_pilot_switch_needs_the_account_and_other_users_are_untouched(client):
    c = client
    c.put("/api/admin/rollout/pilot", headers=H(LEAD), json={"emails": [KIM]})
    switch(c, "rooms", "pilot", "소수 공개")
    assert c.post("/api/me/rooms", json={"text": "시범 질문"}, headers=H(KIM)).status_code == 200
    r = c.post("/api/me/rooms", json={"text": "명단 밖 질문"}, headers=H(LEE))
    assert r.status_code == 423 and r.json()["detail"]["draft"] == {"text": "명단 밖 질문"}
    assert c.get("/api/me/rollout", headers=H(LEE)).json()["paused"][0]["pilot_only"] is True
    assert c.get("/api/me/rollout", headers=H(KIM)).json()["paused"] == []


def test_old_ui_return_keeps_data_and_can_come_back(client):
    """완료 조건 「구 UI 복귀」: 이전 화면을 골라도 · 운영자가 5.0 화면을 꺼도 자료는 그대로고, 다시 5.0 으로 돌아온다."""
    c = client
    r = c.post("/api/me/rooms", json={"text": "5.0 에서 만든 대화"}, headers=H(KIM)).json()
    wait_done(c, r["room"]["room_id"], r["assistant"]["turn_id"], KIM)
    rooms = c.get("/api/me/rooms", headers=H(KIM)).json()["rooms"]
    assert c.put("/api/me/rollout/ui", headers=H(KIM), json={"classic": "yes"}).status_code == 400
    me = c.put("/api/me/rollout/ui", headers=H(KIM), json={"classic": True}).json()
    assert me["classic"] and not me["forced"]
    rec = c.get("/api/me/recovery", headers=H(KIM)).json()
    assert rec["rooms"] == 1 and rec["classic"] and rec["projects"] >= 0
    assert c.get("/api/me/rooms", headers=H(KIM)).json()["rooms"] == rooms  # 고르기만, 옮기지 않는다
    assert c.get("/api/me/rollout", headers=H(LEE)).json()["classic"] is False  # 다른 사람 화면은 그대로
    switch(c, "new_ui", "off", "화면 장애")
    forced = c.get("/api/me/rollout", headers=H(LEE)).json()
    assert forced["classic"] and forced["forced"] and forced["why"]
    switch(c, "new_ui", "on")
    back = c.put("/api/me/rollout/ui", headers=H(KIM), json={"classic": False}).json()
    assert back["classic"] is False
    assert c.get("/api/me/rooms", headers=H(KIM)).json()["rooms"] == rooms


def test_keep_old_copilot_conversation_into_one_room(client):
    """16.3 「현재 열어 둔 임시 대화 → 본인이 개인방에 보관」. 같은 요청 번호는 방 하나, 기억을 만들지 않는다."""
    c = client
    turns = [{"role": "user", "text": "기억해: 표에는 단위 열을 넣어"}, {"role": "assistant", "text": "[모의] 알겠습니다."},
             {"role": "system", "text": "무시"}, {"role": "user", "text": "  "}, {"role": "user", "text": "배터리 여유는?"}]
    h = {**H(KIM), "X-Request-Id": "rq_keepconv_0001"}
    r = c.post("/api/me/rooms/keep", headers=h, json={"turns": turns, "title": "P17 대화"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["turns"] == 3 and out["room"]["title"] == "P17 대화" and not out["repeated"]
    again = c.post("/api/me/rooms/keep", headers=h, json={"turns": turns, "title": "P17 대화"}).json()
    assert again["repeated"] and again["room"]["room_id"] == out["room"]["room_id"]
    room = c.get(f"/api/me/rooms/{out['room']['room_id']}", headers=H(KIM)).json()
    assert [t["role"] for t in room["turns"]] == ["user", "assistant", "user"]
    assert all(t["status"] == "done" for t in room["turns"])
    assert c.get("/api/me/room-memories", headers=H(KIM)).json()["memories"] == []  # 보관은 기억을 만들지 않는다
    assert c.get("/api/me/rooms", headers=H(LEE)).json()["rooms"] == []
    assert c.post("/api/me/rooms/keep", headers=H(KIM), json={"turns": [{"role": "assistant", "text": "답만"}]}).status_code == 400
    switch(c, "rooms", "off", "점검")
    blocked = c.post("/api/me/rooms/keep", headers=H(KIM), json={"turns": turns[:1]})
    assert blocked.status_code == 423 and blocked.json()["detail"]["draft"]["turns"] == turns[:1]


def test_new_delegation_off_refuses_before_any_record_and_reads_stay(client):
    c = client
    switch(c, "new_delegation", "off", "권한 넘는 실행")
    dialog = c.engine.dialog.list(P)
    r = c.post(f"/api/projects/{P}/command", headers=H(LEAD), json={"message": "[가상] 방열 소재 조사"})
    assert r.status_code == 423
    assert r.json()["detail"]["switch"] == "new_delegation" and r.json()["detail"]["draft"] == {"message": "[가상] 방열 소재 조사"}
    assert c.get("/api/me/jobs", headers=H(LEAD)).json()["jobs"] == []
    assert c.engine.dialog.list(P) == dialog  # 대화 줄 · 감사 기록 전에 돌려준다
    assert c.get(f"/api/projects/{P}", headers=H(LEAD)).status_code == 200  # 과제 열기는 그대로
    assert c.get(f"/api/projects/{P}/status", headers=H(LEAD)).status_code == 200


def test_auto_intervention_off_keeps_direct_questions(client):
    c = client
    switch(c, "auto_intervention", "off", "제안 과다")
    r = c.get("/api/copilot/proactive", headers=H(KIM)).json()
    assert r["items"] == [] and r["paused"] == "auto_intervention"
    import asyncio

    pe = c.engine.proactive_engine
    wake, pe._wake = pe._wake, asyncio.Event()  # 워커가 없어도 등록 여부만 본다
    pe._pending.clear()
    pe.enqueue(KIM, "view")
    assert KIM not in pe._pending
    pe._wake = wake
    switch(c, "auto_intervention", "on")
    assert "paused" not in c.get("/api/copilot/proactive", headers=H(KIM)).json()


def test_personalization_off_answers_without_memory_and_keeps_it(client):
    """30.1 대조 ② · S13: 개인 기억을 끄면 개인 서식만 빠지고, 기억 자체는 남는다."""
    c = client
    switch(c, "personalization", "off", "개인화 확대 보류")
    r = c.post("/api/me/rooms", json={"text": "기억해: 표에는 단위 열을 넣어"}, headers=H(KIM)).json()
    t = wait_done(c, r["room"]["room_id"], r["assistant"]["turn_id"], KIM)
    assert t["status"] == "done" and t["memory_ids"] == []
    assert [m["text"] for m in c.get(f"/api/me/rooms/{r['room']['room_id']}/memories", headers=H(KIM)).json()["memories"]] \
        == ["표에는 단위 열을 넣어"]
    assert c.post("/api/me/room-memories", json={"text": "결론부터 말해 줘", "scope": "all"}, headers=H(KIM)).status_code == 200
    from core.copilot import Copilot, CopilotCtx

    cp = Copilot(c.engine)
    ctx = CopilotCtx(email=KIM, role="member", display_name="", discipline="hw", can=lambda _k: True, visible=lambda _p: True, projects=[])
    assert cp.knowledge(ctx, {}, "안녕")["my_memory"] == ""
    switch(c, "personalization", "on")
    assert "결론부터" in cp.knowledge(ctx, {}, "안녕")["my_memory"]
    r2 = c.post(f"/api/me/rooms/{r['room']['room_id']}/turns", headers=H(KIM), json={"text": "표로 정리해 줘", "parent_id": t["turn_id"]}).json()
    t2 = wait_done(c, r["room"]["room_id"], r2["assistant"]["turn_id"], KIM)
    assert len(t2["memory_ids"]) == 2  # 방 기억 + 모든 곳 기억


def test_signal_via_api_turns_off_paths_and_reads_stay(client):
    c = client
    out = c.post("/api/admin/rollout/signals", headers=H(LEAD), json={"signal": "draft_loss", "note": "합성 장면 D"}).json()
    assert set(out["turned_off"]) == {"rooms", "proposals", "planar"} and out["first"]
    assert c.post("/api/admin/rollout/signals", headers=H(LEAD), json={"signal": "nope"}).status_code == 400
    assert c.post("/api/me/rooms", json={"text": "막힘"}, headers=H(KIM)).status_code == 423
    assert c.get("/api/me/rooms", headers=H(KIM)).status_code == 200
    assert c.post(f"/api/projects/{P}/proposals", headers=H(KIM), json={}).status_code == 423  # 08 이 병합되기 전에도 길은 막힌다
    assert c.engine.rollout.state("share") == "on"


def test_metrics_are_team_counts_without_content(client):
    c = client
    for text in ("개인 질문 가상 A", "개인 질문 가상 B"):
        r = c.post("/api/me/rooms", json={"text": text}, headers=H(KIM)).json()
        wait_done(c, r["room"]["room_id"], r["assistant"]["turn_id"], KIM)
    m = c.get("/api/admin/rollout/metrics?days=14", headers=H(LEAD)).json()
    body = json.dumps(m, ensure_ascii=False)
    assert "개인 질문 가상" not in body and KIM not in body  # 글 · 사람이 남지 않는다
    by = {x["key"]: x for x in m["metrics"]}
    assert by["revisit"]["value"] == {"num": 0, "den": 1, "rate": None, "small": True}  # 작은 표본은 비율 없음
    assert by["per_result"]["status"] == "not_computable" and by["per_result"]["value"]["per_result"] is None  # 사람 판정 0건(C4)
    assert by["duplicate_runs"]["value"] == 0
    assert by["handoff_time"]["status"] == "not_connected"
    assert m["policy"]["fixed"] == {"swap": 0.2, "explore": 0.0}
    assert m["eval"]["status"] == "none"
    assert rollout_metrics.ratio(12, 20) == {"num": 12, "den": 20, "rate": 0.6, "small": False}
    assert rollout_metrics.ratio(0, 0)["rate"] is None


def test_metrics_link_latest_ax_eval_record(client, tmp_path, monkeypatch):
    from core.ax_eval.runner import run_eval
    from core.ax_eval.subjects import OracleSubject

    out = tmp_path / "ev" / "run1"
    out.mkdir(parents=True)
    (out / "result.json").write_text(json.dumps(run_eval(OracleSubject(), stages=["baseline"]), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("RDAX_AX_EVAL_DIR", str(tmp_path / "ev"))
    e = client.get("/api/admin/rollout/metrics", headers=H(LEAD)).json()["eval"]
    assert e["status"] == "linked" and e["folder"] == "run1" and e["stages"]["baseline"]["conditions"]["total"] > 0
    assert "인사평가" in e["note"]


def test_old_projects_open_and_audit_finds_the_one_that_does_not(client):
    """완료 조건 「이전 과제 열람」: 전환 전 과제가 지금 읽는 길로 열리는지 건별로 보고, 한 건이 깨져도 나머지는 본다."""
    c = client
    c.engine.bb.get_project("synth-legacy", "[합성] 4.x 시절 과제")
    snap0 = rollout_audit.snapshot(c.engine)
    assert {p["project_id"] for p in snap0["projects"]} >= {P, "synth-legacy"}
    assert all(p["opens"] and p["status_opens"] for p in snap0["projects"])
    # 옛 형식이 깨진 한 건(합성)
    conn = c.engine.bb._conn
    conn.execute("INSERT INTO projects(project_id, data_json, updated_at) VALUES(?,?,?)", ("synth-broken", "{not json", "2026-01-01T00:00:00+00:00"))
    conn.commit()
    r = c.get("/api/admin/rollout/audit", headers=H(LEAD)).json()
    assert [p["project_id"] for p in r["not_open"]] == ["synth-broken"] and r["summary"]["open"] == r["summary"]["projects"] - 1
    snap1 = rollout_audit.snapshot(c.engine)
    diff = rollout_audit.compare(snap0, snap1)
    assert diff["ok"]  # 새 과제가 늘어난 것은 문제가 아니다
    conn.execute("DELETE FROM projects WHERE project_id='synth-legacy'")
    conn.commit()
    diff2 = rollout_audit.compare(snap0, rollout_audit.snapshot(c.engine))
    assert not diff2["ok"] and diff2["gone"] == ["synth-legacy"]


def test_switch_change_is_audited_and_broadcast(client):
    c = client
    switch(c, "share", "off", "노출 점검")
    ov = c.get("/api/admin/rollout", headers=H(LEAD)).json()
    s = next(x for x in ov["switches"] if x["key"] == "share")
    assert s["state"] == "off" and s["reason"] == "노출 점검" and s["changed_by"] == LEAD
    assert ov["events"][0]["key"] == "share"
    assert c.put("/api/admin/rollout/switches/nope", headers=H(LEAD), json={"state": "off", "reason": "x"}).status_code == 404
    assert c.put("/api/admin/rollout/switches/share", headers=H(LEAD), json={"state": "off"}).status_code == 400


def test_slack_lookup_paused_answers_one_line_without_a_new_room(settings):
    """16.4 표 「조회가 과제 생성 · 외부 행동을 유발」 → Slack 분기만 멈추고 웹 현황으로 안내. 새 방은 만들지 않는다."""
    from adapters.slack_lookup import PAUSED

    from .test_platform_4820_slack_lookup import ephemeral, mention, no_engine, seed
    from .test_v09 import CHANNEL, setup_adapter

    engine, adapter, slack = setup_adapter(settings)
    seed(engine)
    handle = no_engine(engine)
    engine.rollout.report_signal("lookup_side_effect", by=LEAD, note="합성")
    before = {r["project"].project_id for r in engine.bb.list_project_rows(include_test=True)}
    mention(adapter, slack, "P17 어디까지 됐어?", ts="1796977000.000900")
    after = {r["project"].project_id for r in engine.bb.list_project_rows(include_test=True)}
    assert after == before and not engine.bb.project_exists(f"{CHANNEL}:1796977000.000900")
    handle.assert_not_awaited()
    assert ephemeral(slack)["text"] == PAUSED and slack.posts == []


def test_room_to_project_send_follows_proposals_switch(world):  # noqa: F811
    """단위 08 의 개인방 → 진행 과제 보내기는 07 의 공유 주소를 쓰지만 「과제 반영 제안」 스위치를 따른다."""
    from .test_platform_4910_share_to_project import activate, to_project
    from .test_v092 import KIM_H, LEE_H

    c, p1 = world["c"], world["p1"]
    b = activate(world)
    pv = c.post("/api/me/handoffs/preview", json=to_project(world, b), headers=KIM_H)
    assert pv.status_code == 200, pv.text[:300]
    pv = pv.json()
    world["engine"].rollout.set_state("proposals", "off", reason="가상 점검", by="admin@example.com")
    s = c.post(f"/api/me/handoffs/{pv['preview_id']}/submit", json={"confirm": pv["confirm"]}, headers=KIM_H)
    assert s.status_code == 423 and s.json()["detail"]["switch"] == "proposals"
    assert c.get(f"/api/projects/{p1}/proposals", headers=LEE_H).json()["proposals"] == []
    world["engine"].rollout.set_state("proposals", "on", by="admin@example.com")
    s = c.post(f"/api/me/handoffs/{pv['preview_id']}/submit", json={"confirm": pv["confirm"]}, headers=KIM_H)
    assert s.status_code == 200 and s.json()["proposal_number"] == "PRP-1"  # 같은 미리보기로 그대로 보낸다
