"""Platform 4.93.0 · Engine 4.31.0: 펌웨어 근거 사슬 · 자연어 조건표 초안 · 검증 템플릿 (RD-AX 5.0 작업 단위 18, ADR 095).

완료 조건 「검증된 보드 한 종류의 전 과정 재현」을 합성 시험판 하나로 끝까지 돈다.
조건표(자연어 초안) → 필수 시험(호스트 gcc 로 실제 모듈 C 코드) → 대상 빌드 → HEX 검사 → 기록 후보 → 팀장 승인 → PC 기록(모의 Connect) →
실물 동작 → 시험 대조(합성 파형) → 검증 템플릿 → 새 보드에 적용.
대상 컴파일러(arm-none-eabi-gcc)는 이 작업 환경과 CI 에 없어 `build_gcc` 하나만 합성 HEX · ELF 를 내는 대역으로 바꾼다. 나머지는 실제 코드다.
보드 · 핀 · 시간 · 파형은 모두 가상 시험판 값이다.
"""
from __future__ import annotations

import io
import json
import secrets
import shutil
import struct
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import copilot_target, fw_chain as C
from core.api_server import create_app

from .conftest import make_engine

TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD, KIM = "lead@example.com", "kim@example.com"
L, K = ({**TUNNEL, "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM))
PID, PART, BOARD, BOARD2 = "p_chain", "GD32F310C8T6", "시험판 B", "시험판 C"
PC, MAKE, FLASH, LAB = "/api/worker/connect", f"/api/projects/{PID}/fw/make", f"/api/projects/{PID}/fw/flash", f"/api/projects/{PID}/lab"
CHAIN, TPL = f"/api/projects/{PID}/fw/chain", f"/api/projects/{PID}/fw/templates"
HOST_GCC = shutil.which("gcc") or shutil.which("cc")
need_host = pytest.mark.skipif(not HOST_GCC, reason="호스트 gcc 미설치 환경")
UID = "0123456789ABCDEF01234567"


def pin(sig, p, fn, level, verified=True):
    return {"signal_id": sig, "pin": p, "function": fn, "resource": "", "active_level": level, "voltage_v": None,
            "epistemic_state": "verified" if verified else "unverified"}


PINS = [pin("KEY1", "PA0", "gpio_in", "low"), pin("LED1", "PB1", "gpio_out", "high")]
TWO = PINS + [pin("KEY2", "PA1", "gpio_in", "low"), pin("LED2", "PB0", "gpio_out", "high")]
SAY = "KEY1 버튼을 1초 이상 누르면 LED1을 3초 켜고 자동으로 꺼 줘. 계속 누르면 한 번만 동작"


# ================================================================ 자연어 → 조건표 초안 (모델 0회)
def test_the_plan_example_becomes_a_ready_table_with_its_time_basis():
    d = C.draft_spec(SAY, PINS)
    assert d["ready"] and d["model_calls"] == 0 and not d["unsupported"]
    r = d["spec"]["rules"][0]
    assert (r["input"], r["output"], r["action"], r["hold_ms"], r["on_ms"], r["after"]) == ("KEY1", "LED1", "pulse", 1000, 3000, "wait_release")
    assert {f["field"] for f in d["filled"]} >= {"input", "output", "hold_ms", "on_ms", "after"}
    t = d["timeline"][0]  # 24.5: 0 → 30 → 1,030 켜짐 → 4,030 꺼짐, 기대 동작이지 측정값이 아니다
    assert t["expected"] and t["recognized"] == 30 and t["edges"][:2] == [{"t": 1030, "level": 1}, {"t": 4030, "level": 0}]
    assert "누른 순간부터" in t["basis"]


def test_blanks_are_asked_and_assumptions_are_shown():
    d = C.draft_spec("버튼을 누르면 5초 구동, 재입력 무시", PINS)  # 14.4 의 첫 시나리오
    r = d["spec"]["rules"][0]
    assert d["ready"] and (r["input"], r["output"], r["hold_ms"], r["on_ms"], r["after"]) == ("KEY1", "LED1", 0, 5000, "wait_release")
    assert [a["field"] for a in d["assumed"]] == ["output", "hold_ms"]  # 말하지 않은 출력 · 누름 시간을 고른 사실을 숨기지 않는다
    two = C.draft_spec("버튼을 누르면 LED를 3초 켜 줘", TWO)  # 후보가 둘이면 고르지 않고 묻는다
    asks = {q["field"]: q for q in two["questions"]}
    assert not two["ready"] and {"input", "output", "after"} <= set(asks)
    assert [c["value"] for c in asks["input"]["choices"]] == ["KEY1", "KEY2"]
    left = C.draft_spec("KEY1 누르면 LED1 켜고 꺼 줘", PINS)
    assert not left["ready"] and {q["field"] for q in left["questions"]} == {"on_ms", "after"}


@pytest.mark.parametrize("text, kind", [
    ("KEY1 짧게 누르면 LED1 켜고 길게 누르면 꺼 줘", "press_split"), ("LED1을 1초마다 깜빡여 줘", "blink"),
    ("KEY1 누르면 LED1 밝기를 반으로", "pwm"), ("온도 센서 값이 40도를 넘으면 LED1 켜기", "sensor"),
    ("KEY1 누르면 UART로 상태 보내기", "comm"), ("KEY1 과 KEY2 를 동시에 누르면 LED1 켜기", "combo")])
def test_behaviour_the_modules_cannot_express_is_sent_to_separate_review(text, kind):
    d = C.draft_spec(text, TWO)
    assert [u["kind"] for u in d["unsupported"]] == [kind] and "별도 구현 검토" in d["unsupported"][0]["why"]
    assert d["spec"]["rules"] == [] and not d["ready"]  # 가장 비슷한 조건으로 몰래 바꾸지 않는다


def test_one_supported_and_one_unsupported_sentence_keep_apart():
    d = C.draft_spec("KEY1 을 1초 누르면 LED1 을 2초 켜고 한 번만 동작. LED2 는 1초마다 깜빡여 줘", TWO)
    assert len(d["spec"]["rules"]) == 1 and d["spec"]["rules"][0]["on_ms"] == 2000 and d["unsupported"][0]["kind"] == "blink"


# ================================================================ 사슬 판정(순수 함수)
def _stages(**states):
    return [{"key": k, "name": n, "state": states.get(k, "ok"), "detail": f"{k} 설명"} for k, n in C.STAGES]


def test_the_headline_names_the_first_open_stage_only():
    assert C.headline(_stages(approve="waiting", write="none", behavior="none", lab="none")) == "빌드는 끝났습니다. 이 보드판에 대한 기록 승인이 남아 있습니다."
    assert C.headline(_stages(write="unknown", behavior="none")).startswith("기록 결과를 모릅니다")
    assert C.headline(_stages(behavior="none")) == "기록 검증은 통과했습니다. 실물 동작 확인이 남아 있습니다."
    assert C.headline(_stages(lab="none")).endswith("합격 판정용 시험 기록이 없습니다.")
    assert C.headline(_stages(spec="none")).startswith("조건표 · 필수 시험 근거가 없는 HEX")
    assert "전 과정이 기록으로 확인됩니다" in C.headline(_stages(), "REV 1.0")


def test_lab_counts_acceptance_only_and_the_latest_of_each_sample():
    def r(i, test, sample, verdict, purpose="acceptance", at="2027-01-02T00:00:0"):
        return {"id": i, "test_no": test, "sample_id": sample, "verdict": verdict, "purpose": purpose, "created_at": at}
    only_cmp = C._lab_stage([r("a", "T01", "A-01", "PASS", "comparison")])
    assert only_cmp["state"] == "none" and "비교용 1건" in only_cmp["detail"]
    later = C._lab_stage([r("a", "T01", "B-01", "FAIL", at="2027-01-02T00:00:01"), r("b", "T01", "B-01", "PASS", at="2027-01-02T00:00:02")])
    assert later["state"] == "ok" and later["tests"] == ["T01"]  # 같은 시료는 마지막 결과 하나
    mixed = C._lab_stage([r("a", "T01", "B-01", "PASS"), r("b", "T01", "B-02", "INDETERMINATE")])
    assert mixed["state"] == "unknown" and mixed["detail"].startswith("합격 판정용 2건 중 통과 1·실패 0·미판정 1")


# ================================================================ 전 과정 재현 (API)
def elf_of(image: bytes, at: int = 0x08000000) -> bytes:
    head = b"\x7fELF" + bytes([1, 1, 1]) + bytes(9) + struct.pack("<HHIIIIIHHHHHH", 2, 40, 1, at | 1, 52, 0, 0, 52, 32, 1, 40, 0, 0)
    return head + struct.pack("<IIIIIIII", 1, 84, at, at, len(image), len(image), 5, 4) + image


def hex_of(image: bytes, at: int = 0x08000000) -> bytes:
    def rec(addr: int, kind: int, data: bytes) -> str:
        raw = bytes([len(data), addr >> 8 & 0xFF, addr & 0xFF, kind]) + data
        return ":" + (raw + bytes([-sum(raw) & 0xFF])).hex().upper()
    rows = [rec(0, 4, (at >> 16).to_bytes(2, "big"))] + [rec((at + i) & 0xFFFF, 0, image[i:i + 16]) for i in range(0, len(image), 16)]
    return ("\n".join([*rows, ":00000001FF"]) + "\n").encode()


def fake_build(work, *, out_dir, **_):
    """대상 컴파일러 대역: 설정 표에서 합성 이미지를 만든다(조건표가 바뀌면 HEX 도 바뀐다). 벡터는 RAM 8 KB · Thumb 시작 주소."""
    cfg = (Path(work) / "User" / "rdax_config.c").read_bytes()
    import hashlib
    image = bytes.fromhex("0020002009010008") + hashlib.sha256(cfg).digest() * 16
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    arts = {}
    for kind, data in (("hex", hex_of(image)), ("elf", elf_of(image)), ("bin", image), ("map", b"synthetic\n")):
        (out / f"firmware.{kind}").write_bytes(data)
        arts[kind] = {"path": str(out / f"firmware.{kind}")}
    vendor = any(Path(work).rglob("startup_gd32f3x0.s"))
    return {"status": "built", "startup": "vendor" if vendor else "rdax_minimal_core_vectors_only", "memory_fits": True,
            "flash_bytes": len(image), "ram_bytes": 64, "artifacts": arts}


class Tools:
    def __init__(self, real):
        self.real = real

    def __getattr__(self, name):
        return getattr(self.real, name)

    def require(self, tool_id):
        if tool_id == "arm_none_eabi_gcc":
            return {"status": "ok", "paths": {k: f"/synthetic/arm-none-eabi-{k}" for k in ("gcc", "objcopy", "size", "nm")}}
        if tool_id == "mingw_gcc" and HOST_GCC:
            return {"status": "ok", "paths": {"gcc": HOST_GCC}}
        return {"status": "tool_required", "missing_tool_id": tool_id}


@pytest.fixture
def c(settings, monkeypatch):
    settings.lead_emails = (LEAD,)
    settings.public_worker_url = "wss://pc.example.test/ws/worker"
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김펌웨어", role="member", discipline="fw")
    engine.bb.get_project(PID, "[합성] 버튼 · LED 시험판")
    import core.arm_gcc_builder as agb
    import core.toolchain_manager as tm

    monkeypatch.setattr(agb, "build_gcc", fake_build)
    real = tm.ToolchainManager
    tools = Tools(real(settings.data_dir / "toolchains"))
    monkeypatch.setattr(tm, "ToolchainManager", lambda *a, **k: tools)
    with TestClient(create_app(engine)) as client:
        client.engine = engine
        yield client


def ok(res, code=200):
    assert res.status_code == code, res.text[:400]
    return res.json()


SYN_STARTUP = "/* 합성 시험용 시작 파일 (제조사 파일 아님) */\n.syntax unified\n"


def bundle_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Board/Startup/startup_gd32f3x0.s", SYN_STARTUP)
        zf.writestr("Board/User/system_gd32f3x0.c", "/* 합성 */\nvoid SystemInit(void) { }\n")
    return buf.getvalue()


def chain(c, who=K, board=BOARD):
    return ok(c.get(CHAIN, params={"board": board}, headers=who))


def states(ch):
    return {s["key"]: s["state"] for s in ch["stages"]}


def wait(c, mid):
    for _ in range(400):
        m = ok(c.get(f"{MAKE}/{mid}", headers=K))
        if m["status"] != "running":
            return m
        time.sleep(0.05)
    raise AssertionError("만들기가 끝나지 않았습니다")


def wave(on_s: float, length_s: float, end=5.0, step=0.001) -> bytes:
    rows = ["Time (s),LED_EN (V)"]
    for i in range(int(round(end / step)) + 1):
        t = i * step
        rows.append(f"{t:.6f},{3.3 if on_s <= t < on_s + length_s else 0.0}")
    return ("\n".join(rows) + "\n").encode()


def measure(c, plan, data, sample, who=K, **body):
    up = ok(c.post(f"{LAB}/uploads", headers=who, files={"file": (f"{sample['sample_id']}.csv", data)}))
    pv = ok(c.post(f"{LAB}/plans/{plan['id']}/preview", headers=who, json={"upload": up["sha256"]}))
    return ok(c.post(f"{LAB}/plans/{plan['id']}/runs", headers=who, json={"upload": up["sha256"], "layout": pv["layout"], "sample": sample, **body}))


def pair(c):
    code = ok(c.post("/api/me/connect/pair", headers=K, json={}))["code"]
    token = ok(c.post(PC + "/claim", headers={**TUNNEL, "Authorization": "Bearer " + code}, json={"hostname": "LAB-01", "version": "0.16.0"}))["token"]
    return {**TUNNEL, "Authorization": "Bearer " + token}


def write_board(c, hid):
    """모의 Connect: 요청 → 받음 → 시작 → 읽은 값이 목표와 같음(검증 통과)."""
    pc = pair(c)
    did = ok(c.get(FLASH, headers=L))["pcs"][0]["id"]
    ok(c.put(f"/api/admin/fw-flash/pcs/{did}", json={"allowed": True}, headers=L))
    ok(c.put("/api/admin/fw-flash", json={"enabled": True}, headers=L))
    ok(c.post(FLASH + "/jobs", json={"hex_id": hid, "device_id": did}, headers=K))
    job = ok(c.post(PC + "/flash/pending", headers=pc))
    ask = {"attempt": secrets.token_hex(16), "label": "rev1.0", "uid": UID, "hex_sha256": job.get("sha256", ""), "before_sha256": "a" * 64,
           "desired_sha256": "d" * 64, "backup_sha256": "a" * 64, "pages": [0], "engine_sha256": "e" * 64, "connect": "0.16.0"}
    ok(c.post(f"{PC}/flash/{job['job']}/begin", json=ask, headers=pc))
    ok(c.post(f"{PC}/flash/{job['job']}/result", json={"attempt": ask["attempt"], "outcome": "verified", "readback_sha256": "d" * 64}, headers=pc))
    return job["job"]


PLAN = {"test_no": "T03", "req_key": "R03", "title": "점등 시간", "channel": "LED_EN", "quantity": "pulse", "unit": "ms",
        "target": "3000", "lower": "2950", "upper": "3050", "vih": "2.0", "vil": "0.8", "level_unit": "V"}


@need_host
def test_one_board_is_reproduced_from_table_to_lab_and_becomes_a_template(c):
    # 1. 보드 · 보드 묶음 · 기록 등록
    ok(c.put(f"/api/projects/{PID}/fw/boards", json={"board": BOARD, "mcu_part": PART, "bindings": PINS}, headers=K))
    src = ok(c.post(f"/api/projects/{PID}/fw/sources", files={"file": ("board.zip", bundle_zip())}, data={"board": BOARD, "revision": "묶음 01"}, headers=K))
    ok(c.put(FLASH + "/boards", json={"board": BOARD, "rev": "REV 1.0", "keep": [{"start": "0x0800FC00", "end": "0x0800FFFF", "label": "설정"}]}, headers=L))
    assert chain(c)["chains"] == []

    # 2. 하고 싶은 동작 글 → 초안 → 기존 조건표 저장(초안은 저장하지 않는다)
    d = ok(c.post(MAKE + "/draft", json={"board": BOARD, "text": SAY}, headers=K))
    assert d["ready"] and ok(c.get(MAKE, params={"board": BOARD}, headers=K))["spec"] is None
    spec = ok(c.put(MAKE + "/spec", json={"board": BOARD, "spec": d["spec"]}, headers=K))["spec"]

    # 3. 필수 시험 · 빌드 · HEX 검사 → 기록 후보
    m = wait(c, ok(c.post(MAKE, json={"board": BOARD, "spec_id": spec["id"], "template_id": src["id"]}, headers=K))["make"]["id"])
    assert m["result"]["tests"]["status"] == "passed" and m["result"]["write"]["ok"], m["result"].get("write")
    ch = chain(c)["chains"][0]
    sha = ch["sha256"]
    assert states(ch) == {"spec": "ok", "tests": "ok", "hex": "ok", "candidate": "ok", "approve": "none", "write": "none", "behavior": "none", "lab": "none"}
    assert ch["headline"] == "빌드는 끝났습니다. 기록 후보로 아직 올리지 않았습니다." and not ch["verified"]
    assert ch["replay"]["possible"] and ch["replay"]["modules_now_same"]

    # 4. 기록 후보 → 팀장 승인 전: S17 의 HEX 행
    hid = ok(c.post(f"{MAKE}/{m['id']}/offer", headers=K))["id"]
    ch = chain(c)["chains"][0]
    assert ch["hex_id"] == hid and states(ch)["approve"] == "waiting"
    assert ch["headline"] == "빌드는 끝났습니다. 이 보드판에 대한 기록 승인이 남아 있습니다."
    got = copilot_target._read(c.engine, PID, "fw_hex", sha)  # 코파일럿의 선택 대상은 서버가 다시 읽는다
    assert "기록 승인이 남아 있습니다" in got["text"] and got["rev"] == ch["print"]
    assert copilot_target._read(c.engine, PID, "fw_hex", "0" * 64) == {"gone": True}

    # 5. 승인 → PC 기록(검증 통과) → 실물 동작
    ok(c.post(f"{FLASH}/hex/{hid}/decision", json={"approve": True, "note": "합성 시험판"}, headers=L))
    assert states(chain(c)["chains"][0])["write"] == "none"
    job = write_board(c, hid)
    ch = chain(c)["chains"][0]
    assert states(ch)["write"] == "ok" and states(ch)["behavior"] == "none" and ch["headline"].endswith("실물 동작 확인이 남아 있습니다.")
    ok(c.post(f"{FLASH}/jobs/{job}/behavior", json={"ok": True, "note": "KEY1 1초 → LED1 3초 켜짐"}, headers=K))
    assert chain(c)["chains"][0]["headline"].endswith("합격 판정용 시험 기록이 없습니다.")

    # 6. 시험 대조: 다른 판본 시료 · 팀장 전용 결과는 이 사슬의 합격 근거가 아니다
    plan = ok(c.post(f"{LAB}/plans", headers=K, json={"plan": {**PLAN, "board": BOARD, "board_rev": "REV 1.0", "hex_sha256": sha}}))
    plan = ok(c.post(f"{LAB}/plans/{plan['id']}/approve", headers=L, json={"print": plan["print"]}))
    other = measure(c, plan, wave(0.5, 3.010), {"sample_id": "A-01", "board": BOARD, "board_rev": "REV 0.9", "hex_sha256": sha})
    assert other["purpose"] == "comparison"
    assert states(chain(c)["chains"][0])["lab"] == "none"  # 판본이 다르면 사슬에 들지도 않는다
    hidden = measure(c, plan, wave(0.5, 3.010), {"sample_id": "B-09", "flash_job": job}, who=L, share="lead_only")
    assert hidden["verdict"] == "PASS"
    assert states(chain(c, K)["chains"][0])["lab"] == "none" and states(chain(c, L)["chains"][0])["lab"] == "ok"
    good = measure(c, plan, wave(0.5, 3.012), {"sample_id": "B-01", "flash_job": job})
    assert good["purpose"] == "acceptance" and good["verdict"] == "PASS"
    ch = chain(c)["chains"][0]
    assert ch["verified"] and "전 과정이 기록으로 확인됩니다" in ch["headline"]
    lab = next(s for s in ch["stages"] if s["key"] == "lab")
    assert lab["detail"] == "합격 판정용 1건 중 통과 1·실패 0·미판정 0" and lab["tests"] == ["T03"]

    # 7. 검증 템플릿: 승인 권한이 있어야 하고, 판본 · HEX · 승인 · 시료 · 결과를 담지 않는다
    assert c.post(TPL, json={"board": BOARD, "sha256": sha}, headers=K).status_code == 403
    t = ok(c.post(TPL, json={"board": BOARD, "sha256": sha}, headers=L))
    assert t["new"] and ok(c.post(TPL, json={"board": BOARD, "sha256": sha}, headers=L))["new"] is False
    row = c.app.state.fw_templates.get(t["template"]["id"])
    flat = json.dumps(row["body"], ensure_ascii=False)
    assert sha not in flat and "REV 1.0" not in flat and "B-01" not in flat and hid not in flat
    assert row["body"]["tests"][0]["test_no"] == "T03" and "board_rev" not in row["body"]["tests"][0]
    assert row["source"]["hex_sha256"] == sha and row["source"]["results"] == [good["id"]]  # 출처는 따로 남긴다
    assert t["template"]["summary"]["rules"] == ["R01 KEY1 → LED1 · 켜고 정한 시간 뒤 끔"] and t["template"]["applicable"] == []

    # 8. 새 보드에 적용: 핀은 대조 전, 측정 설계는 작업안, 판본 · HEX 는 비움 → 같은 과정을 처음부터 다시 거친다
    assert c.post(f"{TPL}/{t['template']['id']}/apply", json={"board": BOARD}, headers=K).status_code == 409
    a = ok(c.post(f"{TPL}/{t['template']['id']}/apply", json={"board": BOARD2}, headers=K))
    assert a["pins_unverified"] == 2 and a["spec"]["seq"] == 1 and a["skipped"] == [{"test_no": "T03", "why": a["skipped"][0]["why"]}]
    new_board = c.app.state.fw_build.board(PID, BOARD2)
    assert all(b["epistemic_state"] == "unverified" for b in new_board["bindings"])
    assert chain(c, board=BOARD2)["chains"] == []
    m2 = wait(c, ok(c.post(MAKE, json={"board": BOARD2, "spec_id": a["spec"]["id"]}, headers=K))["make"]["id"])
    assert {s["key"]: s["status"] for s in m2["steps"]}["pins"] == "blocked"  # 핀을 새로 대조하기 전에는 만들지 않는다


@need_host
def test_a_template_in_another_project_opens_test_drafts_without_revision_or_hex(c):
    """다른 과제에서 적용하면 측정 설계도 작업안으로 생긴다. 승인 · 판본 · HEX 는 비어 있다."""
    tb = {"mcu_part": PART, "modules": C.MODULES, "debounce_ms": 30, "bindings": [{k: v for k, v in p.items() if k != "epistemic_state"} for p in PINS],
          "spec": C.draft_spec(SAY, PINS)["spec"], "tests": [{k: v for k, v in PLAN.items()}]}
    c.engine.bb.get_project("p_other", "[합성] 비공개 과제")
    c.engine.ops.set_project_private("p_other", True)
    t, _ = c.app.state.fw_templates.save("합성 템플릿", tb, {"project_id": "p_other", "board": "다른 판", "rev": "REV 2", "hex_sha256": "ab" * 32}, LEAD)
    a = ok(c.post(f"{TPL}/{t['id']}/apply", json={"board": BOARD2}, headers=K))
    assert a["skipped"] == [] and a["plans"][0]["status"] == "draft"
    p = c.engine.lab.plan(PID, a["plans"][0]["id"])
    assert (p["body"]["board"], p["body"]["board_rev"], p["body"]["hex_sha256"], p["approved_by"]) == (BOARD2, "", "", "")
    listed = chain(c, K, board=BOARD2)["templates"][0]
    assert listed["source"]["project_id"] == "" and listed["source"]["hex_sha256"] == ""  # 볼 수 없는 과제의 출처는 비운다


@need_host
def test_a_newer_table_marks_the_old_hex_and_names_tests_to_recheck(c):
    ok(c.put(f"/api/projects/{PID}/fw/boards", json={"board": BOARD, "mcu_part": PART, "bindings": PINS}, headers=K))
    s1 = ok(c.put(MAKE + "/spec", json={"board": BOARD, "spec": C.draft_spec(SAY, PINS)["spec"]}, headers=K))["spec"]
    wait(c, ok(c.post(MAKE, json={"board": BOARD, "spec_id": s1["id"]}, headers=K))["make"]["id"])
    five = C.draft_spec(SAY.replace("3초", "5초"), PINS)["spec"]
    ok(c.put(MAKE + "/spec", json={"board": BOARD, "spec": five}, headers=K))
    ch = chain(c)["chains"][0]
    assert ch["newer_spec"] == {"seq": 2, "text": "R01 켜 둘 시간 3,000 ms → 5,000 ms", "recheck": ["R01-3", "R01-4", "R01-5", "R01-7"]}
    assert states(ch)["candidate"] == "none"  # 보드 묶음 · 기록 등록 없이 만든 참고 결과
    assert "참고 결과" in next(s for s in ch["stages"] if s["key"] == "candidate")["detail"]


def test_an_uploaded_hex_keeps_its_gap_in_the_chain(c):
    """펌웨어 만들기를 거치지 않은 HEX 도 사슬에 보이지만, 조건표 · 필수 시험 근거는 「기록 없음」이다."""
    ok(c.put(f"/api/projects/{PID}/fw/boards", json={"board": BOARD, "mcu_part": PART, "bindings": PINS}, headers=K))
    ok(c.put(FLASH + "/boards", json={"board": BOARD, "rev": "REV 1.0", "keep": []}, headers=L))
    image = bytes.fromhex("0020002009010008") + bytes(range(8, 256)) * 2
    ok(c.post(FLASH + "/hex", files={"file": ("up.hex", hex_of(image))}, data={"board": BOARD}, headers=K))
    ch = chain(c)["chains"][0]
    assert states(ch)["spec"] == "none" and states(ch)["tests"] == "none" and states(ch)["hex"] == "ok" and states(ch)["approve"] == "waiting"
    assert ch["headline"].startswith("조건표 · 필수 시험 근거가 없는 HEX") and not ch["replay"]["possible"]
    assert c.post(TPL, json={"board": BOARD, "sha256": ch["sha256"]}, headers=L).status_code == 409


def test_rights_and_missing_board(c):
    assert c.get(CHAIN, params={"board": "없는 판"}, headers=K).status_code == 404
    assert c.post(MAKE + "/draft", json={"board": "없는 판", "text": SAY}, headers=K).status_code == 404
    ok(c.put(f"/api/projects/{PID}/fw/boards", json={"board": BOARD, "mcu_part": PART, "bindings": PINS}, headers=K))
    assert c.post(MAKE + "/draft", json={"board": BOARD, "text": " "}, headers=K).status_code == 400
    ok(c.put("/api/admin/permissions", headers=L, json={"member": {"edit_project_plans": False}}))
    assert c.post(f"{TPL}/fwt_none/apply", json={"board": BOARD2}, headers=K).status_code == 403
    home = chain(c)
    assert home["can"] == {"save_template": False, "apply_template": False}


def test_the_fw_surface_lets_the_copilot_reread_a_selected_hex():
    from core import copilot_surfaces as S
    assert S.surface("project", "fw").selectable == ("fw_hex",)
    assert S.go_check("project", "fw").button == "보드판과 HEX 대조"


# ================================================================ 화면: 서버가 정한 상태를 낱말로만 바꾼다
from .screen_code import needs_node, read, run_screen  # noqa: E402


@needs_node
def test_the_screen_words_each_stage_without_filling_later_ones():
    got = run_screen({"lib/fwChain.ts": "stageState, reached, axMark, draftLines, timelineText"}, """(() => {
      const st = (key, state) => ({ key, name: key, state, label: '', detail: '' });
      const c = { sha256: 'ab'.repeat(32), stages: [st('spec','ok'), st('tests','ok'), st('approve','waiting'), st('write','none'), st('lab','unknown')] };
      return [stageState(st('approve','waiting')).text, stageState(st('lab','unknown')).text, stageState(st('write','none')).text,
              stageState(st('tests','ok')).shape ?? null, reached(c), axMark(c).slice(0, 10),
              draftLines({ filled: [{ rule: 'R01', field: 'on_ms', value: '3,000 ms', from: '3초 켜' }], assumed: [], unsupported: [{ text: '깜빡', kind: 'blink', why: '별도' }] }),
              timelineText({ rule: 'R01', press: 0, recognized: 30, basis: '', expected: true, edges: [{ t: 1030, level: 1 }, { t: 4030, level: 0 }] })]; })()""")
    assert got[:3] == ["승인 대기", "미판정 있음", "기록 없음"] and got[3] is None  # 확인된 단계에는 표시를 붙이지 않는다
    assert got[4] == {"ok": 2, "total": 5, "first": "approve"} and got[5] == "fw_hex:aba"
    assert got[6]["read"] == ["R01 켜 둘 시간 3,000 ms · 「3초 켜」"] and got[6]["outside"][0].startswith("「깜빡」")
    assert got[7] == "R01 기대 동작: 0 ms 누름 → 30 ms 눌림 인정 → 1,030 ms 켜짐 → 4,030 ms 꺼짐"


def test_the_panel_keeps_the_server_words_and_offers_the_draft_box():
    panel = read("components/fw/FwChain.tsx")
    assert "c.headline" in panel and "data-ax-sel={axMark(c)}" in panel and "stageState(s)" in panel
    assert "판본 · HEX · 승인 · 시료 · 결과는 넣지 않습니다" in panel and panel.count("btn-primary") == 0
    make = read("components/fw/FwMake.tsx")
    assert "api.fwDraft" in make and "AI 를 부르지 않습니다" in make and "별도 구현 검토" in make
    assert "<FwChainPanel" in read("components/FwBuildPanel.tsx")
    css = read("styles/fw-make.css")
    assert "border-left" not in css and "border-inline-start" not in css
