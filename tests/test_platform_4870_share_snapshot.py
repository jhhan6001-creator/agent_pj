"""Platform 4.87.0: 팀에 제안 · 공유 사본 · 아이디어방 · 간단한 중복 대조 (5.0 설계안 작업 단위 07, ADR 089).

완료 조건: 사진 일부와 고른 문장만 동료에게 도달. 인수: 사본에 원문 · 사적 링크 · 개인 성향 · 다른 과제 수치 0.
자료 · 계정 · 과제 · 답은 모두 합성이다. 실제 연구 원문 · 도면 · 제품명은 쓰지 않는다.
"""
from __future__ import annotations

import base64
import io
import json
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from core import me_share as sh
from core.api_server import create_app
from core.idea_room import IdeaStore
from core.me_share import ShareError, ShareStore

from .conftest import make_engine
from .personal_route import use_personal
from .test_v092 import KIM, KIM_H, LEE, LEE_H

ANSWER = ("버튼 수명 시험은 가상 시료 3종으로 나눠 보는 편이 좋습니다.\n"
          "매주 수요일 시제품을 15분 시연하고 결정사항만 기록하세요.\n"
          "개인적으로는 지난번 회의가 너무 길었던 것 같습니다.")


# ---------------------------------------------------------------- 순수 함수
def test_quotes_must_be_in_the_turn():
    assert sh.verify_quotes(ANSWER, ["매주 수요일 시제품을 15분 시연하고 결정사항만 기록하세요."]) == [
        "매주 수요일 시제품을 15분 시연하고 결정사항만 기록하세요."]
    with pytest.raises(ShareError) as e:
        sh.verify_quotes(ANSWER, ["다른 방에서 한 말"])
    assert e.value.code == "quote_not_in_turn"
    # 마크다운 기호만 다른 경우는 같은 문장으로 본다
    assert sh.verify_quotes("**굵게** 쓴 문장입니다.", ["굵게 쓴 문장입니다."])


def test_split_sentences_skips_table_rules():
    s = sh.split_sentences("첫 문장입니다. 둘째 문장입니다.\n|---|---|\n\n셋째")
    assert s == ["첫 문장입니다.", "둘째 문장입니다.", "셋째"]


def test_scan_blocks_secret_private_link_other_project_and_asks_for_contacts():
    flags = sh.scan({"fields.proposal": "api_key=abcd1234efgh 와 https://rdax.example/api/me/rooms/r1 참고, 가상과제B 수치와 비교",
                     "quotes.0": "연락은 tester@example.com 또는 010-1234-5678"},
                    other_projects={"가상과제B": "가상과제B"})
    kinds = {f["kind"] for f in flags}
    assert {"secret", "private_link", "other_project", "contact"} <= kinds
    assert all(f["blocking"] for f in flags if f["kind"] != "contact")
    assert not any(f["blocking"] for f in flags if f["kind"] == "contact")
    # 공개 링크는 강조하지 않는다
    assert sh.scan({"x": "https://www.example.org/guide"}, other_projects={}) == []


def test_learn_lines_accept_only_generalized_procedure():
    flags = sh.scan({"learn.approach": "개구 중심을 1.20 mm 옮겨 비교", "learn.missed": "내가 자주 덜렁대서 놓침"},
                    other_projects={}, learn_keys=["learn.approach", "learn.missed"])
    assert {f["kind"] for f in flags} == {"specific_value", "personal_trait"}
    ok = sh.scan({"learn.approach": "기준판과 현재판의 같은 항목을 먼저 대조한다"}, other_projects={}, learn_keys=["learn.approach"])
    assert ok == []


def test_duplicates_show_shared_words_not_probabilities():
    notes = [{"id": 1, "body": "시제품 수요일 시연 리뷰를 해 보자", "author_name": "가상A"},
             {"id": 2, "body": "배터리 온도 측정 방법", "author_name": "가상B"},
             {"id": 3, "body": "시제품 수요일 시연 리뷰", "author_name": "가상C", "withdrawn_at": "2027-01-01"}]
    d = sh.duplicates("매주 수요일 시제품 시연 리뷰", notes)
    assert [x["note_id"] for x in d] == [1]
    assert "시제품" in d[0]["shared_words"] and "%" not in d[0]["reason"] and "score" not in d[0]


