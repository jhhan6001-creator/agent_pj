"""Platform 4.46.0: @AX 프로세스 도우미 · 회사 절차 문서 (ADR 057, 계획안 4.45 단계).

절차 문서 양식 · 해석, 질문 맞추기, 근거 필수 답, 미등록 질문 수집, 평가, 작성 담당, 할 일로 추가, Slack · API 를 본다.
절차 이름 · 본문 · 사람 이름은 모두 지어낸 것이다. 실제 절차는 저장소에 넣지 않고 운영 화면에서 등록한다.
"""
from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from adapters.slack_procedures import SlackProcedures
from core.api_server import create_app
from core.personal_notices import KINDS
from core.procedure_helper import ADD, BODY, CHECKLIST, OWNER, RATE, TEMPLATE
from core.procedures import Procedures, is_procedure_question, match_score, parse_procedure, template_text
from core.work_calendar import KST

from .conftest import make_engine

LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
WED_10 = datetime(2027, 1, 6, 10, 0, tzinfo=KST)
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e}
     for e in (LEAD, KIM, PARK)}
BODY_TEXT = """# 가상 장비 반출 신청
별칭: 장비 반출, 반출증
담당 부서: 가상 총무팀
필요 양식: 가상 반출 신청서, 가상 반입 확인서
소요 기간: 영업일 2일
근거: 가상 자산관리 규정 | https://example.com/rules/asset
## 단계
1. 반출 신청서를 작성한다
2. 팀장 결재를 받는다
3. 총무팀에 제출하고 반출증을 받는다
## 유의 사항
- 반입 시 확인서를 다시 낸다
"""


# ================================================================ 1. 양식 · 해석 · 맞추기
def test_parse_requires_title_steps_and_evidence():
    p, errors = parse_procedure(BODY_TEXT)
    assert errors == []
    assert p["title"] == "가상 장비 반출 신청" and p["aliases"] == ["장비 반출", "반출증"]
    assert p["dept"] == "가상 총무팀" and p["forms"] == ["가상 반출 신청서", "가상 반입 확인서"]
    assert p["steps"][2] == "총무팀에 제출하고 반출증을 받는다" and p["notes"] == ["반입 시 확인서를 다시 낸다"]
    assert p["sources"] == [{"label": "가상 자산관리 규정", "url": "https://example.com/rules/asset"}]
    _, errors = parse_procedure(template_text("가상 절차"))     # 빈 양식은 단계 · 근거가 없어 등록되지 않는다
    assert len(errors) == 2 and any("근거" in e for e in errors)
    p, _ = parse_procedure(BODY_TEXT.replace("https://example.com/rules/asset", "javascript:alert(1)"))
    assert p["sources"][0]["url"] == ""                        # http(s) 가 아닌 링크는 버린다


def test_question_detection_and_matching():
    assert is_procedure_question("장비 반출 어떻게 해?") and is_procedure_question("절차: 반출")
    assert not is_procedure_question("반출 신청서 양식으로 초안 작성해줘")   # 일을 시키는 말은 엔진 경로
    assert not is_procedure_question("이번 주 과제 진척 알려줘")
    assert match_score("가상 장비 반출 신청 절차 알려줘", ["가상 장비 반출 신청"]) == 1.0
    assert match_score("반출증 받으려면?", ["가상 장비 반출 신청", "반출증"]) == 1.0
    assert match_score("휴가 신청 방법", ["가상 장비 반출 신청"]) < 0.5


def test_store_add_body_versions_and_match(tmp_path):
    st = Procedures(tmp_path / "p.db")
    a, b = st.add(["가상 장비 반출 신청", "가상 시료 폐기", "가상 장비 반출 신청"])
    assert [p["title"] for p in st.list()] == ["가상 장비 반출 신청", "가상 시료 폐기"] and st.add(["가상 시료 폐기"]) == []
    cur, errors = st.set_body(a["id"], "# 가상 장비 반출 신청\n## 단계\n1. 하나")
    assert errors and cur["version"] == 0                       # 근거 없으면 저장하지 않음
    cur, errors = st.set_body(a["id"], BODY_TEXT)
    assert not errors and cur["version"] == 1 and cur["ready"] and "반출증" in cur["aliases"]
    st.set_body(a["id"], BODY_TEXT.replace("영업일 2일", "영업일 3일"))
    assert st.get(a["id"])["version"] == 2
    assert st.best_match("반출증 어떻게 받아?")[0]["id"] == a["id"]
    assert st.best_match("출장비 정산 방법")[0] is None
    st.update(b["id"], active=False)
    assert st.best_match("가상 시료 폐기 절차")[0] is None        # 뺀 절차로는 답하지 않는다
    st.close()


