"""Platform 4.83.0: 나의 워크스페이스 개인방 · 갈래 · 명시 기억 · 검색 · 삭제 (5.0 설계안 작업 단위 05, ADR 083).
계정 · 대화 · 기억은 모두 합성이다. 실제 모델 대신 모의 LLM 을 쓴다."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from core import me_rooms as mr
from core.api_server import create_app
from core.me_rooms import RoomError, RoomStore

from .conftest import make_engine
from .personal_route import use_personal
from .test_v092 import KIM, KIM_H, LEE, LEE_H

A, B = "acct_a", "acct_b"


@pytest.fixture()
def store(tmp_path):
    return RoomStore(tmp_path / "rooms.db")


def answer(s: RoomStore, owner: str, res: dict, text: str = "모의 답") -> dict:
    """생성기 대신 답을 채운다(저장소 단위 시험)."""
    ctx = s.context_for(owner, res["room"]["room_id"] if "room" in res else res["room_id"], res["assistant"]["turn_id"])
    s.finish(owner, ctx["room"]["room_id"], res["assistant"]["turn_id"], content=text,
             memory_ids=[m["memory_id"] for m in ctx["memories"]], memory_rev=ctx["memory_rev"])
    return ctx


# ---------------------------------------------------------------- 저장소: 방 · 갈래
def test_first_message_makes_one_room_and_same_request_gives_same_room(store):
    r1 = store.start_room(A, "에자일 뜻이 뭐야?", request_id="rq_first_0001", body_hash="h1")
    r2 = store.start_room(A, "에자일 뜻이 뭐야?", request_id="rq_first_0001", body_hash="h1")
    assert r2["repeated"] and r2["room"]["room_id"] == r1["room"]["room_id"]
    assert len(store.list_rooms(A)) == 1  # 새로 고침 · 두 번 누름에도 방은 하나
    assert r1["room"]["title"] == "에자일 뜻이 뭐야?" and r1["assistant"]["status"] == "pending"
    with pytest.raises(RoomError) as e:
        store.start_room(A, "다른 질문", request_id="rq_first_0001", body_hash="h2")
    assert e.value.status == 409 and e.value.code == "request_id_reused"
    assert store.list_rooms(B) == []  # 남의 목록에는 제목 · 건수 모두 없다


def test_other_account_and_lead_cannot_open_room(store):
    r = store.start_room(A, "개인 메모 · 가상")
    rid = r["room"]["room_id"]
    for fn in (lambda: store.room(B, rid), lambda: store.send(B, rid, "끼어들기", parent_id=""),
               lambda: store.delete_room(B, rid), lambda: store.export(B, rid), lambda: store.list_memories(B, rid)):
        with pytest.raises(RoomError) as e:
            fn()
        assert e.value.status == 404 and str(e.value) == mr.NOT_FOUND  # 있는지조차 드러내지 않는다
    with pytest.raises(RoomError):
        store.room("", rid)


def test_busy_and_stale_parent_from_two_windows(store):
    r = store.start_room(A, "첫 질문")
    rid, a1 = r["room"]["room_id"], r["assistant"]["turn_id"]
    with pytest.raises(RoomError) as e:  # 첫 답이 도는 중
        store.send(A, rid, "둘째 질문", parent_id=a1)
    assert e.value.code == "busy" and e.value.extra["options"] == ["after_reply", "new_room"]
    answer(store, A, r)
    store.send(A, rid, "창 1에서 보냄", parent_id=a1)
    room = store.room(A, rid)["room"]
    store.finish(A, rid, room["active_leaf"], content="답")
    with pytest.raises(RoomError) as e:  # 창 2는 옛 끝(a1)을 부모로 보냈다
        store.send(A, rid, "창 2에서 보냄", parent_id=a1)
    assert e.value.code == "stale_parent" and e.value.extra["active_leaf"] == store.room(A, rid)["room"]["active_leaf"]
    turns = store.room(A, rid)["turns"]
    assert [t["content"] for t in turns if t["role"] == "user"] == ["첫 질문", "창 1에서 보냄"]


def test_edit_and_regenerate_make_branches_and_only_chosen_branch_is_context(store):
    r = store.start_room(A, "원래 질문")
    rid = r["room"]["room_id"]
    answer(store, A, r, "원래 답")
    q1 = r["user"]["turn_id"]
    e = store.edit(A, rid, q1, "고친 질문")
    assert e["user"]["parent_id"] == "" and e["user"]["turn_id"] != q1
    store.finish(A, rid, e["assistant"]["turn_id"], content="고친 답")
    turns = store.room(A, rid)["turns"]
    assert turns[0]["content"] == "고친 질문" and turns[0]["siblings"] == [q1, e["user"]["turn_id"]] and turns[0]["branch_index"] == 2
    g = store.regenerate(A, rid, e["assistant"]["turn_id"])
    store.finish(A, rid, g["assistant"]["turn_id"], content="다시 받은 답")
    turns = store.room(A, rid)["turns"]
    assert turns[1]["content"] == "다시 받은 답" and len(turns[1]["siblings"]) == 2
    # 다음 질문의 맥락은 지금 갈래만(원래 질문 · 원래 답은 들어가지 않는다)
    nxt = store.send(A, rid, "이어서", parent_id=g["assistant"]["turn_id"])
    ctx = store.context_for(A, rid, nxt["assistant"]["turn_id"])
    assert [h["content"] for h in ctx["history"]] == ["고친 질문", "다시 받은 답"] and ctx["question"] == "이어서"
    # 이전 갈래로 돌아가면 그 갈래 끝이 현재 위치
    back = store.select(A, rid, q1)
    assert [t["content"] for t in back["turns"]] == ["원래 질문", "원래 답"]


def test_fork_copies_path_to_new_room(store):
    r = store.start_room(A, "나눌 대화")
    rid = r["room"]["room_id"]
    answer(store, A, r, "첫 답")
    f = store.fork(A, rid, r["assistant"]["turn_id"])
    assert f["room"]["room_id"] != rid and [t["content"] for t in f["turns"]] == ["나눌 대화", "첫 답"]
    assert len(store.room(A, rid)["turns"]) == 2  # 원래 방은 그대로


def test_delete_wins_over_late_answer_and_trash_restore_purge(store):
    r = store.start_room(A, "지울 대화 · 가상")
    rid, tid = r["room"]["room_id"], r["assistant"]["turn_id"]
    store.delete_room(A, rid)
    assert store.list_rooms(A) == [] and store.list_rooms(A, q="지울") == []  # 즉시 목록 · 검색에서 빠진다
    assert store.resume(A) == {"room": None}
    assert store.finish(A, rid, tid, content="늦게 온 답") is False  # 삭제 우선
    assert [x["room_id"] for x in store.list_rooms(A, view="trash")] == [rid]
    store.restore_room(A, rid)
    t = store.room(A, rid)["turns"]
    assert t[-1]["status"] == "stopped" and t[-1]["content"] == ""  # 늦은 답은 적히지 않았다
    out = store.delete_room(A, rid, purge=True)
    assert out["purged"] and out["turns"] == 2
    with pytest.raises(RoomError):
        store.restore_room(A, rid)


def test_trash_and_temp_rooms_are_swept(tmp_path):
    clock = {"now": "2027-01-01T00:00:00+00:00"}
    s = RoomStore(tmp_path / "r.db", clock=lambda: clock["now"])
    temp = s.start_room(A, "잠깐 묻기", kind="temp")
    old = s.start_room(A, "휴지통에 둔 방")
    s.delete_room(A, old["room"]["room_id"])
    # 기록 시각을 과거로 돌려 휴지통 14일 · 임시 24시간을 지난 것으로 만든다
    past = (datetime.now(timezone.utc) - timedelta(days=15)).isoformat()
    with s._conn() as conn:
        conn.execute("UPDATE me_rooms SET deleted_at=? WHERE deleted_at<>''", (past,))
        conn.execute("UPDATE me_rooms SET updated_at=? WHERE kind='temp'", (past,))
    got = s.sweep(A)
    assert got["rooms"] == 2 and s.list_rooms(A, view="all") == [] and s.list_rooms(A, view="trash") == []
    assert temp["room"]["memory_mode"] == "off"


def test_search_title_body_and_period_excludes_temp_and_others(store):
    a = store.start_room(A, "회의 전 준비 목록")
    answer(store, A, a, "애자일 회고는 짧게 합니다.")
    store.start_room(A, "애자일 임시 질문", kind="temp")
    store.start_room(B, "B의 애자일 메모")
    hits = store.list_rooms(A, q="애자일")
    assert [h["room_id"] for h in hits] == [a["room"]["room_id"]] and hits[0]["match"]["where"] == "turn"
    assert "애자일" in hits[0]["match"]["snippet"]
    assert store.list_rooms(A, q="준비")[0]["match"]["where"] == "title"
    assert store.list_rooms(A, q="애자일", since="2999-01-01T00:00:00+00:00") == []


def test_draft_and_resume_across_devices(store):
    r = store.start_room(A, "보고 문장 다듬기")
    rid = r["room"]["room_id"]
    answer(store, A, r, "다듬은 문장")
    store.set_draft(A, rid, "둘째 문단도", r["assistant"]["turn_id"])
    again = store.resume(A)  # 휴대폰에서 같은 계정으로 열었다
    assert again["room"]["room_id"] == rid and again["draft"]["text"] == "둘째 문단도"
    assert again["draft"]["parent_id"] == r["assistant"]["turn_id"]
    store.send(A, rid, "둘째 문단도", parent_id=r["assistant"]["turn_id"])
    assert store.room(A, rid)["draft"]["text"] == ""  # 보내면 초안은 비운다
    assert store.resume(B) == {"room": None}


def test_archive_pin_rename_and_export(store):
    r = store.start_room(A, "내보낼 대화")
    rid = r["room"]["room_id"]
    answer(store, A, r, "내보낼 답")
    store.update_room(A, rid, title="새 이름", pinned=True)
    assert store.list_rooms(A)[0]["title"] == "새 이름" and store.list_rooms(A)[0]["pinned"]
    store.update_room(A, rid, archived=True)
    assert store.list_rooms(A) == [] and store.list_rooms(A, view="archived")[0]["room_id"] == rid
    md = store.export(A, rid)
    assert md.startswith("# 새 이름") and "내보낼 답" in md
    with pytest.raises(RoomError):
        store.update_room(A, rid, memory_mode="all_the_time")


def test_restart_marks_pending_interrupted_without_rerun(store):
    r = store.start_room(A, "도는 중 재시작")
    assert store.interrupt_all() == 1
    t = store.room(A, r["room"]["room_id"])["turns"][-1]
    assert t["status"] == "interrupted" and t["reason"] == "server_restart"
    assert store.finish(A, r["room"]["room_id"], t["turn_id"], content="늦은 답") is False


# ---------------------------------------------------------------- 저장소: 기억
def test_explicit_memory_detection_and_numeric_guard():
    assert mr.detect_memory("기억해: 표에는 단위 열을 넣어") == {"text": "표에는 단위 열을 넣어", "scope": "room"}
    assert mr.detect_memory("이 방에서는 비교표에 단위를 꼭 넣어") == {"text": "이 방에서는 비교표에 단위를 꼭 넣어", "scope": "room"}
    assert mr.detect_memory("모든 방에서 답은 짧게 해 줘")["scope"] == "all"
    assert mr.detect_memory("에자일 뜻이 뭐야?") is None
    assert mr.detect_memory("앞으로 일정이 어떻게 돼?") is None
    assert mr.memory_problem("동작 전류는 280mA였어")  # 수치는 기억으로 올리지 않는다(29.1)
    assert mr.memory_problem("J2 개구는 0.40 mm") and not mr.memory_problem("표에는 단위 열을 넣어")


def test_memory_scopes_modes_and_temp_rooms(store):
    r1 = store.start_room(A, "보고서 방")
    r2 = store.start_room(A, "다른 방")
    t = store.start_room(A, "임시", kind="temp")
    rid1, rid2 = r1["room"]["room_id"], r2["room"]["room_id"]
    m_room = store.add_memory(A, "표에는 단위 열을 넣어", scope="room", room_id=rid1)
    m_all = store.add_memory(A, "답은 결론부터", scope="all")
    with pytest.raises(RoomError) as e:
        store.add_memory(A, "평균 전류 280mA", scope="all")
    assert e.value.code == "memory_rejected"
    with pytest.raises(RoomError):
        store.add_memory(A, "임시 방 기억", scope="room", room_id=t["room"]["room_id"])
    ids = lambda rid: [m["memory_id"] for m in store.memories_for(A, store.room(A, rid)["room"])]  # noqa: E731
    assert ids(rid1) == [m_room["memory_id"], m_all["memory_id"]]
    assert ids(rid2) == [m_all["memory_id"]]  # 방 기억은 다른 방에 가지 않는다
    assert ids(t["room"]["room_id"]) == []  # 임시 대화는 기억을 쓰지 않는다
    store.update_room(A, rid1, memory_mode="room")
    assert ids(rid1) == [m_room["memory_id"]]
    store.update_room(A, rid1, memory_mode="off")
    assert ids(rid1) == []
    assert store.memories_for(B, {"room_id": rid1, "memory_mode": "on", "kind": "general"}) == []  # 다른 계정의 기억은 가져오지 않는다(S14)


def test_memory_off_mid_generation_marks_answer_stale_and_out_of_context(store):
    """S13: 기억을 끄면 그 기억으로 만든 답은 맥락에서 빠지고, 다시 받은 답에는 기억이 없다."""
    r = store.start_room(A, "주간보고 초안")
    rid = r["room"]["room_id"]
    m = store.add_memory(A, "실적과 다음 주 계획은 분리", scope="room", room_id=rid)
    ctx = store.context_for(A, rid, r["assistant"]["turn_id"])
    rev0 = store.memory_rev(A)
    assert [x["memory_id"] for x in ctx["memories"]] == [m["memory_id"]]
    store.update_memory(A, m["memory_id"], active=False)  # 생성 중에 끔
    assert store.memory_rev(A) == rev0 + 1
    store.finish(A, rid, r["assistant"]["turn_id"], content="분리된 초안", memory_ids=[m["memory_id"]], memory_rev=ctx["memory_rev"])
    turns = store.room(A, rid)["turns"]
    assert turns[-1]["stale"] and "다시 답하기" in turns[-1]["memory_notice"]
    nxt = store.send(A, rid, "다음", parent_id=turns[-1]["turn_id"])
    c2 = store.context_for(A, rid, nxt["assistant"]["turn_id"])
    assert c2["memories"] == [] and "분리된 초안" not in [h["content"] for h in c2["history"]]  # 새로 고쳐도 되살아나지 않는다


def test_regenerate_without_memory_and_forget(store):
    r = store.start_room(A, "표 만들어 줘")
    rid = r["room"]["room_id"]
    m = store.add_memory(A, "표에는 단위 열을 넣어", scope="room", room_id=rid)
    answer(store, A, r, "단위 열이 있는 표")
    assert store.room(A, rid)["turns"][-1]["memory_ids"] == [m["memory_id"]]  # 답마다 참고한 기억
    g = store.regenerate(A, rid, r["assistant"]["turn_id"], exclude_memory_ids=[m["memory_id"]])
    assert store.context_for(A, rid, g["assistant"]["turn_id"])["memories"] == []  # 이 기억 없이 다시 보기
    store.finish(A, rid, g["assistant"]["turn_id"], content="기본 표")
    store.forget_memory(A, m["memory_id"])
    assert store.list_memories(A) == []
    first = store.select(A, rid, r["assistant"]["turn_id"])["turns"][-1]
    assert first["stale"]  # 잊은 기억으로 만든 답은 이후 맥락에 쓰지 않는다
    with pytest.raises(RoomError):
        store.forget_memory(B, m["memory_id"])


def test_deleting_room_drops_room_memories_from_use(store):
    r = store.start_room(A, "기억 있는 방")
    rid = r["room"]["room_id"]
    store.add_memory(A, "답은 짧게", scope="room", room_id=rid)
    store.add_memory(A, "결론 먼저", scope="all")
    rev = store.memory_rev(A)
    store.delete_room(A, rid)
    assert store.memory_rev(A) == rev + 1 and [m["text"] for m in store.list_memories(A)] == ["결론 먼저"]
    store.delete_room(A, rid, purge=True)
    assert store.forget_all_memories(A)["deleted"] == 1 and store.list_memories(A) == []


# ---------------------------------------------------------------- 서버 주소 (모의 LLM)
def wait_done(c: TestClient, rid: str, tid: str, h: dict) -> dict:
    for _ in range(200):
        t = c.get(f"/api/me/rooms/{rid}/turns/{tid}", headers=h).json()["turn"]
        if t["status"] != "pending":
            return t
        time.sleep(0.02)
    raise AssertionError("답이 끝나지 않았습니다")


def test_api_general_question_answers_without_project_context(settings):
    settings.require_cf_access = True
    engine = make_engine(settings)
    app = create_app(engine)
    with TestClient(app) as c:
        calls = use_personal(engine, app)  # 4.90.0(단위 06): 개인방 기본 경로는 내 연결
        r = c.post("/api/me/rooms", json={"text": "에자일 뜻이 뭐야?"}, headers={**KIM_H, "X-Request-Id": "rq_agile_00001"}).json()
        rid, tid = r["room"]["room_id"], r["assistant"]["turn_id"]
        t = wait_done(c, rid, tid, KIM_H)
        assert t["status"] == "done" and "에자일" in t["content"]
        assert len(calls) == 1 and "과제 · 일정 · 팀원 자료는 이 방에 연결되어 있지 않다" in calls[0]["prompt"]  # 과제 자료 없이(S08, 18.1)
        assert not [x for x in engine.llm.calls if x.get("kind") == "stream"]  # 팀 경로로 넘기지 않았다
        again = c.post("/api/me/rooms", json={"text": "에자일 뜻이 뭐야?"}, headers={**KIM_H, "X-Request-Id": "rq_agile_00001"}).json()
        assert again["repeated"] and again["room"]["room_id"] == rid
        assert len(c.get("/api/me/rooms", headers=KIM_H).json()["rooms"]) == 1
        # 다른 계정: 목록 · 방 · 발화 · 내보내기 모두 없다(S14)
        assert c.get("/api/me/rooms", headers=LEE_H).json()["rooms"] == []
        for url in (f"/api/me/rooms/{rid}", f"/api/me/rooms/{rid}/turns/{tid}", f"/api/me/rooms/{rid}/export"):
            assert c.get(url, headers=LEE_H).status_code == 404
        assert c.delete(f"/api/me/rooms/{rid}", headers=LEE_H).status_code == 404
        r = c.get(f"/api/me/rooms/{rid}", headers=KIM_H)
        assert "no-store" in r.headers["cache-control"]


def test_api_owner_follows_account_id_not_email(settings):
    settings.require_cf_access = True
    engine = make_engine(settings)
    with TestClient(create_app(engine)) as c:
        rid = c.post("/api/me/rooms", json={"text": "메일 바꾸기 전 대화"}, headers=KIM_H).json()["room"]["room_id"]
        engine.ops.retire_account(KIM)  # 퇴사 뒤 같은 메일을 새 사람이 받았다
        assert c.get("/api/me/rooms", headers=KIM_H).json()["rooms"] == []
        assert c.get(f"/api/me/rooms/{rid}", headers=KIM_H).status_code == 404


def test_api_memory_command_busy_resume_and_delete(settings):
    settings.require_cf_access = True
    engine = make_engine(settings)
    app = create_app(engine)
    with TestClient(app) as c:
        use_personal(engine, app)
        r = c.post("/api/me/rooms", json={"text": "기억해: 표에는 단위 열을 넣어"}, headers=KIM_H).json()
        rid, tid = r["room"]["room_id"], r["assistant"]["turn_id"]
        assert r["assistant"]["memory_created"]["scope_label"] == "이 방에만"
        busy = c.post(f"/api/me/rooms/{rid}/turns", json={"text": "다음", "parent_id": tid}, headers=KIM_H)
        t = wait_done(c, rid, tid, KIM_H)
        if busy.status_code == 409:
            assert busy.json()["detail"]["code"] == "busy"
        assert t["memory_ids"] == [r["assistant"]["memory_created"]["memory_id"]]
        mems = c.get(f"/api/me/rooms/{rid}/memories", headers=KIM_H).json()["memories"]
        assert [m["text"] for m in mems] == ["표에는 단위 열을 넣어"]
        assert c.post("/api/me/room-memories", json={"text": "평균 280mA", "scope": "all"}, headers=KIM_H).status_code == 422
        assert c.get("/api/me/room-memories", headers=LEE_H).json()["memories"] == []
        c.put(f"/api/me/rooms/{rid}/draft", json={"text": "쓰던 문장", "parent_id": t["turn_id"]}, headers=KIM_H)
        res = c.get("/api/me/rooms/resume", headers=KIM_H).json()
        assert res["room"]["room_id"] == rid and res["draft"]["text"] == "쓰던 문장"
        stale = c.post(f"/api/me/rooms/{rid}/turns", json={"text": "옛 끝에서", "parent_id": "t_old"}, headers=KIM_H)
        assert stale.status_code == 409 and stale.json()["detail"]["code"] == "stale_parent"
        assert c.delete(f"/api/me/room-memories/{mems[0]['memory_id']}", headers=KIM_H).json()["deleted"]
        assert c.delete(f"/api/me/rooms/{rid}", headers=KIM_H).json()["purged"] is False
        assert c.get("/api/me/rooms", headers=KIM_H).json()["rooms"] == []
        assert c.get("/api/me/rooms/resume", headers=KIM_H).json() == {"room": None}
        assert c.get("/api/me/rooms?view=trash", headers=KIM_H).json()["rooms"][0]["room_id"] == rid


def test_api_stop_and_regenerate(settings):
    settings.require_cf_access = True
    engine = make_engine(settings)
    app = create_app(engine)
    with TestClient(app) as c:
        use_personal(engine, app)
        r = c.post("/api/me/rooms", json={"text": "길게 설명해 줘"}, headers=KIM_H).json()
        rid, tid = r["room"]["room_id"], r["assistant"]["turn_id"]
        c.post(f"/api/me/rooms/{rid}/turns/{tid}/stop", headers=KIM_H)
        t = wait_done(c, rid, tid, KIM_H)
        assert t["status"] in ("stopped", "done")
        g = c.post(f"/api/me/rooms/{rid}/turns/{tid}/regenerate", json={}, headers=KIM_H).json()
        t2 = wait_done(c, rid, g["assistant"]["turn_id"], KIM_H)
        assert t2["status"] == "done"
        room = c.get(f"/api/me/rooms/{rid}", headers=KIM_H).json()
        assert room["turns"][-1]["turn_id"] == t2["turn_id"] and len(room["turns"][-1]["siblings"]) == 2


def test_api_no_model_keeps_question_with_recovery(settings):
    settings.require_cf_access = True
    engine = make_engine(settings)
    with TestClient(create_app(engine)) as c:
        engine.llm = None
        r = c.post("/api/me/rooms", json={"text": "모델 없이"}, headers=KIM_H).json()
        t = wait_done(c, r["room"]["room_id"], r["assistant"]["turn_id"], KIM_H)
        # 4.90.0(단위 06): 기본 경로는 내 연결. 연결이 없으면 팀 경로로 넘기지 않고 복구 행동을 남긴다
        assert t["status"] == "error" and t["reason"] in ("no_pc", "no_connect", "not_eligible") and "질문은 남아" in t["recovery"]
        assert not [x for x in (engine.llm.calls if engine.llm else []) if x.get("kind") == "stream"]
        room = c.get(f"/api/me/rooms/{r['room']['room_id']}", headers=KIM_H).json()
        assert room["turns"][0]["content"] == "모델 없이"  # 질문은 남는다
        assert c.get("/api/me/rooms?q=모델", headers=KIM_H).json()["rooms"]  # 연결이 없어도 검색은 된다


def test_inactive_or_anonymous_gets_403(settings):
    settings.require_cf_access = True
    with TestClient(create_app(make_engine(settings))) as c:
        assert c.get("/api/me/rooms", headers={"Cf-Ray": "x"}).status_code in (401, 403)


# ---------------------------------------------------------------- 화면 판단 (lib/rooms.ts)
from .screen_code import needs_node, read, run_screen  # noqa: E402

ROOMS = "lib/rooms.ts"


@needs_node
def test_screen_branch_labels_conflicts_and_groups():
    got = run_screen({ROOMS: "branchLabel, branchStep, conflictAction, groupRooms, daysLeft, usedMemories, leafOf, statusLine"}, """({
      one: branchLabel({siblings: ['a']}), two: branchLabel({siblings: ['a', 'b', 'c'], branch_index: 2}),
      prev: branchStep({siblings: ['a', 'b', 'c'], turn_id: 'b'}, -1), next: branchStep({siblings: ['a', 'b', 'c'], turn_id: 'c'}, 1),
      busy: conflictAction({code: 'busy'}).kind, stale: conflictAction({code: 'stale_parent'}).kind, other: conflictAction('x').kind,
      groups: groupRooms([
        {room_id: 'p', pinned: true, updated_at: '2026-12-01T00:00:00Z'}, {room_id: 't', pinned: false, updated_at: '2027-01-02T09:00:00'},
        {room_id: 'w', pinned: false, updated_at: '2026-12-30T09:00:00'}, {room_id: 'o', pinned: false, updated_at: '2026-11-01T00:00:00Z'}],
        new Date('2027-01-02T12:00:00')).map(g => [g.label, g.rooms.map(r => r.room_id)]),
      left: daysLeft('2027-01-10T00:00:00Z', new Date('2027-01-02T00:00:00Z')),
      used: (() => { const u = usedMemories({memory_ids: ['m1', 'm2']}, [{memory_id: 'm1', text: '단위 열'}]); return [u.kept.length, u.gone]; })(),
      leaf: leafOf({room: {active_leaf: ''}, turns: [{turn_id: 'x'}, {turn_id: 'y'}]}),
      err: statusLine({status: 'error', reason: 'no_model', recovery: ''}), done: statusLine({status: 'done'}),
    })""")
    assert got["one"] == "" and got["two"] == "2/3" and got["prev"] == "a" and got["next"] == ""
    assert [got["busy"], got["stale"], got["other"]] == ["busy", "stale", "other"]
    assert got["groups"] == [["고정", ["p"]], ["오늘", ["t"]], ["지난 7일", ["w"]], ["이전", ["o"]]]
    assert got["left"] == 8 and got["used"] == [1, 1] and got["leaf"] == "y"
    assert "질문은 남아 있습니다" in got["err"] and got["done"] == ""


def test_screen_keeps_room_text_off_the_browser():
    """방 · 발화 · 기억 · 초안은 서버에만 둔다. 계정을 바꿔도 이 브라우저에 앞 사람의 대화가 남지 않는다(ADR 078)."""
    for f in ("pages/MyRoomsPage.tsx", "lib/rooms.ts", "api/rooms.ts"):
        src = read(f)
        assert "localStorage" not in src and "sessionStorage" not in src, f
    page = read("pages/MyRoomsPage.tsx")
    for word in ("나만 보기", "과제 참조 없음", "여기서 대화 나누기", "이 기억 없이 다시 보기", "이번만 제외하고 다시", "응답 뒤에 보내기", "여기서 새 대화"):
        assert word in page
    shell = read("layouts/AppShell.tsx")
    assert '"rooms"' in shell and "나의 워크스페이스" in shell