def png_bytes(w=100, h=80) -> bytes:
    from PIL import Image

    im = Image.new("RGB", (w, h), (20, 200, 20))
    im.paste((250, 10, 10), (0, 0, 50, 40))   # 왼쪽 위 빨강
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def test_crop_keeps_only_marked_region_and_paints_masks():
    from PIL import Image

    raw, w, h = sh.crop_image(png_bytes(), {"x": 0.5, "y": 0.5, "w": 0.5, "h": 0.5},
                              [{"x": 0.5, "y": 0.5, "w": 0.1, "h": 0.1}])
    assert (w, h) == (50, 40)
    with Image.open(io.BytesIO(raw)) as im:
        assert im.getpixel((2, 2)) == (0, 0, 0)          # 가린 곳은 실제로 칠했다
        assert im.getpixel((40, 30)) == (20, 200, 20)
        assert (250, 10, 10) not in {im.getpixel((x, y)) for x in range(0, 50, 5) for y in range(0, 40, 5)}  # 영역 밖 빨강 없음
        assert not im.info.get("exif") and not im.text
    with pytest.raises(ShareError):
        sh.crop_image(png_bytes(), {"x": 0, "y": 0, "w": 0.01, "h": 0.01})


# ---------------------------------------------------------------- API
def data_url(raw: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(raw).decode()


def wait_asset(c, aid, h):
    for _ in range(200):
        a = c.get(f"/api/me/assets/{aid}", headers=h).json()["asset"]
        if a["status"] not in ("checking", "reading"):
            return a
        time.sleep(0.02)
    raise AssertionError("자료가 준비되지 않았습니다")


def wait_turn(c, rid, tid, h):
    for _ in range(300):
        t = c.get(f"/api/me/rooms/{rid}/turns/{tid}", headers=h).json()["turn"]
        if t["status"] != "pending":
            return t
        time.sleep(0.02)
    raise AssertionError("답이 끝나지 않았습니다")


@pytest.fixture()
def world(settings):
    settings.require_cf_access = True
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, slack_user_id="UKIM", display_name="김가상", role="member")
    engine.ops.upsert_user(LEE, slack_user_id="ULEE", display_name="이가상", role="member")
    app = create_app(engine)
    with TestClient(app) as c:
        calls = use_personal(engine, app, answer=ANSWER)
        p1 = c.post("/api/ideas", headers=KIM_H, json={"name": "가상 리뷰 실험", "note": "합성 과제"}).json()["project_id"]
        p2 = c.post("/api/ideas", headers=KIM_H, json={"name": "가상과제B", "note": "다른 합성 과제"}).json()["project_id"]
        img = c.post("/api/me/assets", json={"name": "시제품.png", "data_url": data_url(png_bytes())}, headers=KIM_H).json()["asset"]
        img = wait_asset(c, img["asset_id"], KIM_H)
        r = c.post("/api/me/rooms", json={"text": "기억해: 답은 짧게"}, headers=KIM_H).json()
        rid = r["room"]["room_id"]
        t0 = wait_turn(c, rid, r["assistant"]["turn_id"], KIM_H)
        r2 = c.post(f"/api/me/rooms/{rid}/turns", json={"text": "이 사진 보고 리뷰 방법 제안해 줘", "parent_id": t0["turn_id"],
                                                        "asset_ids": [img["asset_id"]], "on_issue": "name_only"}, headers=KIM_H).json()
        t = wait_turn(c, rid, r2["assistant"]["turn_id"], KIM_H)
        assert t["status"] == "done" and t["content"] == ANSWER
        yield {"c": c, "engine": engine, "p1": p1, "p2": p2, "rid": rid, "turn": t, "img": img, "calls": calls}


def body(w, **kw):
    b = {"room_id": w["rid"], "turn_id": w["turn"]["turn_id"], "project_id": w["p1"], "title": "수요일 시제품 리뷰",
         "quotes": ["매주 수요일 시제품을 15분 시연하고 결정사항만 기록하세요."],
         "fields": {"proposal": "2주간 운영 후 결정 대기 사유를 돌아본다"},
         "images": [{"asset_id": w["img"]["asset_id"], "rect": {"x": 0.5, "y": 0.5, "w": 0.5, "h": 0.5},
                     "masks": [{"x": 0.9, "y": 0.9, "w": 0.1, "h": 0.1}]}]}
    b.update(kw)
    return b