# ================================================================ 2. 흐름
@pytest.fixture
def engine(settings):
    settings.lead_emails = (LEAD,)
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    eng.ops.upsert_user(PARK, display_name="박설계", role="member", slack_user_id="UPARK")
    eng.bb.get_project("p_syn", "[합성] 가상 시제품")
    eng.mcp = None
    eng.notices.clock = lambda: WED_10
    return eng


def user(eng, email):
    return eng.ops.get_user(email)


def run(eng, coro):
    async def go():
        out = await coro
        await eng.drain_background(5)
        return out
    return asyncio.run(go())


def registered(eng):
    p = eng.procedure_helper.add_titles("1. 가상 장비 반출 신청\n2. 가상 시료 폐기", LEAD)
    eng.procedure_helper.set_body(p[0]["id"], BODY_TEXT, user(eng, LEAD))
    return p


def notices(eng, email, kind):
    rows = eng.notices._rows("SELECT * FROM personal_notices WHERE email=? AND kind=?", (email, kind))
    return [r["text"] for r in rows]


def test_answer_cites_evidence_and_offers_buttons(engine):
    h = engine.procedure_helper
    registered(engine)
    assert h.wants("장비 반출 어떻게 해?") and h.wants("절차: 아무거나")
    assert not h.wants("이 과제 어떻게 돼가?")                  # 절차 이름도 「절차 · 양식」 말도 없음 → 엔진 경로
    out = run(engine, h.answer("장비 반출 어떻게 해?", user(engine, KIM), slack_user="UKIM", place="channel"))
    flat = str(out["blocks"])
    assert out["ask"]["outcome"] == "answered" and "<https://example.com/rules/asset|가상 자산관리 규정>" in flat
    assert "1판" in flat and "가상 총무팀" in flat and "영업일 2일" in flat
    actions = [e["action_id"] for b in out["blocks"] if b["type"] == "actions" for e in b["elements"]]
    assert actions == [RATE, RATE, CHECKLIST]
    listed = run(engine, h.answer("절차: 등록된 절차 목록 알려줘", user(engine, KIM)))
    assert "가상 장비 반출 신청" in str(listed["blocks"]) and "가상 시료 폐기" not in str(listed["blocks"])


def test_missing_procedure_is_not_guessed_and_goes_to_lead(engine):
    h = engine.procedure_helper
    p = registered(engine)
    out = run(engine, h.answer("출장비 정산 절차 알려줘", user(engine, KIM)))
    assert out["ask"]["outcome"] == "none" and "등록된 절차 없음" in out["text"]
    h.edit(p[1]["id"], owner=PARK, by=LEAD)
    out = run(engine, h.answer("가상 시료 폐기 절차", user(engine, KIM)))
    assert out["ask"]["outcome"] == "empty" and "박설계" in out["text"] and "단계" not in str(out["blocks"])
    sent = notices(engine, LEAD, "procedure")
    assert len(sent) == 2 and "출장비 정산 절차 알려줘" in sent[0] and "본문 미등록" in sent[1]
    assert len(engine.procedures.open_reviews()) == 2
    h.close_review(out["ask"]["id"], LEAD)
    assert len(engine.procedures.open_reviews()) == 1


def test_rating_by_asker_only_and_inaccurate_goes_to_review(engine):
    h = engine.procedure_helper
    registered(engine)
    out = run(engine, h.answer("반출증 어떻게 받아?", user(engine, KIM)))
    aid = out["ask"]["id"]
    with pytest.raises(PermissionError):
        h.rate(aid, "helpful", user(engine, PARK))
    assert h.rate(aid, "helpful", user(engine, KIM))["review"] == ""
    ask = h.rate(aid, "inaccurate", user(engine, KIM), "소요 기간이 다름")
    assert ask["review"] == "open" and "소요 기간이 다름" in notices(engine, LEAD, "procedure")[0]
    blocks = h.rated_blocks(out["blocks"], ask)
    actions = [e["action_id"] for b in blocks if b["type"] == "actions" for e in b["elements"]]
    assert actions == [CHECKLIST] and "평가: 부정확함" in str(blocks)
    assert engine.procedures.stats() == {"asked": 1, "answered": 1, "helpful": 0, "inaccurate": 1, "open": 1}


def test_owner_gets_dm_and_only_owner_or_lead_writes_body(engine):
    h = engine.procedure_helper
    p = h.add_titles("가상 시료 폐기", LEAD)[0]
    with pytest.raises(ValueError):
        h.edit(p["id"], owner="ghost@example.com", by=LEAD)
    h.edit(p["id"], owner=PARK, by=LEAD)
    rows = engine.notices._rows("SELECT * FROM personal_notices WHERE ref=?", (f"procowner:{p['id']}",))
    assert rows and rows[0]["email"] == PARK and BODY in rows[0]["blocks_json"] and TEMPLATE in rows[0]["blocks_json"]
    body = BODY_TEXT.replace("가상 장비 반출 신청", "가상 시료 폐기")
    with pytest.raises(PermissionError):
        h.set_body(p["id"], body, user(engine, KIM))
    after, errors = h.set_body(p["id"], body, user(engine, PARK))
    assert not errors and after["version"] == 1
    got = engine.changes._rows("SELECT verb FROM change_log WHERE entity='procedure'")
    assert {"등록", "수정", "본문 등록"} <= {r["verb"] for r in got}


