"""RD-AX 5.0 작업 단위 11: 오른쪽 「내 작업」 패널과 축소 오피스 (ADR 080). 계정 · 과제 · 지시 · 실행 기록은 모두 합성이다."""
from __future__ import annotations

import sqlite3

import pytest

from core.background_jobs import SCOPE_FIELDS, BackgroundJobs, check_state, clean_scope
from core.ui_prefs import DEFAULTS, clean_prefs

from . import test_platform_4790_request_numbers as base
from .screen_code import needs_node, read, run_screen

LEAD, KIM, LEE = base.LEAD, base.KIM, base.LEE
client = base.client  # 같은 합성 서버(가상 엔진)를 쓴다
_h, _jobs, _wait_done = base._h, base._jobs, base._wait_done

FULL = {"role": "C", "origin": "[가상] 내 방", "target": "P17", "target_rev": "B안", "allowed": ["로그 A", "로그 B"],
        "output": "비교표 1개", "check": "같은 시험 조건", "limits": "10분 · 호출 3회", "stop_when": "조건 불일치"}


# ---------------------------------------------------------------- 맡긴 일의 범위 (v1.2 27.4)
def test_scope_is_cleaned_and_autonomous_work_needs_every_field(tmp_path):
    assert clean_scope({"role": "c", "origin": "  방 ", "allowed": ["a", " ", "b"], "evil": "x", "output": ""}) == \
        {"role": "C", "origin": "방", "allowed": ["a", "b"]}
    bg = BackgroundJobs(db_path=tmp_path / "jobs.db")
    with pytest.raises(ValueError) as e:
        bg.start(owner=KIM, project_id="P17", title="[가상] 빈 범위", scope={"role": "C", "origin": "내 방"})
    assert "target" in str(e.value) and bg.for_owner(KIM) == []  # 범위가 비면 작업이 서지 않는다
    ok = bg.start(owner=KIM, project_id="P17", title="[가상] 로그 두 개 비교", scope=FULL)
    assert ok["scope_missing"] == [] and ok["scope"]["allowed"] == ["로그 A", "로그 B"]
    plain = bg.start(owner=KIM, project_id="P17", title="[가상] 보통 지시", scope={"origin": "과제 지시"})
    assert plain["scope_missing"] == [k for k in SCOPE_FIELDS if k != "origin"]  # 자율 작업이 아니면 빈 칸은 빈 칸으로
    again = BackgroundJobs(db_path=tmp_path / "jobs.db")  # 재시작 뒤에도 범위가 남는다
    assert again.get(ok["job_id"])["scope"] == clean_scope(FULL)


def test_old_479_store_gets_new_columns(tmp_path):
    db = tmp_path / "jobs.db"
    bg = BackgroundJobs(db_path=db)
    old = bg.start(owner=KIM, project_id="P1", title="[가상] 옛 작업")
    bg.close()
    conn = sqlite3.connect(db)  # 4.79.0 모양으로 되돌린다
    for col in ("scope_json", "supplement_used", "stale_json"):
        conn.execute(f"ALTER TABLE job_refs DROP COLUMN {col}")
    conn.commit()
    conn.close()
    again = BackgroundJobs(db_path=db)
    j = again.for_owner(KIM)[0]
    assert j["job_id"] == old["job_id"] and j["scope"] == {} and j["stale_steps"] == [] and j["supplement_used"] is False


# ---------------------------------------------------------------- 중지 · 보완 한 번 · 기준 변경
def test_stop_one_job_owner_only_and_late_result_is_ignored(tmp_path):
    events: list[dict] = []
    bg = BackgroundJobs(notify=events.append, db_path=tmp_path / "jobs.db")
    a = bg.start(owner=KIM, project_id="P1", title="[가상] 긴 조사")
    assert bg.stop(a["job_id"], LEE) is None and bg.get(a["job_id"])["status"] == "running"  # 남의 작업
    out = bg.stop(a["job_id"], KIM)
    assert out["status"] == "failed" and out["result_kind"] == "cancelled" and events[-1]["job"]["check_state"] == "failed"
    late = bg.finish(a["job_id"], ok=True, result_kind="gate", run_id="run_late")
    assert late["result_kind"] == "cancelled" and not late["needs_review"]  # 중지 뒤 늦게 온 결과가 승인으로 이어지지 않는다
    assert bg.stop(a["job_id"], KIM)["result_kind"] == "cancelled"  # 두 번째 중지는 그대로