def test_only_marked_photo_part_and_chosen_sentences_reach_colleague(world):
    c, p1 = world["c"], world["p1"]
    pv = c.post("/api/me/handoffs/preview", json=body(world), headers=KIM_H)
    assert pv.status_code == 200, pv.text
    pv = pv.json()
    assert pv["ready"] and pv["recipient_view"]["source_label"] == sh.SOURCE_LABEL
    assert pv["excluded"]["other_turns"] >= 2 and pv["excluded"]["unselected_sentences"] == 2 and pv["excluded"]["original_images"] == 1
    f = pv["recipient_view"]["files"][0]
    assert (f["width"], f["height"]) == (50, 40)
    assert c.get(f["url"], headers=KIM_H).headers["content-type"] == "image/png"
    assert c.get(f["url"], headers=LEE_H).status_code == 404       # 보내기 전 사본은 본인만
    # 확인 번호 없이 · 틀린 번호로는 보내지 않는다
    assert c.post(f"/api/me/handoffs/{pv['preview_id']}/submit", json={"confirm": "x"}, headers=KIM_H).json()["detail"]["code"] == "confirm_mismatch"
    s = c.post(f"/api/me/handoffs/{pv['preview_id']}/submit", json={"confirm": pv["confirm"]}, headers=KIM_H).json()
    assert s["snapshot_label"].startswith("S-") and s["project_id"] == p1
    again = c.post(f"/api/me/handoffs/{pv['preview_id']}/submit", json={"confirm": pv["confirm"]}, headers=KIM_H).json()
    assert again["repeated"] and again["note_id"] == s["note_id"]          # 두 번 눌러도 한 건

    # 동료(이가상)가 아이디어방에서 본다
    room = c.get(f"/api/projects/{p1}/idea", headers=LEE_H).json()
    notes = [n for n in room["notes"] if n.get("snapshot_id")]
    assert len(notes) == 1
    n = notes[0]
    assert "매주 수요일 시제품을 15분 시연하고 결정사항만 기록하세요." in n["body"]
    assert "버튼 수명" not in n["body"] and "회의가 너무 길었던" not in n["body"] and "답은 짧게" not in n["body"]
    assert world["rid"] not in json.dumps(n, ensure_ascii=False) and world["turn"]["turn_id"] not in json.dumps(n, ensure_ascii=False)
    assert sh.SOURCE_LABEL in n["body"] and n["author_email"] == KIM
    assert len(n["files"]) == 1 and n["files"][0]["kind"] == "image"
    raw = c.get(n["files"][0]["url"], headers=LEE_H).content
    from PIL import Image

    with Image.open(io.BytesIO(raw)) as im:
        assert im.size == (50, 40) and im.getpixel((48, 38)) == (0, 0, 0)  # 표시한 영역만, 가린 곳은 칠함
    snap = c.get(f"/api/projects/{p1}/shares/{s['snapshot_id']}", headers=LEE_H).json()
    assert snap["quotes"] == ["매주 수요일 시제품을 15분 시연하고 결정사항만 기록하세요."]
    assert "room_id" not in snap and "turn_id" not in snap and snap["team_learning"] is False  # 팀 학습 동의 기본 꺼짐
    # 팀 표에는 개인방 · 발화 번호가 없다
    with sqlite3.connect(world["engine"].settings.db_path) as db:
        cols = [r[1] for r in db.execute("PRAGMA table_info(share_snapshots)")]
        assert "room_id" not in cols and "turn_id" not in cols
    # 본인 방에는 접수 번호가 돌아온다. 남에게는 전달 기록이 없다
    mine = c.get(f"/api/me/handoffs?room_id={world['rid']}", headers=KIM_H).json()
    assert mine["count"] == 1 and mine["handoffs"][0]["snapshot_label"] == s["snapshot_label"] and mine["handoffs"][0]["visible"]
    assert c.get("/api/me/handoffs", headers=LEE_H).json()["count"] == 0
    assert c.get(f"/api/me/handoffs?room_id={world['rid']}", headers=LEE_H).status_code == 404


def test_other_people_cannot_preview_from_my_room_or_image(world):
    c = world["c"]
    r = c.post("/api/me/handoffs/preview", json=body(world), headers=LEE_H)
    assert r.status_code == 404
    # 지어낸 문장은 거절
    r = c.post("/api/me/handoffs/preview", json=body(world, quotes=["답변에 없던 문장"]), headers=KIM_H)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "quote_not_in_turn"


def test_blocking_flags_stop_submit_until_fixed(world):
    c = world["c"]
    pv = c.post("/api/me/handoffs/preview", json=body(world, fields={"proposal": "가상과제B 결과와 같이 보자"}), headers=KIM_H).json()
    assert not pv["ready"] and any(f["kind"] == "other_project" for f in pv["blocking"])
    r = c.post(f"/api/me/handoffs/{pv['preview_id']}/submit", json={"confirm": pv["confirm"]}, headers=KIM_H)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "preview_blocked"
    # 연락처는 그대로 보내기를 고르면 보낸다
    pv = c.post("/api/me/handoffs/preview", json=body(world, fields={"proposal": "문의는 helper@example.com"}), headers=KIM_H).json()
    assert not pv["ready"]
    pv = c.post("/api/me/handoffs/preview", json=body(world, fields={"proposal": "문의는 helper@example.com"}, allow_contacts=True),
                headers=KIM_H).json()
    assert pv["ready"]


def test_new_preview_expires_old_confirmation(world):
    c = world["c"]
    a = c.post("/api/me/handoffs/preview", json=body(world), headers=KIM_H).json()
    b = c.post("/api/me/handoffs/preview", json=body(world, title="고친 제목"), headers=KIM_H).json()
    assert a["confirm"] != b["confirm"]
    r = c.post(f"/api/me/handoffs/{a['preview_id']}/submit", json={"confirm": a["confirm"]}, headers=KIM_H)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "preview_expired"


