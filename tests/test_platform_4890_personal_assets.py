"""Platform 4.89.0: 개인방 그림 · PDF · 표 입력, 읽은 범위 · 실패 복구, 모델 경로 선택 (5.0 설계안 작업 단위 06, ADR 091).
자료 · 계정 · PC · 답은 모두 합성이다. 실제 개인 구독 · PC · 모델 대신 가짜 연결과 모의 LLM 을 쓴다."""
from __future__ import annotations

import base64
import io
import time

import pytest
from fastapi.testclient import TestClient

from core import me_ai_route as air
from core import me_assets as ma
from core.api_server import create_app
from core.me_assets import AssetError, AssetStore, pack_files, read_delimited
from core.me_rooms import RoomStore

from .conftest import make_engine
from .personal_route import provider, ready_status, use_personal
from .test_v092 import KIM_H, LEE_H

A, B = "acct_a", "acct_b"

TABLE = "항목\t전압(V)\t전류(mA)\n" + "\n".join(f"시료{i}\t3.{i}\t{'' if i == 4 else 100 + i}" for i in range(1, 12))


def pdf_bytes(blank_pages=(2, 3), pages=4) -> bytes:
    import fitz

    doc = fitz.open()
    for i in range(1, pages + 1):
        page = doc.new_page()
        if i in blank_pages:
            page.draw_rect(fitz.Rect(50, 50, 300, 300))  # 글자 없는 쪽(가상 도면)
        else:
            page.insert_text((72, 72), f"Synthetic page {i} spec note")
    out = doc.tobytes()
    doc.close()
    return out


def png_bytes(w=40, h=20) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(buf, format="PNG")
    return buf.getvalue()


def xlsx_bytes() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "측정"
    ws.append(["항목", "값(mm)"])
    ws.append(["가상 간격", 0.4])
    ws.append(["빈 값", None])
    hid = wb.create_sheet("숨김")
    hid.append(["보이면 안 됨"])
    hid.sheet_state = "hidden"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def data_url(raw: bytes, mime="application/octet-stream") -> str:
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


# ---------------------------------------------------------------- 형식별 읽기
def test_pasted_table_counts_rows_cols_and_keeps_blanks():
    r = read_delimited(TABLE)
    assert r.status == "ready" and r.summary.startswith("3열 12행을 읽었습니다.") and "빈 칸 1개" in r.summary
    assert "(빈칸)" in r.text and r.range["blank_cells"] == 1  # 빈 칸을 0으로 채우지 않는다
    long = "a,b\n" + "\n".join("1,2" for _ in range(ma.MAX_ROWS + 5))
    assert read_delimited(long).status == "partial" and "만 읽었습니다" in read_delimited(long).summary
    assert read_delimited("  \n ").status == "failed"


def test_pdf_reports_pages_read_and_textless_pages(tmp_path):
    p = tmp_path / "가상.pdf"
    p.write_bytes(pdf_bytes())
    r = ma.read_asset(p, "pdf")
    assert r.status == "partial" and r.summary.startswith("4쪽 중 2쪽을 읽었습니다.") and "2·3쪽은 글자가 없는 쪽" in r.summary
    assert "[p.1]" in r.text and "[p.4]" in r.text and r.range["pages_blank"] == [2, 3]
    q = tmp_path / "빈.pdf"
    q.write_bytes(pdf_bytes(blank_pages=(1, 2), pages=2))
    assert ma.read_asset(q, "pdf").status == "failed"


def test_xlsx_skips_hidden_sheet_and_reports_range(tmp_path):
    p = tmp_path / "가상.xlsx"
    p.write_bytes(xlsx_bytes())
    r = ma.read_asset(p, "xlsx")
    assert "숨김 시트 1개는 읽지 않았습니다" in r.summary and "보이면 안 됨" not in r.text
    assert r.range["sheets"][0]["range"] == "측정!A1:B3" and "(빈칸)" in r.text


def test_image_gets_display_copy_and_no_dimension_claim():
    r = ma.read_image(png_bytes(40, 20))
    assert r.status == "ready" and "40×20" in r.summary and "치수는 확정하지 않습니다" in r.summary and r.display[:4] == b"\x89PNG"
    assert ma.read_image(b"not an image").status == "failed"