def test_checklist_needs_schedule_rights_or_project_owner(engine):
    h = engine.procedure_helper
    registered(engine)
    out = run(engine, h.answer("장비 반출 어떻게 해?", user(engine, KIM)))
    aid = out["ask"]["id"]
    assert h.checklist_projects(user(engine, KIM)) == []
    with pytest.raises(PermissionError):
        h.add_checklist(aid, "p_syn", user(engine, KIM))
    engine.ops.set_project_owner("p_syn", KIM, LEAD)
    assert [p["id"] for p in h.checklist_projects(user(engine, KIM))] == ["p_syn"]
    item = h.add_checklist(aid, "p_syn", user(engine, KIM))
    assert item["title"] == "[절차] 가상 장비 반출 신청" and item["owner_email"] == KIM
    assert "☐ 2. 팀장 결재를 받는다" in item["agenda_or_notes"] and "가상 자산관리 규정" in item["agenda_or_notes"]


def test_app_home_and_switch_off(engine):
    h = engine.procedure_helper
    p = registered(engine)
    h.edit(p[1]["id"], owner=PARK, by=LEAD)
    lead = str(h.home_section(user(engine, LEAD)))
    assert ADD in lead and OWNER in lead and "본문 등록 1/2건" in lead
    park = str(h.home_section(user(engine, PARK)))
    assert "내가 맡은 절차 문서" in park and BODY in park and ADD not in park
    assert {"procedure", "procedure_owner"} <= set(KINDS)
    engine.settings.procedure_helper_enabled = False
    assert not h.wants("절차: 반출") and h.home_section(user(engine, LEAD)) == []


# ================================================================ 3. Slack
class Client:
    def __init__(self) -> None:
        self.posted: list[dict] = []

    async def chat_postMessage(self, **kw):
        self.posted.append(kw)
        return {"ok": True, "ts": "1.0"}


def test_slack_handle_answers_members_only(engine):
    registered(engine)
    sp = SlackProcedures(SimpleNamespace(engine=engine))
    c = Client()
    run(engine, sp.handle(c, "C1", "9.0", "UKIM", "장비 반출 어떻게 해?", place="channel"))
    assert c.posted[0]["thread_ts"] == "9.0" and any(b["type"] == "actions" for b in c.posted[0]["blocks"])
    run(engine, sp.handle(c, "C1", "9.0", "UGUEST", "장비 반출 어떻게 해?", place="channel"))
    assert "AX 계정이 연결된 팀원만" in c.posted[1]["text"] and "blocks" not in c.posted[1]
    assert engine.procedures.stats()["asked"] == 1


# ================================================================ 4. API
def test_api(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    eng.mcp = None
    with TestClient(create_app(eng)) as c:
        assert c.post("/api/admin/procedures", json={"text": "가상 장비 반출 신청"}, headers=H[KIM]).status_code == 403
        pid = c.post("/api/admin/procedures", json={"text": "가상 장비 반출 신청"}, headers=H[LEAD]).json()["added"][0]["id"]
        assert c.put(f"/api/procedures/{pid}/body", json={"body": BODY_TEXT}, headers=H[KIM]).status_code == 403
        r = c.put(f"/api/procedures/{pid}/body", json={"body": "# 가상 장비 반출 신청"}, headers=H[LEAD])
        assert r.status_code == 422 and len(r.json()["detail"]["errors"]) == 2
        c.put(f"/api/admin/procedures/{pid}", json={"owner_email": KIM, "aliases": ["반출"]}, headers=H[LEAD])
        r = c.put(f"/api/procedures/{pid}/body", json={"body": BODY_TEXT}, headers=H[KIM])
        assert r.status_code == 200 and r.json()["procedure"]["version"] == 1
        assert [p["title"] for p in c.get("/api/procedures", headers=H[KIM]).json()["procedures"]] == ["가상 장비 반출 신청"]
        got = c.post("/api/procedures/ask", json={"question": "반출 어떻게 해?"}, headers=H[KIM]).json()
        assert got["procedure"]["parsed"]["dept"] == "가상 총무팀"
        rated = c.post(f"/api/procedures/asks/{got['ask']['id']}/rate", json={"rating": "inaccurate"}, headers=H[KIM])
        assert rated.json()["ask"]["review"] == "open"
        reviews = c.get("/api/admin/procedures", headers=H[LEAD]).json()["reviews"]
        assert c.post(f"/api/admin/procedures/reviews/{reviews[0]['id']}/close", headers=H[LEAD]).json()["ask"]["review"] == "done"
