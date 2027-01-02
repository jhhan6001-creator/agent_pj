"""Platform 4.91.0: 개인방 → 진행 과제 「검토할 제안」 → 반영 → 원래 방 회신 한 건 완주 (5.0 단위 07 · 08, ADR 093 · 092).

단위 07 의 공유 사본 · 전달 기록 위에 과제 목적지를 얹었다. 자료는 모두 합성이다."""
from __future__ import annotations

import json
import sqlite3

from .test_platform_4900_share_snapshot import body, world  # noqa: F401 — 07 의 합성 방 · 답 · 그림을 그대로 쓴다
from .test_v092 import KIM_H, LEE_H

LEAD = "lead@example.com"
LEAD_H = {**KIM_H, "Cf-Access-Authenticated-User-Email": LEAD}


def ok(res, code=200):
    assert res.status_code == code, f"{res.status_code} {res.text[:300]}"
    return res.json()


def activate(w) -> dict:
    e = w["engine"]
    e.settings.lead_emails = (LEAD,)
    e.ops.upsert_user(LEAD, display_name="가상 팀장", role="lead")
    with sqlite3.connect(e.settings.db_path) as db:
        db.execute("UPDATE projects SET lifecycle_stage='ACTIVE' WHERE project_id=?", (w["p1"],))
    b = e.baselines.open(w["p1"], "가상 보드", "B판", "kim@example.com")
    e.baselines.put_item(w["p1"], b["id"], "J2", {"kind": "part", "title": "J2 커넥터", "fields": {"x_mm": "20.00"}}, "kim@example.com")
    return e.baselines.get(w["p1"], b["id"])


def to_project(w, b, **kw):
    base = dict(dest_kind="project", title="J2 개구 정렬", images=[],
                fields={"problem": "J2 중심이 개구에서 +1.20 mm 벗어남(가상)", "proposal": "개구 중심을 1.20 mm 옮긴 안을 비교"},
                target={"kind": "baseline_item", "baseline_id": b["id"], "item_key": "J2"},
                changes=[{"field": "x_mm", "after": "21.20", "before": "999"}])
    return body(w, **{**base, **kw})


def test_room_to_project_proposal_apply_and_citeable_return(world):  # noqa: F811
    c, p1, rid = world["c"], world["p1"], world["rid"]
    b = activate(world)
    pv = ok(c.post("/api/me/handoffs/preview", json=to_project(world, b), headers=KIM_H))
    assert pv["destination"]["kind"] == "project" and pv["destination"]["target"]["item_key"] == "J2"
    assert pv["destination"]["changes"][0]["before"] == "20"  # 화면이 보낸 이전 값(999)이 아니라 서버가 읽은 값
    assert 1 <= len(pv["placements"]["candidates"]) <= 3
    s = ok(c.post(f"/api/me/handoffs/{pv['preview_id']}/submit", json={"confirm": pv["confirm"]}, headers=KIM_H))
    assert s["dest_kind"] == "project" and s["proposal_number"] == "PRP-1" and s["snapshot_label"].startswith("S-")
    again = ok(c.post(f"/api/me/handoffs/{pv['preview_id']}/submit", json={"confirm": pv["confirm"]}, headers=KIM_H))
    assert again["repeated"] and again["proposal_id"] == s["proposal_id"]  # 두 번 눌러도 제안은 한 건
    # 팀 화면: 제안은 보이고 개인방 · 발화 번호는 없다. 아이디어방 의견은 만들지 않는다
    team = ok(c.get(f"/api/projects/{p1}/proposals", headers=LEE_H))
    assert [p["number"] for p in team["proposals"]] == ["PRP-1"]
    blob = json.dumps(team, ensure_ascii=False)
    assert rid not in blob and world["turn"]["turn_id"] not in blob and "제안자가 제공한 발췌본" in blob
    assert [n for n in ok(c.get(f"/api/projects/{p1}/idea", headers=LEE_H)).get("notes", []) if n.get("snapshot_id")] == []
    # 검토 → 채택(팀장) → 반영(변경 번호) → 검증
    U = f"/api/projects/{p1}/proposals/{s['proposal_id']}/actions"
    p = ok(c.get(f"/api/projects/{p1}/proposals/{s['proposal_id']}", headers=LEE_H))
    p = ok(c.post(U, headers=LEE_H, json={"action": "take", "decision_no": p["decision_no"]}))
    p = ok(c.post(U, headers=LEAD_H, json={"action": "adopt", "decision_no": p["decision_no"]}))
    p = ok(c.post(U, headers=LEE_H, json={"action": "apply", "mode": "write", "decision_no": p["decision_no"]}))
    cid = p["change"]["change_id"]
    assert world["engine"].baselines.items(b["id"])["J2"]["fields"]["x_mm"] == "21.2"
    p = ok(c.post(U, headers=LEAD_H, json={"action": "verify", "decision_no": p["decision_no"],
                                           "checks": [{"label": "측면 여유", "result": "0.62 mm 통과(가상)"}]}))
    # 원래 방으로: 그 방에서 보낸 제안의 결과만, 인용 문장에 변경 번호
    cards = ok(c.get(f"/api/me/rooms/{rid}/proposals", headers=KIM_H))["proposals"]
    assert [x["number"] for x in cards] == ["PRP-1"] and cards[0]["status"] == "verified"
    used = [r for r in cards[0]["returns"] if r["stage"] == "used"][0]
    assert f"변경 #{cid}" in used["cite"] and "X 좌표 20→21.2mm" in used["cite"]
    assert c.get(f"/api/me/rooms/{rid}/proposals", headers=LEE_H).status_code == 404  # 남의 방
    h = ok(c.get(f"/api/me/handoffs?room_id={rid}", headers=KIM_H))["handoffs"][0]
    assert h["dest_kind"] == "project" and h["status_label"] == "PRP-1 검증 완료"
    # 채택 뒤에는 방에서 철회하지 않는다
    w = c.post(f"/api/me/handoffs/{h['handoff_id']}/withdraw", headers=KIM_H)
    assert w.status_code == 409 and w.json()["detail"]["code"] == "not_withdrawable"


def test_withdraw_before_review_withdraws_the_proposal(world):  # noqa: F811
    c, p1 = world["c"], world["p1"]
    b = activate(world)
    pv = ok(c.post("/api/me/handoffs/preview", json=to_project(world, b), headers=KIM_H))
    s = ok(c.post(f"/api/me/handoffs/{pv['preview_id']}/submit", json={"confirm": pv["confirm"]}, headers=KIM_H))
    h = ok(c.get("/api/me/handoffs", headers=KIM_H))["handoffs"][0]
    assert ok(c.post(f"/api/me/handoffs/{h['handoff_id']}/withdraw", headers=KIM_H))["proposal_number"] == "PRP-1"
    assert ok(c.get(f"/api/projects/{p1}/proposals/{s['proposal_id']}", headers=LEE_H))["status"] == "withdrawn"


def test_destination_must_match_stage_and_target_is_checked(world):  # noqa: F811
    c = world["c"]
    r = c.post("/api/me/handoffs/preview", json=body(world, dest_kind="project", images=[]), headers=KIM_H)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_project"  # 아이디어방은 아이디어방으로
    b = activate(world)
    bad = to_project(world, b, target={"kind": "baseline_item", "baseline_id": b["id"], "item_key": "U99"})
    assert c.post("/api/me/handoffs/preview", json=bad, headers=KIM_H).status_code == 404
    assert c.post("/api/me/handoffs/preview", json=body(world, dest_kind="nowhere", images=[]), headers=KIM_H).status_code == 400