def test_engineering_kept_by_name_and_legacy_failed(tmp_path):
    (tmp_path / "x.step").write_bytes(b"ISO-10303-21;")
    assert ma.read_asset(tmp_path / "x.step", "step").status == "kept"
    (tmp_path / "x.hwp").write_bytes(b"\xd0\xcf\x11\xe0xx")
    r = ma.read_asset(tmp_path / "x.hwp", "hwp")
    assert r.status == "failed" and "PDF" in r.summary


def test_upload_checks_type_size_and_signature():
    with pytest.raises(AssetError) as e:
        ma.check_upload("run.exe", b"MZ")
    assert e.value.code == "bad_type"
    with pytest.raises(AssetError) as e:
        ma.check_upload("가짜.pdf", b"PK\x03\x04")
    assert e.value.code == "mismatch"
    with pytest.raises(AssetError) as e:
        ma.check_upload("큰.txt", b"a" * (ma.MAX_BYTES + 1))
    assert e.value.status == 413


# ---------------------------------------------------------------- 저장소
@pytest.fixture()
def assets(tmp_path):
    return AssetStore(tmp_path / "a.db", tmp_path / "files")


def test_store_owner_only_process_replace_delete(assets, tmp_path):
    a = assets.create(A, "측정.csv", TABLE.encode())
    assert a["status"] == "checking" and "text" not in a
    done = assets.process(a["asset_id"])
    assert done["status"] == "ready" and done["summary"].startswith("3열 12행")
    with pytest.raises(AssetError) as e:
        assets.get(B, a["asset_id"])
    assert e.value.status == 404 and str(e.value) == ma.NOT_FOUND
    bad = assets.create(A, "깨진.pdf", b"%PDF-broken")
    assert assets.process(bad["asset_id"])["status"] == "failed"
    rep = assets.replace(A, bad["asset_id"], "다시.pdf", pdf_bytes(blank_pages=()))
    assert rep["revision"] == 2 and assets.process(bad["asset_id"])["status"] == "ready"  # 실패한 파일만 같은 번호로 다시
    path = assets.path_of(assets.row(A, a["asset_id"]))
    assert path.is_file() and assets.delete(A, a["asset_id"]) and not path.exists()


def test_room_purge_and_account_forget_remove_asset_files(tmp_path):
    rooms = RoomStore(tmp_path / "r.db")
    assets = AssetStore(tmp_path / "r.db", tmp_path / "files")
    rooms.purge_hooks.append(assets.purge_room)
    r = rooms.start_room(A, "자료 질문")
    a = assets.create(A, "메모.txt", "가상 메모".encode(), room_id=r["room"]["room_id"])
    p = assets.path_of(assets.row(A, a["asset_id"]))
    rooms.delete_room(A, r["room"]["room_id"])  # 휴지통: 자료는 남는다
    assert p.exists()
    rooms.delete_room(A, r["room"]["room_id"], purge=True)
    assert not p.exists() and assets.list(A, r["room"]["room_id"]) == []
    b = assets.create(A, "남은.txt", b"x")
    left = assets.path_of(assets.row(A, b["asset_id"]))
    rooms.forget_account(A)
    assert assets.list(A) == [] and not left.exists()


# ---------------------------------------------------------------- 경로 판정 (11.4 상태표)
def test_personal_state_table():
    assert air.personal_state(None)["state"] == "no_connect"
    assert air.personal_state(ready_status(route=""))["state"] == "no_pc"
    assert air.personal_state(ready_status(route="@reconnect"))["state"] == "reconnect"
    old = ready_status()
    old["devices"][0]["current"] = False
    assert air.personal_state(old)["state"] == "update"
    off = ready_status()
    off["devices"][0]["online"] = False
    assert air.personal_state(off)["state"] == "pc_offline"
    limited = ready_status()
    limited["devices"][0]["providers"] = [provider("codex", "openai", "GPT", cooling=True), provider("claude", "claude", "Claude", logged_in=False)]
    s = air.personal_state(limited)
    assert s["state"] == "limited" and not s["ready"]
    ok = air.personal_state(ready_status())
    assert ok["ready"] and ok["ready_families"] == ["openai", "claude", "gemini"]
    assert all(f["usage"] == "사용량 확인 불가" for f in ok["families"])  # 모르면 0이 아니라 「확인 불가」
    assert ok["capabilities"]["image_input"] is False and ok["capabilities"]["file_text"] is True
    rem = ready_status()
    rem["devices"][0]["providers"][0]["remaining"] = 0.42
    assert air.personal_state(rem)["families"][0]["usage"] == "남은 사용량 약 42%"