def test_supplement_is_allowed_once_per_running_job(tmp_path):
    bg = BackgroundJobs(db_path=tmp_path / "jobs.db")
    a = bg.start(owner=KIM, project_id="P17", title="[가상] 비교", scope=FULL)
    assert bg.supplement(a["job_id"]) is True
    assert bg.supplement(a["job_id"]) is False  # 같은 범위에서 한 번만
    assert BackgroundJobs(db_path=tmp_path / "jobs.db").get(a["job_id"]) is not None  # (재시작하면 멈춤으로 닫힌다)
    b = bg.start(owner=KIM, project_id="P17", title="[가상] 끝난 작업")
    bg.finish(b["job_id"], ok=True)
    assert bg.supplement(b["job_id"]) is False and bg.supplement("bg_none") is False


def test_basis_change_marks_only_the_named_steps_and_keeps_the_result(tmp_path):
    bg = BackgroundJobs(db_path=tmp_path / "jobs.db")
    a = bg.start(owner=KIM, project_id="P17", title="[가상] 정합 계산")
    bg.finish(a["job_id"], ok=True, result_url="/static/workspace/P17/out.md", run_id="run_a")
    bg.mark_seen(a["job_id"], KIM)
    out = bg.invalidate_steps(a["job_id"], ["개구 위치", "개구 위치", "공차"], reason="[가상] 기구 도면 B안으로 바뀜")
    assert out["stale_steps"] == ["개구 위치", "공차"] and out["check_state"] == "basis_changed"
    assert out["result_url"] == "/static/workspace/P17/out.md" and out["status"] == "done"  # 결과는 지우지 않는다
    assert check_state(BackgroundJobs(db_path=tmp_path / "jobs.db").get(a["job_id"])) == "basis_changed"
    r = bg.start(owner=KIM, project_id="P17", title="[가상] 도는 중")
    bg.invalidate_steps(r["job_id"], ["입력 정리"])
    done = bg.finish(r["job_id"], ok=True)
    assert done["check_state"] == "basis_changed"  # 도는 동안 바뀐 단계는 끝난 뒤에도 보인다
    f = bg.start(owner=KIM, project_id="P17", title="[가상] 중단됨")
    bg.stop(f["job_id"], KIM)
    assert bg.invalidate_steps(f["job_id"], ["x"])["stale_steps"] == []  # 중단 · 실패는 바꾸지 않는다


def test_revoked_project_jobs_are_hidden():
    bg = BackgroundJobs()
    bg.start(owner=KIM, project_id="P1", title="[가상] 보이는 과제")
    bg.start(owner=KIM, project_id="P9", title="[가상] 권한이 회수된 과제")
    assert [j["project_id"] for j in bg.for_owner(KIM, visible=lambda pid: pid != "P9")] == ["P1"]


