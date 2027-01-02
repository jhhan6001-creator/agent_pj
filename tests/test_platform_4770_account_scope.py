"""Platform 4.77.0: 계정 · 역할 · 개인 / 팀 / 팀장 자료 경계 (5.0 설계안 작업 단위 01, ADR 078). 계정과 자료는 합성이다."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from core import data_scope as ds
from core.api_server import create_app
from core.ops_store import OpsStore

from .conftest import make_engine
from .screen_code import needs_node, read, run_screen
from .test_v092 import KIM, KIM_H, LEE, LEE_H, TUNNEL

A, B, L, L2 = "acct_a", "acct_b", "acct_lead", "acct_lead2"
MEMBER = ds.Subject(A, "member")
OTHER = ds.Subject(B, "member")
LEAD = ds.Subject(L, "lead", permissions={"manage_users_permissions": True})
LEAD2 = ds.Subject(L2, "lead", permissions={"manage_users_permissions": True})
SEES_P17 = lambda pid: pid == "P17"  # noqa: E731


# ---------------------------------------------------------------- 판정 (순수 함수)
def test_personal_is_owner_only_even_for_lead_and_ops():
    mine = ds.Resource("personal", owner=A)
    for act in ("read", "list", "write", "delete", "share", "export"):
        assert ds.decide(MEMBER, mine, act).allowed
        assert not ds.decide(OTHER, mine, act).allowed
        assert not ds.decide(LEAD, mine, act).allowed  # 팀장도 개인방 · 개인 초안 본문 · 제목 · 건수 불가(18.1 기본값)
    d = ds.decide(LEAD, mine)
    assert d.message == ds.NOT_FOUND and d.reason == "personal_not_owner"  # 사용자에게는 있는지조서 드러내지 않는 한 문장


def test_owner_missing_or_inactive_never_passes():
    assert not ds.decide(MEMBER, ds.Resource("personal")).allowed  # 소유자 없는 개인 자료는 아무도 못 본다
    assert not ds.decide(ds.Subject(A, "member", active=False), ds.Resource("personal", owner=A)).allowed
    assert not ds.decide(ds.Subject("", "member"), ds.Resource("personal", owner="")).allowed


def test_lead_private_is_author_lead_only():
    note = ds.Resource("lead_private", owner=L)
    assert ds.decide(LEAD, note).allowed
    assert not ds.decide(LEAD2, note).allowed  # 다른 팀장
    assert not ds.decide(ds.Subject(L, "member"), note).allowed  # 역할을 잃은 작성자(역할 회수)
    assert not ds.decide(MEMBER, note).allowed


def test_project_and_submitted_copies_follow_project_permission():
    assert ds.decide(MEMBER, ds.Resource("project", project_id="P17"), can_view_project=SEES_P17).allowed
    assert not ds.decide(MEMBER, ds.Resource("project", project_id="P18"), can_view_project=SEES_P17).allowed
    assert not ds.decide(MEMBER, ds.Resource("team_submitted", project_id="P17")).allowed  # 판정기 없이는 열지 않는다
    assert ds.decide(MEMBER, ds.Resource("team_submitted", project_id="P17"), can_view_project=SEES_P17).allowed


def test_ops_sees_status_without_body():
    d = ds.decide(LEAD, ds.Resource("ops"))
    assert d.allowed and not d.body
    assert not ds.decide(MEMBER, ds.Resource("ops")).allowed


def test_list_drops_titles_and_counts_of_others():
    rows = [{"id": 1, "owner": A, "title": "A의 개인 질문"}, {"id": 2, "owner": B, "title": "B의 개인 질문"},
            {"id": 3, "owner": "", "pid": "P17", "title": "P17 검토"}, {"id": 4, "owner": "", "pid": "P18", "title": "P18 검토"}]
    grade = lambda r: ds.Resource("project", project_id=r["pid"]) if r.get("pid") else ds.Resource("personal", owner=r["owner"])  # noqa: E731
    assert [r["id"] for r in ds.visible(MEMBER, rows, grade_of=grade, can_view_project=SEES_P17)] == [1, 3]
    assert [r["id"] for r in ds.visible(LEAD, rows, grade_of=grade, can_view_project=lambda _p: True)] == [3, 4]


def test_policy_defaults_are_marked_unconfirmed():
    p = ds.public_policy()
    assert p == {"personal_visibility": "owner_only", "project_auto_reference": False, "lead_reads_personal": False,
                 "ops_reads_personal_body": False, "lead_private_visibility": "author_only", "confirmed": False}
    with pytest.raises(ValueError):
        ds.Resource("secret")
    with pytest.raises(ValueError):
        ds.decide(MEMBER, ds.Resource("personal", owner=A), "approve")


# ---------------------------------------------------------------- 불변 계정 번호
def test_account_id_is_stable_moves_with_email_and_is_not_inherited(tmp_path):
    ops = OpsStore(tmp_path / "ops.db")
    a = ops.account_id(KIM)
    assert a.startswith("acct_") and ops.account_id(KIM.upper()) == a and ops.account_id("") == ""
    assert ops.account_id(LEE, create=False) == ""
    # 로그인 메일을 바꿔도 같은 번호(대화 소유자가 바뀌지 않음)
    assert ops.move_account_email(KIM, "kim.new@example.com") == a
    assert ops.account_id("kim.new@example.com") == a and ops.account_id(KIM, create=False) == ""
    ops.account_id(LEE)
    with pytest.raises(ValueError):
        ops.move_account_email("kim.new@example.com", LEE)  # 새 메일에 이미 다른 계정
    # 퇴사 · 삭제 뒤 같은 메일을 새 직원이 받으면 새 번호(개인 공간을 잇지 않음)
    ops.upsert_user(LEE, display_name="이", role="member")
    old = ops.account_id(LEE)
    assert ops.delete_user(LEE)
    assert ops.account_id(LEE, create=False) == ""
    fresh = ops.account_id(LEE)
    assert fresh and fresh != old
    # 다시 열어도 그대로
    ops.close()
    again = OpsStore(tmp_path / "ops.db")
    assert again.account_id("kim.new@example.com") == a and again.account_id(LEE) == fresh


# ---------------------------------------------------------------- 서버 응답
def test_auth_me_gives_opaque_account_key_and_unconfirmed_policy(settings):
    settings.require_cf_access = True
    engine = make_engine(settings)
    with TestClient(create_app(engine)) as c:
        kim, lee = c.get("/api/auth/me", headers=KIM_H).json(), c.get("/api/auth/me", headers=LEE_H).json()
        assert kim["account_key"] and lee["account_key"] and kim["account_key"] != lee["account_key"]
        assert c.get("/api/auth/me", headers=KIM_H).json()["account_key"] == kim["account_key"]
        stored = engine.ops.account_id(KIM)
        assert stored not in json.dumps(kim) and "kim" not in kim["account_key"]  # 저장 번호 · 메일을 열쇠에 담지 않는다
        assert kim["data_policy"]["confirmed"] is False and kim["data_policy"]["lead_reads_personal"] is False
        # 로그인하지 않은 요청은 열쇠가 없다
        assert c.get("/api/auth/me", headers=TUNNEL).json().get("account_key", "") == ""


def test_api_responses_are_private_per_login(settings):
    with TestClient(create_app(make_engine(settings))) as c:
        r = c.get("/api/auth/me", headers=KIM_H)
        assert r.headers["cache-control"] == "private, no-store" and "Cookie" in r.headers["vary"]
        r = c.get("/api/me/jobs", headers=KIM_H)
        assert "no-store" in r.headers["cache-control"] and "Cookie" in r.headers["vary"]
        assert "cache-control" not in {k.lower() for k in c.get("/").headers} or "no-store" not in c.get("/").headers.get("cache-control", "")


def test_jobs_of_one_account_do_not_reach_the_next(settings):
    engine = make_engine(settings)
    with TestClient(create_app(engine)) as c:
        engine.bgjobs.start(owner=KIM, project_id="", title="김의 개인 조사 · 가상", kind="research")
        assert any("김의 개인" in j["title"] for j in c.get("/api/me/jobs", headers=KIM_H).json()["jobs"])
        assert not any("김의 개인" in j["title"] for j in c.get("/api/me/jobs", headers=LEE_H).json()["jobs"])


# ---------------------------------------------------------------- 화면: 같은 PC 계정 전환
SCOPE = "lib/accountScope.ts"


@needs_node
def test_switch_action_decides_purge_reload_or_nothing():
    got = run_screen({SCOPE: "switchAction"}, """[
      switchAction(null, {key: 'k1', role: 'member'}),
      switchAction(null, {key: '', role: 'anonymous'}),
      switchAction({key: 'k1', role: 'member'}, {key: 'k1', role: 'member'}),
      switchAction({key: 'k1', role: 'member'}, {key: 'k2', role: 'member'}),
      switchAction({key: 'k1', role: 'member'}, {key: '', role: 'unregistered'}),
      switchAction({key: 'k1', role: 'lead'}, {key: 'k1', role: 'member'}),
      switchAction({key: 'k1', role: 'lead'}, {key: 'k1', role: 'member', preview: true}),
      switchAction({key: 'k1', role: 'member', preview: true}, {key: 'k1', role: 'lead'})]""")
    assert got == ["remember", "none", "none", "purge", "purge", "reload", "remember", "remember"]


@needs_node
def test_keys_to_drop_keeps_device_settings_only():
    got = run_screen({SCOPE: "keysToDrop"}, """keysToDrop(
      ['rdax.fontSize', 'rdax.theme', 'rdax.jobsSeen', 'rdax.deskSnooze', 'rdax.idea.seen.C1:1', 'rdax.devRole',
       'rdax.includeTest', 'rdax.onboarding.v1', 'rdax.onboarding.v1:k1', 'rdax.account', 'rdax.someNewKey', 'other.app'],
      ['rdax.nav', 'rdax.parts.C1:1', 'rdax.cal.owner', 'rdax.accountNotice', 'other.tab'])""")
    assert sorted(got["local"]) == sorted(["rdax.jobsSeen", "rdax.deskSnooze", "rdax.idea.seen.C1:1", "rdax.devRole",
                                           "rdax.includeTest", "rdax.onboarding.v1", "rdax.someNewKey"])
    assert sorted(got["session"]) == sorted(["rdax.nav", "rdax.parts.C1:1", "rdax.cal.owner", "rdax.accountNotice"])


SHIM = """
const mk = (init) => { const m = new Map(Object.entries(init)); return {
  get length() { return m.size; }, key: (i) => [...m.keys()][i] ?? null, getItem: (k) => m.has(k) ? m.get(k) : null,
  setItem: (k, v) => { m.set(k, String(v)); }, removeItem: (k) => { m.delete(k); }, dump: () => Object.fromEntries(m) }; };