def test_decide_team_needs_consent_and_family_fallback_is_a_choice():
    ok = air.personal_state(ready_status())
    team = air.team_state("ok", vision=True)
    assert air.decide("team", ok, team, team_consent=False)["reason"] == "team_consent"
    d = air.decide("team", ok, team, team_consent=True)
    assert d["ok"] and d["image_input"]
    st = ready_status()
    st["devices"][0]["providers"][1]["logged_in"] = False
    d = air.decide("mine:claude", air.personal_state(st), team, team_consent=False)
    assert d["reason"] == "family_unavailable" and d["others"] == ["openai", "gemini"]
    rec = air.recovery("family_unavailable", others=d["others"])
    assert "GPT · Gemini" in rec["recovery"] and rec["recovery_actions"] == ["other_model", "later"]
    assert "team" not in air.recovery("no_pc", team_available=False)["recovery_actions"]
    assert air.team_state("budget", vision=True)["available"] is False


def test_pack_files_budget_names_and_deleted(assets):
    big = assets.create(A, "긴.txt", ("가" * 9000).encode())
    small = assets.create(A, "짧은.txt", "짧은 가상 메모".encode())
    img = assets.create(A, "사진.png", png_bytes())
    for x in (big, small, img):
        assets.process(x["asset_id"])
    rows = {a["asset_id"]: a for a in assets.rows(A, [big["asset_id"], small["asset_id"], img["asset_id"]])}
    meta = {k: {"asset_id": k, "name": v["name"], "revision": 1} for k, v in rows.items()}
    meta["a_gone"] = {"asset_id": "a_gone", "name": "지운.pdf"}
    ids = [big["asset_id"], img["asset_id"], "a_gone", small["asset_id"]]
    files, refs, images = pack_files(rows, meta, ids, [big["asset_id"], img["asset_id"]], image_input=False, files_allowed=True,
                                     display_path=assets.display_path_of)
    by = {r["asset_id"]: r for r in refs}
    assert by[big["asset_id"]]["sent"] == "part" and by[big["asset_id"]]["sent_chars"] == ma.FILE_BUDGET
    assert by[img["asset_id"]]["sent"] == "name" and images == []  # 그림을 받지 않는 경로: 이름만
    assert by["a_gone"]["status"] == "deleted" and by["a_gone"]["sent"] == "none"
    assert by[small["asset_id"]]["sent"] == "name"  # 예산을 다 써서 이름만
    _, refs2, images2 = pack_files(rows, meta, ids, [], image_input=True, files_allowed=False, display_path=assets.display_path_of)
    assert len(images2) == 1 and {r["asset_id"]: r for r in refs2}[small["asset_id"]]["sent"] == "name"


# ---------------------------------------------------------------- 서버 주소
def wait_asset(c, aid, h):
    for _ in range(200):
        a = c.get(f"/api/me/assets/{aid}", headers=h).json()["asset"]
        if a["status"] not in ("checking", "reading"):
            return a
        time.sleep(0.02)
    raise AssertionError("자료를 다 읽지 못했습니다")


def wait_turn(c, rid, tid, h):
    for _ in range(300):
        t = c.get(f"/api/me/rooms/{rid}/turns/{tid}", headers=h).json()["turn"]
        if t["status"] != "pending":
            return t
        time.sleep(0.02)
    raise AssertionError("답이 끝나지 않았습니다")


@pytest.fixture()
def app_engine(settings):
    settings.require_cf_access = True
    engine = make_engine(settings)
    app = create_app(engine)
    return app, engine