def test_duplicate_candidates_and_attach_to_existing_note(world):
    c, p1 = world["c"], world["p1"]
    c.post(f"/api/projects/{p1}/idea/notes", headers=LEE_H, json={"text": "수요일마다 시제품 시연 리뷰를 해 보면 어떨까", "files": []})
    pv = c.post("/api/me/handoffs/preview", json=body(world, images=[]), headers=KIM_H).json()
    assert pv["duplicates"] and "시제품" in pv["duplicates"][0]["shared_words"]
    target = pv["duplicates"][0]["note_id"]
    pv2 = c.post("/api/me/handoffs/preview", json=body(world, images=[], mode="attach", note_id=target), headers=KIM_H).json()
    s = c.post(f"/api/me/handoffs/{pv2['preview_id']}/submit", json={"confirm": pv2["confirm"]}, headers=KIM_H).json()
    assert s["parent_note_id"] == target
    n = next(n for n in c.get(f"/api/projects/{p1}/idea", headers=LEE_H).json()["notes"] if n.get("snapshot_id"))
    assert n["parent_note_id"] == target


def test_withdraw_keeps_team_record_and_room_purge_keeps_snapshot(world):
    c, p1, engine = world["c"], world["p1"], world["engine"]
    pv = c.post("/api/me/handoffs/preview", json=body(world), headers=KIM_H).json()
    s = c.post(f"/api/me/handoffs/{pv['preview_id']}/submit", json={"confirm": pv["confirm"]}, headers=KIM_H).json()
    assert c.post(f"/api/me/handoffs/{s['handoff_id']}/withdraw", headers=LEE_H).status_code == 404
    w = c.post(f"/api/me/handoffs/{s['handoff_id']}/withdraw", headers=KIM_H).json()
    assert w["ok"]
    n = next(n for n in c.get(f"/api/projects/{p1}/idea", headers=LEE_H).json()["notes"] if n.get("snapshot_id"))
    assert n["withdrawn_at"] and n["digest"] == ""
    with sqlite3.connect(engine.settings.db_path) as db:
        verbs = [r[0] for r in db.execute("SELECT verb FROM change_log WHERE entity='idea_note' AND entity_id=?", (str(n["id"]),))]
    assert "남김" in verbs and "철회" in verbs                      # 보내기 · 철회 모두 의견 이력에 남는다
    from core.idea_room import DraftIn
    _, notes, _ = c.app.state.idea_store.add_draft(p1, KIM, "김가상", DraftIn())
    assert all(x["id"] != n["id"] for x in notes)                   # 철회한 사본은 제안서 초안에 넣지 않는다
    # 방 영구 삭제: 본인 전달 기록만 지우고 팀 사본은 남는다
    c.delete(f"/api/me/rooms/{world['rid']}", headers=KIM_H)
    c.delete(f"/api/me/rooms/{world['rid']}?purge=true", headers=KIM_H)
    assert c.get("/api/me/handoffs", headers=KIM_H).json()["count"] == 0
    assert c.get(f"/api/projects/{p1}/shares/{s['snapshot_id']}", headers=LEE_H).status_code == 200


def test_store_requires_idea_table_columns(tmp_path):
    db = tmp_path / "x.db"
    IdeaStore(db)
    ShareStore(db, tmp_path / "stage")
    cols = {r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(idea_notes)")}
    assert {"snapshot_id", "parent_note_id", "withdrawn_at"} <= cols


def test_only_live_idea_rooms_receive(world):
    c, p1, engine = world["c"], world["p1"], world["engine"]
    with sqlite3.connect(engine.settings.db_path) as db:
        db.execute("UPDATE projects SET lifecycle_stage='ACTIVE' WHERE project_id=?", (p1,))
    r = c.post("/api/me/handoffs/preview", json=body(world), headers=KIM_H)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_idea_room"


def test_screens_offer_share_and_show_snapshot_marks():
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "dashboard" / "src"
    page = (src / "pages" / "MyRoomsPage.tsx").read_text(encoding="utf-8")
    sheet = (src / "components" / "ShareSheet.tsx").read_text(encoding="utf-8")
    idea = (src / "components" / "IdeaRoomPanel.tsx").read_text(encoding="utf-8")
    assert "팀에 제안" in page and "ShareSheet" in page and "meShare.withdraw" in page
    assert "받는 화면 미리보기" in sheet and "가릴 곳" in sheet and "팀 학습 자료로 써도 됩니다(기본 꺼짐)" in sheet
    assert "localStorage" not in sheet  # 사본 · 고른 문장을 브라우저에 두지 않는다
    assert "제안자가 제공한 발췌본" in idea and "제안자가 철회" in idea