"""


@needs_node
def test_switching_account_on_the_same_pc_clears_the_previous_person_and_reopens():
    got = run_screen({SCOPE: "applyAccount, perAccount"}, "(() => {" + SHIM + """
      globalThis.localStorage = mk({'rdax.account': JSON.stringify({key: 'kA', role: 'member'}), 'rdax.jobsSeen': '["job_a"]',
        'rdax.deskSnooze': '{"row:A의 치수 확인":"2027-01-03"}', 'rdax.fontSize': 'large', 'rdax.onboarding.v1:kA': 'done'});
      globalThis.sessionStorage = mk({'rdax.nav': '{"x":{"y":10}}', 'rdax.parts.P17': '{"led_count":"3"}'});
      let reopened = 0;
      const same = applyAccount({key: 'kA', role: 'member'}, () => reopened++);
      const sw = applyAccount({key: 'kB', role: 'member'}, () => reopened++);
      return { same, sw, reopened, local: localStorage.dump(), session: sessionStorage.dump(), onb: perAccount('rdax.onboarding.v1') };
    })()""")
    assert got["same"] is False and got["sw"] is True and got["reopened"] == 1
    assert set(got["local"]) == {"rdax.account", "rdax.fontSize", "rdax.onboarding.v1:kA"}  # 앞 사람의 작업 · 미룬 줄 제목은 없다
    assert json.loads(got["local"]["rdax.account"])["key"] == "kB" and got["session"] == {}
    assert got["onb"] == "rdax.onboarding.v1:kB"  # 새 사람은 빠른 시작을 본다


@needs_node
def test_logout_clears_and_does_not_loop():
    got = run_screen({SCOPE: "applyAccount"}, "(() => {" + SHIM + """
      globalThis.localStorage = mk({'rdax.account': JSON.stringify({key: 'kA', role: 'lead'}), 'rdax.devRole': 'member'});
      globalThis.sessionStorage = mk({});
      let n = 0;
      const first = applyAccount({key: '', role: 'unregistered'}, () => n++);
      const second = applyAccount({key: '', role: 'unregistered'}, () => n++);
      return { first, second, n, local: localStorage.dump() };
    })()""")
    assert got == {"first": True, "second": False, "n": 1, "local": {}}


def test_auth_gate_waits_while_reopening_and_onboarding_is_per_account():
    auth = read("context/AuthContext.tsx")
    assert "applyAccount(" in auth and "loading || reopening" in auth
    onb = read("components/OnboardingCard.tsx")
    assert "perAccount(" in onb and 'localStorage.setItem(key(), "done")' in onb