def test_api_table_then_question_sends_read_range_to_personal_model(app_engine):
    app, engine = app_engine
    with TestClient(app) as c:
        calls = use_personal(engine, app)
        a = c.post("/api/me/assets/table", json={"text": TABLE}, headers=KIM_H).json()["asset"]
        a = wait_asset(c, a["asset_id"], KIM_H)
        assert a["status"] == "ready" and a["summary"].startswith("3열 12행") and a["source"] == "paste"
        assert c.get(f"/api/me/assets/{a['asset_id']}", headers=LEE_H).status_code == 404  # 남의 자료는 없다
        r = c.post("/api/me/rooms", json={"text": "이 표에서 전류가 빈 시료는?", "asset_ids": [a["asset_id"]]}, headers=KIM_H).json()
        rid = r["room"]["room_id"]
        assert r["user"]["assets"][0]["summary"].startswith("3열 12행")
        t = wait_turn(c, rid, r["assistant"]["turn_id"], KIM_H)
        assert t["status"] == "done" and t["route_used"]["path"] == "personal" and t["route_used"]["provider"] == "GPT"
        prompt = calls[0]["prompt"]
        assert 'read="3열 12행을 읽었습니다.' in prompt and "(빈칸)" in prompt and "0으로 읽지 마라" in prompt
        assert t["refs"][0]["sent"] == "all" and t["refs"][0]["name"].endswith(".tsv")
        assert c.get(f"/api/me/assets?room_id={rid}", headers=KIM_H).json()["assets"][0]["asset_id"] == a["asset_id"]
        # 이 자료 빼고 다시: 참조에서 빠진다
        g = c.post(f"/api/me/rooms/{rid}/turns/{t['turn_id']}/regenerate", json={"exclude_asset_ids": [a["asset_id"]]}, headers=KIM_H).json()
        t2 = wait_turn(c, rid, g["assistant"]["turn_id"], KIM_H)
        assert t2["status"] == "done" and not t2.get("refs") and "<files>" not in calls[-1]["prompt"]
        # 남의 자료는 붙일 수 없다
        other = c.post("/api/me/assets/table", json={"text": "a,b\n1,2"}, headers=LEE_H).json()["asset"]
        bad = c.post(f"/api/me/rooms/{rid}/turns", json={"text": "남의 표", "parent_id": t2["turn_id"], "asset_ids": [other["asset_id"]]},
                     headers=KIM_H)
        assert bad.status_code == 404


def test_api_image_on_personal_route_asks_and_name_only_sends_name(app_engine):
    app, engine = app_engine
    with TestClient(app) as c:
        calls = use_personal(engine, app)
        img = c.post("/api/me/assets", json={"name": "화면.png", "data_url": data_url(png_bytes(), "image/png")}, headers=KIM_H).json()["asset"]
        img = wait_asset(c, img["asset_id"], KIM_H)
        assert img["has_display"] and c.get(f"/api/me/assets/{img['asset_id']}/file?display=1", headers=KIM_H).headers["content-type"] == "image/png"
        res = c.post("/api/me/rooms", json={"text": "이 화면 설명해 줘", "asset_ids": [img["asset_id"]]}, headers=KIM_H)
        assert res.status_code == 409
        d = res.json()["detail"]
        assert d["code"] == "image_unsupported" and d["options"][:2] == ["name_only", "send_without"]
        assert c.get("/api/me/rooms", headers=KIM_H).json()["rooms"] == []  # 고르기 전에는 방도 생기지 않는다
        r = c.post("/api/me/rooms", json={"text": "이 화면 설명해 줘", "asset_ids": [img["asset_id"]], "on_issue": "name_only"}, headers=KIM_H).json()
        t = wait_turn(c, r["room"]["room_id"], r["assistant"]["turn_id"], KIM_H)
        assert t["refs"][0]["sent"] == "name" and 'name="화면.png"' in calls[0]["prompt"] and "그림 속 내용" in calls[0]["prompt"]