# ---------------------------------------------------------------- 서버 주소
def test_stop_route_stops_only_after_the_run_really_stops(client, monkeypatch):
    c = client
    c.release.clear()
    r = c.post("/api/projects/P1/command", headers=_h(LEAD), json={"message": "[가상] 긴 비교"})
    jid = r.json()["job_id"]
    job = next(j for j in _jobs(c) if j["job_id"] == jid)
    assert job["scope"]["origin"] == "과제 지시" and job["scope"]["stop_when"]  # 아는 범위만 적는다
    assert "allowed" in job["scope_missing"]
    assert c.post(f"/api/me/jobs/{jid}/stop", headers=_h(KIM)).status_code in (403, 404)  # 남의 작업(지시 권한이 없어도 막힌다)
    monkeypatch.setattr(c.engine, "cancel", lambda pid: {"ok": False, "message": "[가상] 멈출 실행이 없습니다"})
    bad = c.post(f"/api/me/jobs/{jid}/stop", headers=_h(LEAD))
    assert bad.status_code == 409 and next(j for j in _jobs(c) if j["job_id"] == jid)["status"] == "running"  # 못 멈추면 그대로
    monkeypatch.setattr(c.engine, "cancel", lambda pid: {"ok": True, "run_id": "run_x", "message": "중단"})
    ok = c.post(f"/api/me/jobs/{jid}/stop", headers=_h(LEAD))
    assert ok.status_code == 200 and ok.json()["stopped"] and ok.json()["job"]["result_kind"] == "cancelled"
    c.release.set()  # 중지 뒤 결과가 늦게 온다
    done = _wait_done(c, jid)
    assert done["result_kind"] == "cancelled" and done["check_state"] == "failed"
    again = c.post(f"/api/me/jobs/{jid}/stop", headers=_h(LEAD))
    assert again.status_code == 200 and again.json()["stopped"] is False
    assert c.post("/api/me/jobs/bg_none/stop", headers=_h(LEAD)).status_code == 404


def test_copilot_delegation_names_where_it_came_from():
    from pathlib import Path
    api = (Path(__file__).resolve().parents[1] / "core" / "api_server.py").read_text(encoding="utf-8")
    assert 'origin="AX 코파일럿 대화"' in api and '"/api/me/jobs/{job_id}/stop"' in api


def test_panel_office_starts_folded_and_is_saved_per_account():
    assert DEFAULTS["panel_office_open"] is False
    assert clean_prefs({"panel_office_open": True})["panel_office_open"] is True
    assert clean_prefs({"panel_office_open": "yes"})["panel_office_open"] is False  # 참 · 거짓만


# ---------------------------------------------------------------- 화면: 묶음 · 말 · 범위 카드 · 축소 오피스 (순수 함수)
_J = """const j = (o) => ({ job_id: o.id || 'x', project_id: 'P1', title: '', kind: 'report', thread_id: '', source: 'web', message: '',
  started_at: o.s || '2027-01-02T01:00:00', finished_at: o.f || '', status: 'done', ...o });"""


@needs_node
def test_screen_groups_need_me_running_and_recent():
    got = run_screen({"lib/myWork.ts": "groupMyWork, workBadge, firstJob, jobWord"}, f"""(() => {{ {_J}
      const list = [j({{ id: 'a', check_state: 'seen', f: '2027-01-02T03:00:00' }}), j({{ id: 'b', needs_review: true, result_kind: 'clarify' }}),
        j({{ id: 'c', status: 'running' }}), j({{ id: 'd', stale_steps: ['개구'], f: '2027-01-02T02:00:00' }}),
        j({{ id: 'e', status: 'failed', result_kind: 'cancelled', f: '2027-01-02T04:00:00' }}), j({{ id: 'g', project_id: 'P2', f: '2027-01-02T05:00:00' }})];
      const all = groupMyWork(list), p2 = groupMyWork(list, 'project', 'P2');
      return {{ need: all.needMe.map(x => x.job_id), run: all.running.map(x => x.job_id), recent: all.recent.map(x => x.job_id), counts: all.counts,
        p2: p2.counts, badge: workBadge(all.counts), runBadge: workBadge({{ needMe: 0, running: 2, unread: 1, total: 3 }}), none: workBadge({{ needMe: 0, running: 0, unread: 0, total: 1 }}),
        first: firstJob(list).job_id, firstNoNeed: firstJob(list.filter(x => !['b', 'd'].includes(x.job_id))).job_id,
        words: list.map(x => jobWord(x).text) }};
    }})()""")
    assert got["need"] == ["d", "b"] or got["need"] == ["b", "d"]
    assert set(got["need"]) == {"b", "d"} and got["run"] == ["c"] and got["recent"] == ["g", "e", "a"]
    assert got["counts"] == {"needMe": 2, "running": 1, "unread": 2, "total": 6}  # 열지 않은 결과 g · 열지 않은 중단 e
    assert got["p2"] == {"needMe": 0, "running": 0, "unread": 1, "total": 1}
    assert got["badge"] == "내 답 필요 2" and got["runBadge"] == "진행 중 2" and got["none"] == ""
    assert got["first"] in ("b", "d") and got["firstNoNeed"] == "c"
    assert got["words"] == ["확인함", "답변 필요", "진행 중", "기준 변경", "중단", "확인 필요"]


