"""Engine 4.14.0: 과제 기준판과 변경 영향 (통합 실행계획안 01장, BASE-01 · BASE-02, ADR 064).

자료는 모두 합성이다. P17 은 계획안의 가상 과제이고 좌표 · 단가 · 이름은 시험용 값이다.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.baselines import KINDS, RULES, BaselineConflict, BaselineStore, clean_fields, emits, impact, item_print, suggest
from core.db_utils import connect
from core.engineering_graph import EngineeringGraphStore

from .conftest import make_engine
from .test_platform_4220_design_box import housing_dxf, pcb_dxf

P, BOARD = "p17", "P17 제어 보드"
LEAD, KIM, OUT = "lead@example.com", "kim@example.com", "out@example.com"
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM, OUT)}
ITEMS = [
    ("R03", "requirement", "LED 점등 시간", {"value": "3초", "tolerance": "±0.1초"}),
    ("R05", "requirement", "버튼 입력 시간", {"value": "1초"}),
    ("LED1", "signal", "LED1 출력", {"pin": "PA5", "active_level": "High"}),
    ("J2", "part", "J2 커넥터", {"mpn": "SYN-J2-04", "x_mm": "12.0", "y_mm": "4", "height_mm": "6.2", "unit_price": "1,200"}),
    ("케이스", "mech", "상판 케이스", {"dimension": "J2 개구 9.0 x 4.5 mm"}),
    ("FW", "firmware", "버튼 펌웨어", {}),
    ("T01", "test", "점등 시간 시험", {"criteria": "2.9 ~ 3.1초"}),
    ("조립도", "doc", "조립 도면", {}),
    ("견적", "cost", "시제품 견적", {"amount": "310000", "qty": "5"}),
    ("회의", "record", "착수 회의록", {}),
]


def src(name: str) -> dict:
    return {"type": "input", "id": f"inp_{name}", "label": f"{name}.pdf", "line": "", "sha256": f"sha-{name}", "created_at": "2026-12-01", "created_by": KIM}


@pytest.fixture
def store(tmp_path):
    return BaselineStore(tmp_path / "b.db", EngineeringGraphStore(tmp_path / "b.db"))


def fill(store, rev="A판", board=BOARD, pid=P, confirm=True) -> dict:
    b = store.open(pid, board, rev, KIM)
    for key, kind, title, fields in ITEMS:
        store.put_item(pid, b["id"], key, {"kind": kind, "title": title, "fields": fields}, KIM, source=None if fields else src(key))
    if confirm:
        store.set_relations(pid, b["id"], {k: None for k, *_ in ITEMS}, KIM)
    return store.get(pid, b["id"])


def seal(store, b, note="") -> dict:
    return store.approve(b["project_id"], b["id"], store.review(b)["fingerprint"], LEAD, "lead", note=note)


def edit(store, b, key, **fields) -> None:
    it = store.items(b["id"])[key]
    store.put_item(b["project_id"], b["id"], key, {"kind": it["kind"], "title": it["title"], "fields": {**it["fields"], **fields}}, KIM, source=it["source"])


def groups(store, b) -> dict[str, set[str]]:
    return {g: {r["key"] for r in rows} for g, rows in store.review(b)["impact"].items()}


def draft(store, base, reason="시험 변경", rev="") -> dict:
    return store.open(base["project_id"], "", rev, KIM, from_id=base["id"], reason=reason)


# ================================================================ BASE-02: 무엇이 바뀌었는지에 따라 영향이 다르다
def test_moving_a_connector_and_changing_its_price_reach_different_items(store):
    base = seal(store, fill(store))
    d = draft(store, base, "J2 위치 이동")
    edit(store, d, "J2", x_mm="13.2")
    moved = groups(store, d)
    assert moved["recheck"] == {"케이스", "조립도"}
    assert {"FW", "T01", "R03", "견적", "회의"} <= moved["keep"] and not moved["unknown"]
    edit(store, d, "J2", x_mm="12", unit_price="1350")
    priced = groups(store, d)
    assert priced["recheck"] == {"견적"}
    assert {"케이스", "조립도", "FW", "T01"} <= priced["keep"] and not priced["unknown"]
    assert not moved["recheck"] & priced["recheck"]


@pytest.mark.parametrize("key,fields,recheck,keep", [
    ("R03", {"value": "5초"}, {"FW", "T01"}, {"LED1", "케이스", "조립도", "견적"}),               # 점등 시간
    ("LED1", {"active_level": "Low"}, {"FW", "T01"}, {"케이스", "조립도", "견적", "R03"}),        # LED 극성
    ("J2", {"mpn": "SYN-J2-05"}, {"케이스", "FW", "T01", "조립도", "견적", "LED1"}, {"R03", "회의"}),  # 부품 대체
])
def test_plan_table_rows(store, key, fields, recheck, keep):
    d = draft(store, seal(store, fill(store)))
    edit(store, d, key, **fields)
    g = groups(store, d)
    assert g["recheck"] == recheck and keep <= g["keep"] and not g["unknown"]


def test_the_reason_says_which_change_and_which_property(store):
    d = draft(store, seal(store, fill(store)))
    edit(store, d, "J2", x_mm="13.2")
    rows = {r["key"]: r for r in store.review(d)["impact"]["recheck"]}
    assert rows["케이스"]["causes"] == [{"key": "J2", "title": "J2 커넥터", "aspects": ["place"], "hop": 1}]
    assert [c["key"] for c in rows["조립도"]["causes"]] == ["J2", "케이스"] and rows["조립도"]["causes"][1]["hop"] == 2


def test_items_without_a_confirmed_relation_are_unknown_never_unaffected(store):
    base = seal(store, fill(store, confirm=False))
    d = draft(store, base)
    edit(store, d, "J2", x_mm="13.2")
    r = store.review(d)["impact"]
    assert not r["recheck"] and not r["keep"] and len(r["unknown"]) == len(ITEMS) - 1
    by = {x["key"]: x for x in r["unknown"]}
    assert by["케이스"]["maybe"] == ["J2 커넥터"] and by["견적"]["maybe"] == []  # 규칙은 후보만 말한다
    store.set_relations(P, d["id"], {"케이스": None}, KIM)
    assert groups(store, d)["recheck"] == {"케이스"} and "견적" in groups(store, d)["unknown"]


def test_an_item_added_after_picking_relations_is_unknown(store):
    b = fill(store)
    store.set_relations(P, b["id"], {"케이스": [{"kind": "part", "keys": ["J2"], "aspects": ["place"]}]}, KIM)
    store.put_item(P, b["id"], "J3", {"kind": "part", "title": "J3 커넥터", "fields": {"x_mm": "30"}}, KIM)
    d = draft(store, seal(store, b))
    edit(store, d, "J3", x_mm="31")
    assert "케이스" in groups(store, d)["unknown"]  # J3 은 관계를 고를 때 없었다
    edit(store, d, "J3", x_mm="30")
    edit(store, d, "J2", height_mm="7")
    assert "케이스" in groups(store, d)["keep"]  # 높이는 고르지 않은 성격이고, J2 는 보고 정했다


def test_graph_relations_from_ai_are_only_hints(store):
    g = store._graph
    g.upsert_relation(P, g.upsert_entity(P, "J2"), "IMPACTS", g.upsert_entity(P, "착수 회의록"))
    d = draft(store, seal(store, fill(store, confirm=False)))
    edit(store, d, "J2", x_mm="13.2")
    row = next(x for x in store.review(d)["impact"]["unknown"] if x["key"] == "회의")
    assert row["hints"] == ["J2 커넥터"]


def test_recheck_is_tied_to_what_was_seen_and_stops_the_spread(store):
    d = draft(store, seal(store, fill(store)))
    store.set_relations(P, d["id"], {"조립도": [{"kind": "mech", "keys": [], "aspects": ["size"]}]}, KIM)
    edit(store, d, "J2", x_mm="13.2")
    rows = {r["key"]: r for r in store.review(d)["impact"]["recheck"]}
    assert set(rows) == {"케이스", "조립도"} and rows["조립도"]["causes"][0]["hop"] == 2
    store.recheck(P, d["id"], "케이스", rows["케이스"]["token"], "개구 여유 안", KIM)
    r = store.review(d)["impact"]
    assert [(x["key"], bool(x["done"])) for x in r["recheck"]] == [("케이스", True)]  # 케이스가 그대로면 조립도까지 갈 이유가 없다
    edit(store, d, "J2", x_mm="14")
    r = store.review(d)["impact"]
    assert {x["key"]: bool(x["done"]) for x in r["recheck"]} == {"케이스": False, "조립도": False}
    with pytest.raises(BaselineConflict):
        store.recheck(P, d["id"], "케이스", rows["케이스"]["token"], "", KIM)


def test_confirming_a_far_item_first_does_not_reopen_it(store):
    d = draft(store, seal(store, fill(store)))
    edit(store, d, "R03", value="5초")  # 시험은 요구에 바로, 펌웨어를 거쳐 한 번 더 걸린다
    tok = lambda: {r["key"]: r for r in store.review(d)["impact"]["recheck"]}  # noqa: E731
    store.recheck(P, d["id"], "T01", tok()["T01"]["token"], "", KIM)
    store.recheck(P, d["id"], "FW", tok()["FW"]["token"], "", KIM)
    assert all(r["done"] for r in tok().values())


def test_circular_relations_end(store):
    it = lambda k, on: {"key": k, "kind": "cost", "title": k, "fields": {}, "print": k, "deps_by": KIM, "covers": [],  # noqa: E731
                        "deps": [{"kind": "cost", "keys": [on], "aspects": ["price"]}]}
    r = impact([{"key": "a", "title": "a", "kind": "cost", "aspects": ["price"], "print": "a2"}], {"a": it("a", "b"), "b": it("b", "a")}, {})
    assert {x["key"] for x in r["recheck"]} == {"a", "b"}


# ================================================================ 승인본 보존
def test_an_approved_baseline_cannot_change_by_any_path(store, tmp_path):
    base = seal(store, fill(store))
    before = store.items(base["id"])
    for call in (lambda: edit(store, base, "J2", x_mm="99"), lambda: store.remove_item(P, base["id"], "J2"),
                 lambda: store.set_relations(P, base["id"], {"J2": None}, KIM), lambda: store.drop(P, base["id"])):
        with pytest.raises(BaselineConflict):
            call()
    with closing(connect(tmp_path / "b.db")) as conn:
        for sql in ("UPDATE baselines SET reason='x'", "DELETE FROM baselines", "UPDATE baseline_items SET title='x'", "DELETE FROM baseline_items",
                    f"INSERT INTO baseline_items(baseline_id,item_key,kind,title,set_by,set_at) VALUES ('{base['id']}','z','part','z','','')"):
            with pytest.raises(sqlite3.DatabaseError):
                conn.execute(sql)
    assert store.items(base["id"]) == before
    d = draft(store, base)
    edit(store, d, "J2", x_mm="13.2")
    assert store.items(base["id"])["J2"]["fields"]["x_mm"] == "12"


def test_approval_needs_the_same_content_and_no_open_recheck(store):
    base = seal(store, fill(store))
    d = draft(store, base)
    with pytest.raises(BaselineConflict, match="달라진 내용이 없습니다"):
        seal(store, d)
    seen = store.review(d)["fingerprint"]
    edit(store, d, "J2", unit_price="1300")
    with pytest.raises(BaselineConflict, match="그 사이"):
        store.approve(P, d["id"], seen, LEAD, "lead")
    with pytest.raises(BaselineConflict, match="시제품 견적"):
        seal(store, d)
    r = store.review(d)["impact"]["recheck"][0]
    store.recheck(P, d["id"], r["key"], r["token"], "차액 확인", KIM)
    done = seal(store, d)
    assert done["status"] == "approved" and done["seq"] == 2 and done["approved_role"] == "lead"
    assert store.review(done)["impact"]["recheck"][0]["done"]["note"] == "차액 확인"  # 승인할 때의 판정이 남는다


def test_unknown_items_can_be_approved_only_with_a_reason(store):
    d = draft(store, seal(store, fill(store, confirm=False)))
    edit(store, d, "J2", x_mm="13.2")
    with pytest.raises(ValueError, match="이유"):
        seal(store, d)
    assert seal(store, d, "첫 시제품이라 관계는 다음 판에서 정리")["approve_note"].startswith("첫 시제품")


def test_verification_is_not_inherited_by_new_content_or_another_board_revision(store):
    b = fill(store)
    store.verify(P, b["id"], "FW", store.items(b["id"])["FW"]["print"], "실물 1대 동작 확인", KIM)
    a = seal(store, b)
    state = lambda x, k="FW": store.review(x)["items"][k]["verified"]["state"]  # noqa: E731
    assert state(a) == "ok" and state(a, "T01") == "none"  # 승인했다고 검증된 것은 아니다
    d = draft(store, a)
    assert state(d) == "ok"
    edit(store, d, "R03", value="5초")
    assert state(d) == "recheck"
    it = store.items(d["id"])["FW"]
    store.put_item(P, d["id"], "FW", {"kind": "firmware", "title": it["title"]}, KIM, source=src("새 펌웨어"))
    assert state(d) == "none"
    other = draft(store, a, rev="B판")
    assert state(other) == "other_rev"


# ================================================================ BASE-01: 판본이 섞이지 않는다
def test_switching_between_a_and_b_mixes_nothing(store):
    a = seal(store, fill(store))
    b = draft(store, a, rev="B판")
    edit(store, b, "J2", x_mm="13.2")
    store.put_item(P, b["id"], "J9", {"kind": "part", "title": "B판에만 있는 부품", "fields": {"mpn": "SYN-B"}}, KIM)
    store.remove_item(P, b["id"], "회의")
    first = {x["id"]: store.review(x) for x in (a, b)}
    for x in (a, b, a, b):  # 번갈아 열어도 늘 같은 내용
        assert store.review(x) == first[x["id"]]
    ia, ib = first[a["id"]]["items"], first[b["id"]]["items"]
    assert (ia["J2"]["fields"]["x_mm"], ib["J2"]["fields"]["x_mm"]) == ("12", "13.2")
    assert "J9" not in ia and "회의" in ia and "J9" in ib and "회의" not in ib
    assert not first[a["id"]]["changes"] and {c["key"]: c["change"] for c in first[b["id"]]["changes"]} == {"J2": "changed", "J9": "added", "회의": "removed"}
    assert a["work_id"] != b["work_id"] and (b["board_rev"], b["seq"]) == ("B판", 1)


def test_projects_and_boards_stay_apart(store):
    a, other = fill(store), fill(store, pid="p18")
    second = fill(store, board="센서 보드")
    edit(store, second, "J2", x_mm="77")
    assert store.items(a["id"])["J2"]["fields"]["x_mm"] == "12"
    assert store.get(P, other["id"]) is None and {b["id"] for b in store.list(P)} == {a["id"], second["id"]}
    with pytest.raises(KeyError):
        store.put_item(P, other["id"], "J2", {"kind": "part", "title": "J2", "fields": {"x_mm": "1"}}, KIM)


def test_one_draft_per_board_revision_and_base_must_be_the_last_approved(store):
    a1 = seal(store, fill(store))
    d = draft(store, a1)
    with pytest.raises(BaselineConflict, match="이미 열린"):
        draft(store, a1)
    edit(store, d, "회의")
    edit(store, d, "R05", value="2초")
    for r in store.review(d)["impact"]["recheck"]:
        store.recheck(P, d["id"], r["key"], r["token"], "", KIM)
    a2 = seal(store, d)
    with pytest.raises(BaselineConflict, match="기준판 02"):
        draft(store, a1)
    with pytest.raises(ValueError, match="왜"):
        draft(store, a2, reason="")
    d3 = draft(store, a2)
    store.drop(P, d3["id"])
    assert store.get(P, d3["id"]) is None and draft(store, a2)["seq"] == 4  # 버린 번호를 다시 쓰지 않는다


def test_simultaneous_edits_do_not_overwrite(store):
    b = fill(store)
    v = b["version"]
    store.put_item(P, b["id"], "R03", {"kind": "requirement", "title": "LED 점등 시간", "fields": {"value": "4초"}}, KIM, version=v)
    with pytest.raises(BaselineConflict, match="다른 사람"):
        store.put_item(P, b["id"], "R03", {"kind": "requirement", "title": "LED 점등 시간", "fields": {"value": "6초"}}, LEAD, version=v)
    assert store.items(b["id"])["R03"]["fields"]["value"] == "4초"


def test_numbers_and_kinds_are_consistent():
    assert clean_fields("part", {"x_mm": "3.0", "unit_price": "1,200", "mpn": " A  1 "}) == {"x_mm": "3", "unit_price": "1200", "mpn": "A 1"}
    assert item_print({"kind": "part", "fields": clean_fields("part", {"x_mm": "3.0"})}) == item_print({"kind": "part", "fields": clean_fields("part", {"x_mm": 3})})
    for bad in ("가운데", "nan", "inf"):
        with pytest.raises(ValueError):
            clean_fields("part", {"x_mm": bad})
    assert set(RULES) == set(KINDS)
    for kind in KINDS:  # 제안하는 성격은 그 종류가 실제로 바꿀 수 있는 것이어야 한다
        assert all(set(d["aspects"]) <= emits(d["kind"]) for d in suggest(kind))


# ================================================================ 엔진
def test_only_approved_values_reach_the_ai_prompt(settings):
    engine = make_engine(settings)
    project = engine.bb.get_project(P, "합성 과제")
    ask = lambda: engine.runner.build_packed_prompt(project, "점등 시간을 검토해 줘", []).prompt  # noqa: E731
    before = ask()
    assert "project_baseline" not in before
    b = fill(engine.baselines)
    assert ask() == before  # 작업안만 있으면 아무것도 넣지 않는다
    base = seal(engine.baselines, b)
    text = ask()
    assert "R03 LED 점등 시간: 값 3초" in text and "X 좌표 12mm" in text
    assert "1200" not in text and "310000" not in text and "넣지 않은 항목 1개" in text  # 단가 · 견적은 보내지 않는다
    d = draft(engine.baselines, base)
    edit(engine.baselines, d, "R03", value="5초")
    text = ask()
    assert "값 3초" in text and "5초" not in text and "확정값이 아니다" in text
    engine.bb.close()


# ================================================================ 주소
@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="시험 팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김연구", role="member", discipline="hw")
    engine.bb.get_project(P, "합성 과제")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def ok(res, code=200):
    assert res.status_code == code, f"{res.status_code} {res.text[:300]}"
    return res.json()


U = f"/api/projects/{P}/baselines"


def open_a(client, who=KIM) -> dict:
    return ok(client.post(U, headers=H[who], json={"board": BOARD, "board_rev": "A판"}))


def put(client, card, who=KIM, code=200, **body) -> dict:
    return ok(client.put(f"{U}/{card['baseline']['id']}/items", headers=H[who], json=body), code)


def test_api_flow_newer_file_loose_files_and_history(client):
    up = lambda kind, data, rev: ok(client.post(f"/api/projects/{P}/design-box/files", headers=H[KIM], files={"file": (f"{rev}.dxf", data)},  # noqa: E731
                                                data={"kind": kind, "board": BOARD, "revision": rev}))["file"]
    mech = up("mech", housing_dxf().encode(), "H01")
    home = ok(client.get(U, headers=H[KIM]))
    assert [f["label"] for f in home["loose"]] == ["H01 · H01.dxf"] and home["baselines"] == [] and home["default_id"] == ""
    card = open_a(client)
    card = put(client, card, key="", new=True, kind="mech", title="상판 케이스", source={"type": "design_file", "id": mech["id"], "sha256": "거짓 지문"})
    assert client.engine.baselines.items(card["baseline"]["id"])["상판-케이스"]["source"]["sha256"] == mech["sha256"]  # 서버가 읽은 지문
    assert ok(client.get(U, headers=H[KIM]))["loose"] == []
    put(client, card, code=404, key="", new=True, kind="mech", title="없는 파일", source={"type": "design_file", "id": "dsf_none"})
    card = ok(client.post(f"{U}/{card['baseline']['id']}/approve", headers=H[LEAD], json={"fingerprint": card["fingerprint"]}))
    assert card["baseline"]["name"] == "기준판 01" and card["items"][0]["newer"] is None
    up("mech", housing_dxf(gap=0.5).encode(), "H02")
    card = ok(client.get(f"{U}/{card['baseline']['id']}", headers=H[KIM]))
    assert card["items"][0]["source"]["label"] == "H01 · H01.dxf" and card["items"][0]["newer"]["label"] == "H02 · H02.dxf"
    assert [f["label"] for f in ok(client.get(U, headers=H[KIM]))["loose"]] == ["H02 · H02.dxf"]  # 새 파일은 승인을 물려받지 않는다
    log = [r for r in ok(client.get("/api/changes", headers=H[LEAD], params={"project_id": P}))["items"] if r["entity"] == "baseline"]
    assert [r["verb"] for r in log] == ["기준 승인", "기준 항목 추가", "작업안 열기"] and log[0]["actor"]["name"] == "시험 팀장"


def test_api_checks_rights_each_time(client):
    card = open_a(client)
    bid = card["baseline"]["id"]
    card = put(client, card, key="R03", new=True, kind="requirement", title="점등 시간", fields={"value": "3초"})
    assert card["access"] == {"edit": True, "approve": False, "private": False}
    assert client.post(f"{U}/{bid}/approve", headers=H[KIM], json={"fingerprint": card["fingerprint"]}).status_code == 403
    assert client.get(f"/api/projects/p18/baselines/{bid}", headers=H[KIM]).status_code == 404
    ok(client.put(f"/api/admin/projects/{P}/private", headers=H[LEAD], json={"is_private": True}))
    for call in (client.get(U, headers=H[KIM]), client.get(f"{U}/{bid}", headers=H[KIM]),
                 client.put(f"{U}/{bid}/items", headers=H[KIM], json={"key": "R03", "kind": "requirement", "title": "x", "fields": {"value": "9"}})):
        assert call.status_code == 403  # 열어 둔 화면의 번호로도 열리지 않는다
    ok(client.put(f"/api/admin/projects/{P}/private", headers=H[LEAD], json={"is_private": False}))
    ok(client.put("/api/admin/permissions", headers=H[LEAD], json={"member": {"edit_project_plans": False}}))
    assert ok(client.get(f"{U}/{bid}", headers=H[KIM]))["access"]["edit"] is False
    assert client.put(f"{U}/{bid}/items", headers=H[KIM], json={"key": "R03", "kind": "requirement", "title": "x", "fields": {"value": "9"}}).status_code == 403


def test_lead_only_artifact_is_masked(client):
    from core.schemas import Actor, Artifact, SummaryCard
    bb = client.engine.bb
    path = bb.artifacts_dir(P) / "secret.md"
    bb.save_artifact(Artifact(artifact_id="art_secret", project_id=P, artifact_type="hw", author=Actor(id="a", name="합성", role="hw"), author_model="t:t",
                              summary=SummaryCard(headline="비공개 회로", key_findings=[]), content_path=str(path), status="verified"), "합성 본문")
    client.engine.ops.set_artifact_meta("art_secret", visibility="lead_only")
    assert ok(client.get(U, headers=H[KIM]))["loose"] == [] and len(ok(client.get(U, headers=H[LEAD]))["loose"]) == 1
    card = open_a(client, LEAD)
    card = put(client, card, LEAD, key="회로X", new=True, kind="board", title="비공개 증폭 회로", source={"type": "artifact", "id": "art_secret"})
    bid = card["baseline"]["id"]
    res = client.get(f"{U}/{bid}", headers=H[KIM])
    assert "비공개 증폭" not in res.text and "회로X" not in res.text and "art_secret" not in res.text and res.json()["items"][0]["hidden"]
    assert client.post(f"{U}/{bid}/items/remove", headers=H[KIM], json={"key": "회로X"}).status_code == 403
    assert "비공개 증폭" not in client.get("/api/changes", headers=H[KIM], params={"project_id": P}).text
    ok(client.post(f"{U}/{bid}/approve", headers=H[LEAD], json={"fingerprint": card["fingerprint"]}))
    assert "비공개" not in client.engine.baseline_text(P)


def test_created_read_verified_and_approved_are_separate_values(client):
    card = open_a(client)
    card = put(client, card, key="R03", new=True, kind="requirement", title="점등 시간", fields={"value": "3초"})
    bid, fp = card["baseline"]["id"], card["fingerprint"]
    card = ok(client.put(f"{U}/{bid}/read", headers=H[LEAD], json={"fingerprint": fp}))
    assert [r["email"] for r in card["readers"]] == [LEAD] and card["items"][0]["verified"]["state"] == "none" and card["baseline"]["status"] == "draft"
    card = ok(client.post(f"{U}/{bid}/approve", headers=H[LEAD], json={"fingerprint": fp}))
    assert card["baseline"]["status"] == "approved" and card["items"][0]["verified"]["state"] == "none"
    card = ok(client.post(f"{U}/{bid}/verify", headers=H[KIM], json={"key": "R03", "print": card["items"][0]["print"], "note": "합성 시험 1회"}))
    assert card["items"][0]["verified"]["note"] == "합성 시험 1회" and card["fingerprint"] == fp


def test_an_input_used_by_an_approved_baseline_is_kept(client):
    up = ok(client.post(f"/api/projects/{P}/inputs", headers=H[KIM], files={"file": ("시험.csv", b"t,v\n0,1\n")}, data={"category": "test_data"}))
    iid = (up.get("item") or up.get("input") or up)["id"]
    card = put(client, open_a(client), key="T01", new=True, kind="test", title="점등 시험", source={"type": "input", "id": iid})
    ok(client.post(f"{U}/{card['baseline']['id']}/approve", headers=H[LEAD], json={"fingerprint": card["fingerprint"]}))
    res = client.delete(f"/api/projects/{P}/inputs/{iid}", headers=H[LEAD])
    assert res.status_code == 409 and "기준판 01" in res.text