def test_api_not_ready_and_failed_files_are_choices_not_room_blockers(app_engine):
    app, engine = app_engine
    with TestClient(app) as c:
        use_personal(engine, app)
        pending = c.post("/api/me/assets", json={"name": "늦은.txt", "data_url": data_url("가상".encode())}, headers=KIM_H).json()["asset"]
        engine.me_assets._set(pending["asset_id"], status="reading")  # 아직 읽는 중으로 고정
        res = c.post("/api/me/rooms", json={"text": "요약", "asset_ids": [pending["asset_id"]]}, headers=KIM_H)
        assert res.status_code == 409 and res.json()["detail"]["code"] == "assets_not_ready"
        assert res.json()["detail"]["options"] == ["send_when_ready", "send_without"]
        broken = c.post("/api/me/assets", json={"name": "깨진.pdf", "data_url": data_url(b"%PDF-broken")}, headers=KIM_H).json()["asset"]
        broken = wait_asset(c, broken["asset_id"], KIM_H)
        assert broken["status"] == "failed" and broken["status_label"] == "열 수 없음"
        engine.me_assets._set(pending["asset_id"], status="ready", text="가상", summary="글 2자를 읽었습니다.")
        res = c.post("/api/me/rooms", json={"text": "요약", "asset_ids": [pending["asset_id"], broken["asset_id"]]}, headers=KIM_H)
        assert res.json()["detail"]["code"] == "assets_failed" and res.json()["detail"]["options"] == ["retry", "send_without"]
        r = c.post("/api/me/rooms", json={"text": "요약", "asset_ids": [pending["asset_id"], broken["asset_id"]], "on_issue": "without"},
                   headers=KIM_H).json()
        assert [x["asset_id"] for x in r["user"]["assets"]] == [pending["asset_id"]]
        fixed = c.post(f"/api/me/assets/{broken['asset_id']}/retry", json={"name": "다시.pdf", "data_url": data_url(pdf_bytes(blank_pages=()))},
                       headers=KIM_H).json()["asset"]
        assert fixed["revision"] == 2 and wait_asset(c, broken["asset_id"], KIM_H)["status"] == "ready"


def test_api_pc_offline_keeps_question_and_offers_actions(app_engine):
    app, engine = app_engine
    with TestClient(app) as c:
        st = ready_status()
        st["devices"][0]["online"] = False
        calls = use_personal(engine, app, status=st)
        r = c.post("/api/me/rooms", json={"text": "오프라인 질문"}, headers=KIM_H).json()
        t = wait_turn(c, r["room"]["room_id"], r["assistant"]["turn_id"], KIM_H)
        assert t["status"] == "error" and t["reason"] == "pc_offline" and "질문은 보관했습니다" in t["recovery"]
        assert t["recovery_actions"] == ["connect", "later"] and calls == []  # 꺼진 PC를 30분 기다리지 않는다
        assert not [x for x in engine.llm.calls if x.get("kind") == "stream"]  # 팀 경로로 저절로 넘기지 않는다
        room = c.get(f"/api/me/rooms/{r['room']['room_id']}", headers=KIM_H).json()
        assert room["turns"][0]["content"] == "오프라인 질문"


def test_api_chosen_family_unavailable_and_actual_provider_note(app_engine):
    app, engine = app_engine
    with TestClient(app) as c:
        st = ready_status()
        st["devices"][0]["providers"][1]["logged_in"] = False  # Claude 로그인 만료
        use_personal(engine, app, status=st, source="agy")
        r = c.post("/api/me/rooms", json={"text": "질문", "model_route": "mine:claude"}, headers=KIM_H).json()
        rid = r["room"]["room_id"]
        assert r["room"]["model_route"] == "mine:claude"
        t = wait_turn(c, rid, r["assistant"]["turn_id"], KIM_H)
        assert t["reason"] == "family_unavailable" and t["other_families"] == ["openai", "gemini"] and "other_model" in t["recovery_actions"]
        c.patch(f"/api/me/rooms/{rid}", json={"model_route": "mine:openai"}, headers=KIM_H)
        g = c.post(f"/api/me/rooms/{rid}/turns/{t['turn_id']}/regenerate", json={}, headers=KIM_H).json()
        t2 = wait_turn(c, rid, g["assistant"]["turn_id"], KIM_H)
        assert t2["status"] == "done" and "고른 GPT 대신 Gemini로 답했습니다" in t2["route_used"]["note"]


def test_api_personal_failure_reasons(app_engine):
    from core.llm_clients import LLMError

    app, engine = app_engine
    with TestClient(app) as c:
        use_personal(engine, app, error=LLMError("개인 Gemini 사용 한도에 도달했습니다."))
        r = c.post("/api/me/rooms", json={"text": "한도"}, headers=KIM_H).json()
        t = wait_turn(c, r["room"]["room_id"], r["assistant"]["turn_id"], KIM_H)
        assert t["reason"] == "limited" and "일시 한도" in t["recovery"]
        use_personal(engine, app, answer="   ")
        g = c.post(f"/api/me/rooms/{r['room']['room_id']}/turns/{t['turn_id']}/regenerate", json={}, headers=KIM_H).json()
        t2 = wait_turn(c, r["room"]["room_id"], g["assistant"]["turn_id"], KIM_H)
        assert t2["reason"] == "model_empty" and "응답이 비어 있습니다" in t2["recovery"]