@needs_node
def test_screen_scope_card_rows_and_mini_office():
    got = run_screen({"lib/myWork.ts": "scopeRows", "components/MiniOffice.tsx": "activeAgents, foldedLine",
                      "components/office/agents.ts": "deriveOffice"}, f"""(() => {{ {_J}
      const c = scopeRows(j({{ scope: {{ role: 'C', origin: '내 방', allowed: ['로그 A', '로그 B'] }} }}));
      const plain = scopeRows(j({{ scope: {{ origin: '과제 지시' }} }}));
      const now = Date.parse('2027-01-02T01:10:00Z');
      const ev = (agent, status, at) => ({{ agent_id: agent, status, message: '[가상] ' + agent, created_at: at, project_id: 'P1' }});
      const live = deriveOffice([ev('hw_designer', 'running', '2027-01-02T01:09:00Z'), ev('me_checker', 'running', '2027-01-02T01:08:00Z'),
        ev('reviewer', 'reviewing', '2027-01-02T01:07:00Z'), ev('fw_dev', 'failed', '2027-01-02T01:06:00Z'), ev('planner', 'done', '2027-01-02T01:05:00Z')], now);
      return {{ c: c.map(r => [r.key, r.value, r.missing]), plainMissing: plain.find(r => r.key === 'allowed').value,
        active: activeAgents(live).map(x => x.meta.id + ':' + x.row.state),
        folded: foldedLine([{{ agent: '회로' }}, {{ agent: '회로' }}, {{ agent: '' }}, {{ agent: '기구' }}, {{ agent: '검토' }}, {{ agent: 'PPT' }}]), empty: foldedLine([]) }};
    }})()""")
    c = dict((k, (v, m)) for k, v, m in got["c"])
    assert c["origin"] == ("내 방", False) and c["allowed"] == ("로그 A, 로그 B", False) and c["check"] == ("정하지 않음", True)
    assert got["plainMissing"] == "과제 기본 실행을 따름"
    assert got["active"][:2] == ["hw_eng:working", "me_eng:working"] and "reviewer:review" in got["active"]
    assert got["active"][-1] == "fw_eng:error" and not any(a.startswith("planner") for a in got["active"])  # 쉬는 에이전트는 빼고 오류는 뒤로
    assert got["folded"] == "회로 작업 · AX 엔진 작업 · 기구 작업 외 2" and got["empty"] == ""


def test_screen_wiring():
    app = read("App.tsx")
    assert "reloadMyJobs()" in app and "feedExec(" in app and "setBgJobs([]); clearExecs();" in app  # 어느 화면에서든 · 계정 전환 정리
    gc = read("components/GlobalCopilot.tsx")
    assert "<MyWorkPanel" in gc and "data-my-work-open" in gc and 'setPanelTab("chat")' in gc
    assert '"hidden" : "contents"' in gc  # 내 작업을 보는 동안에도 대화는 지우지 않는다
    desk = read("components/MorningDesk.tsx")
    assert "<BackgroundJobTray onOpen={onOpen} brief={!mobile} />" in desk and "mergeBgJobs(d.jobs)" in desk
    tray = read("components/BackgroundJobTray.tsx")
    assert "export function openJob" in tray and "openMyWork" in tray
    panel = read("components/MyWorkPanel.tsx")
    assert "api.stopMyJob" in panel and "twice(" in panel and "<MiniOffice" in panel
    mini = read("components/MiniOffice.tsx")
    assert "panel_office_open" in mini and "<Fold open={open}" in mini and "lazy" in mini and "AgentFace" in mini
    assert "에이전트가 처리 중인 일" in mini