def test_api_team_route_needs_consent_and_can_take_image(app_engine):
    app, engine = app_engine
    with TestClient(app) as c:
        use_personal(engine, app)
        r = c.post("/api/me/rooms", json={"text": "첫 질문"}, headers=KIM_H).json()
        rid = r["room"]["room_id"]
        t = wait_turn(c, rid, r["assistant"]["turn_id"], KIM_H)
        no = c.patch(f"/api/me/rooms/{rid}", json={"model_route": "team"}, headers=KIM_H)
        assert no.status_code == 409 and no.json()["detail"]["code"] == "team_consent"
        room = c.patch(f"/api/me/rooms/{rid}", json={"model_route": "team", "team_consent": True}, headers=KIM_H).json()["room"]
        assert room["model_route"] == "team" and room["team_consent"]
        img = c.post("/api/me/assets", json={"name": "사진.png", "data_url": data_url(png_bytes(), "image/png"), "room_id": rid}, headers=KIM_H).json()["asset"]
        wait_asset(c, img["asset_id"], KIM_H)
        s = c.post(f"/api/me/rooms/{rid}/turns", json={"text": "그림 봐 줘", "parent_id": t["turn_id"], "asset_ids": [img["asset_id"]]},
                   headers=KIM_H).json()
        t2 = wait_turn(c, rid, s["assistant"]["turn_id"], KIM_H)
        assert t2["status"] == "done" and t2["route_used"]["path"] == "team" and t2["refs"][0]["sent"] == "image"
        assert any(x.get("kind") == "vision" and x.get("images") == 1 for x in engine.llm.calls)
        room = c.patch(f"/api/me/rooms/{rid}", json={"team_consent": False}, headers=KIM_H).json()["room"]
        assert room["model_route"] == "mine" and not room["team_consent"]  # 동의를 거두면 팀 경로도 꺼진다


def test_api_routes_preview_and_policy_block(app_engine, monkeypatch):
    app, engine = app_engine
    with TestClient(app) as c:
        use_personal(engine, app)
        routes = c.get("/api/me/ai-routes", headers=KIM_H).json()
        assert routes["personal"]["state"] == "ready" and routes["personal"]["pc"] == "가상PC"
        assert [m["id"] for m in routes["modes"]][:4] == ["mine", "mine:openai", "mine:claude", "mine:gemini"]
        assert "account" not in str(routes["personal"]).lower()
        a = c.post("/api/me/assets/table", json={"text": TABLE}, headers=KIM_H).json()["asset"]
        wait_asset(c, a["asset_id"], KIM_H)
        pv = c.post("/api/me/rooms/preview", json={"asset_ids": [a["asset_id"]]}, headers=KIM_H).json()
        assert pv["route"]["ok"] and pv["files"][0]["send"] == "content" and pv["shared_with_team"] is False
        monkeypatch.setenv("RDAX_PERSONAL_MODEL_FILES", "block")
        pv = c.post("/api/me/rooms/preview", json={"asset_ids": [a["asset_id"]]}, headers=KIM_H).json()
        assert pv["issue"]["code"] == "files_blocked"
        res = c.post("/api/me/rooms", json={"text": "정책", "asset_ids": [a["asset_id"]]}, headers=KIM_H)
        assert res.status_code == 409 and res.json()["detail"]["code"] == "files_blocked"
        monkeypatch.setenv("RDAX_ROOMS_TEAM_PATH", "off")
        assert "team" not in [m["id"] for m in c.get("/api/me/ai-routes", headers=KIM_H).json()["modes"]]


def test_api_asset_delete_and_other_account_isolation(app_engine):
    app, engine = app_engine
    with TestClient(app) as c:
        a = c.post("/api/me/assets", json={"name": "메모.md", "data_url": data_url("# 가상".encode())}, headers=KIM_H).json()["asset"]
        assert c.delete(f"/api/me/assets/{a['asset_id']}", headers=LEE_H).status_code == 404
        assert c.get(f"/api/me/assets/{a['asset_id']}/file", headers=LEE_H).status_code == 404
        f = c.get(f"/api/me/assets/{a['asset_id']}/file", headers=KIM_H)
        assert f.status_code == 200 and "attachment" in f.headers["content-disposition"] and "no-store" in f.headers["cache-control"]
        assert c.get("/api/me/assets?unattached=1", headers=LEE_H).json()["assets"] == []
        assert c.delete(f"/api/me/assets/{a['asset_id']}", headers=KIM_H).json()["deleted"] == a["asset_id"]
        assert c.get(f"/api/me/assets/{a['asset_id']}", headers=KIM_H).status_code == 404
        bad = c.post("/api/me/assets", json={"name": "x.exe", "data_url": data_url(b"MZ")}, headers=KIM_H)
        assert bad.status_code == 400


# ---------------------------------------------------------------- 화면 판단 (lib/assets.ts)
from .screen_code import needs_node, read, run_screen  # noqa: E402

ASSETS = "lib/assets.ts"


@needs_node
def test_screen_issue_choices_ref_lines_and_send_target():
    got = run_screen({ASSETS: "assetIssue, refLine, partialRef, routeUsedLine, sendTarget, looksLikeTable, otherFamily, assetTone, precheck"}, """({
      img: assetIssue({code: 'image_unsupported', message: 'm', asset_ids: ['a1'], options: ['name_only', 'send_without', 'use_team']}),
      wait: assetIssue({code: 'assets_not_ready', options: ['send_when_ready', 'send_without']}).options.map(o => o.label),
      none: assetIssue({code: 'busy'}),
      part: refLine({asset_id: 'a', name: 'x.pdf', status: 'partial', summary: '18쪽 중 16쪽을 읽었습니다.', sent: 'part', sent_chars: 6000}),
      gone: refLine({asset_id: 'b', name: '지운.pdf', status: 'deleted', summary: '', sent: 'none'}),
      isPart: [partialRef({status: 'ready', sent: 'all'}), partialRef({status: 'ready', sent: 'name'})],
      used: routeUsedLine({mode: 'mine', path: 'personal', label: '', provider: 'Claude', note: '고른 GPT 대신 Claude로 답했습니다'}),
      team: routeUsedLine({mode: 'team', path: 'team', label: ''}),
      target: sendTarget({personal: {label: 'PC 대기 · 내 PC가 응답하지 않음'}, modes: [{id: 'mine', label: '내 AI · 자동 선택', available: false, reason_label: 'PC 대기'}]}, 'mine', 2),
      table: [looksLikeTable('a\\tb\\n1\\t2'), looksLikeTable('그냥 글\\n두 줄')],
      other: [otherFamily(['openai', 'gemini'], 'mine:openai'), otherFamily([], 'mine')],
      tone: [assetTone('failed'), assetTone('partial'), assetTone('ready'), assetTone('reading')],
      big: precheck('큰.pdf', 16 * 1024 * 1024),
    })""")
    assert [o["label"] for o in got["img"]["options"]] == ["파일 이름만 보내기", "해당 파일 빼고 보내기", "팀 경로로 바꾸기"]
    assert got["wait"] == ["준비되면 보내기", "해당 파일 빼고 보내기"] and got["none"] is None
    assert got["part"] == "18쪽 중 16쪽을 읽었습니다. · 일부 보냄(앞 6,000자)" and got["gone"] == "지운.pdf · 지운 자료"
    assert got["isPart"] == [False, True]
    assert got["used"].startswith("내 Claude (내 PC 연결)") and got["team"] == "팀 경로"
    assert got["target"] == "전송 대상 내 AI · 자동 선택 · PC 대기 · 자료 2개 · 팀에 공유되는 항목 없음"
    assert got["table"] == [True, False] and got["other"] == ["gemini", ""]
    assert got["tone"] == ["danger", "warn", "accent", "run"] and "15MB" in got["big"]


def test_screen_keeps_files_off_the_browser_and_shows_choices():
    for f in ("components/RoomAttach.tsx", "lib/assets.ts", "api/rooms.ts", "pages/MyRoomsPage.tsx"):
        src = read(f)
        assert "localStorage" not in src and "sessionStorage" not in src, f
    ui = read("components/RoomAttach.tsx") + read("pages/MyRoomsPage.tsx") + read("lib/assets.ts")
    for word in ("자료 추가", "이 파일만 다시 올리기", "참조한 자료", "이 자료 빼고 다시", "원본 열기", "준비되면 보내기", "해당 파일 빼고 보내기",
                 "팀 사용량", "답한 경로", "일부만 읽음"):
        assert word in ui, word
