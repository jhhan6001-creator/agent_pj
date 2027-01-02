"""Engine 4.20.0: 핀표 · 조건표로 펌웨어 만들기 (FW-03, ADR 073).

모든 보드 · 핀 · 시간은 가상 시험판 값이다(계획안 05장 4절의 버튼 1개 · LED 1개 예시). 실보드 · 실제 제조사 시작 파일은 쓰지 않는다.
필수 시험은 호스트 gcc 로 실제 모듈 C 코드를 돌린다. 대상 빌드는 arm-none-eabi-gcc 가 있을 때만 실제로 하고, 없으면 그 시험을 건너뛴다.
"""
from __future__ import annotations

import io
import shutil
import struct
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import fw_make as M
from core.api_server import create_app

from .conftest import make_engine

TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD, KIM = "lead@example.com", "kim@example.com"
L, K = ({**TUNNEL, "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM))
PID, PART, BOARD = "p_fwmake", "GD32F310C8T6", "시험판 B"
BASE = f"/api/projects/{PID}/fw/make"
HOST_GCC = shutil.which("gcc") or shutil.which("cc")
ARM_GCC = shutil.which("arm-none-eabi-gcc")
need_host = pytest.mark.skipif(not HOST_GCC, reason="호스트 gcc 미설치 환경")
need_arm = pytest.mark.skipif(not (ARM_GCC and HOST_GCC), reason="arm-none-eabi-gcc 미설치 환경")


def pin(sig, p, fn, level, verified=True, **kw):
    return {"signal_id": sig, "pin": p, "function": fn, "resource": "", "active_level": level, "voltage_v": None,
            "epistemic_state": "verified" if verified else "unverified", **kw}


PINS = [pin("KEY1", "PA0", "gpio_in", "low"), pin("LED1", "PB1", "gpio_out", "high"),
        pin("KEY2", "PA1", "gpio_in", "high", pull="down"), pin("LED2", "PB0", "gpio_out", "low"),
        pin("SPARE", "PA5", "gpio_out", "", verified=False)]
R03 = {"id": "R03", "input": "KEY1", "output": "LED1", "action": "pulse", "hold_ms": 1000, "on_ms": 3000, "after": "wait_release",
       "note": "버튼을 1초 이상 누르면 LED를 3초 켜고 자동으로 꺼 줘."}
SPEC = {"debounce_ms": 30, "rules": [R03]}


def ready(spec):
    c = M.check_spec(spec, PINS)
    assert c["ready"], c
    return c["spec"], M.used_pins(c["spec"], PINS)


# ---------------------------------------------------------------- 조건표
def test_blank_decisions_are_questions_and_bad_rows_are_problems():
    c = M.check_spec({"rules": [{"input": "KEY1", "output": "LED1", "action": "pulse", "hold_ms": 1000}]}, PINS)
    assert c["problems"] == [] and not c["ready"]
    assert [q["field"] for q in c["questions"]] == ["on_ms", "after"]
    assert [x["label"] for x in c["questions"][1]["choices"]] == ["뗀 뒤 다시 눌러야 동작", "누르고 있으면 반복"]
    assert c["spec"]["rules"][0]["id"] == "R01" and c["spec"]["debounce_ms"] == 30

    bad = M.check_spec({"debounce_ms": 0, "rules": [
        {"id": "R01", "input": "NOPE", "output": "KEY2", "action": "blink", "hold_ms": -1, "after": "wait_release"},
        {"id": "R02", "input": "KEY1", "output": "LED1", "action": "pulse", "hold_ms": 10, "on_ms": 5, "after": "repeat"},
        {"id": "R03", "input": "KEY1", "output": "LED1", "action": "toggle", "hold_ms": 100, "after": "wait_release"}]}, PINS)
    codes = [p["code"] for p in bad["problems"]]
    assert codes == ["DEBOUNCE_RANGE", "INPUT_UNKNOWN", "OUTPUT_NOT_GPIO", "ACTION", "HOLD_RANGE", "REPEAT_HOLD",
                     "INPUT_TWICE", "OUTPUT_TWICE"]
    assert "별도 구현 요청" in bad["problems"][6]["message"]
    assert M.check_spec({"rules": [R03] * 9}, PINS)["problems"][0]["code"] == "TOO_MANY_RULES"


def test_note_does_not_change_the_build_key_and_diff_names_what_to_recheck():
    spec, _ = ready(SPEC)
    noted, _ = ready({**SPEC, "rules": [{**R03, "note": "다른 말"}]})
    assert M.spec_key(spec) == M.spec_key(noted)
    assert M.spec_diff(spec, noted)["changes"] == []
    five, _ = ready({**SPEC, "rules": [{**R03, "on_ms": 5000}]})
    d = M.spec_diff(spec, five)
    assert d["text"] == "R03 켜 둘 시간 3,000 ms → 5,000 ms"
    assert d["recheck"] == ["R03-3", "R03-4", "R03-5", "R03-7"]
    assert M.spec_diff(None, spec)["first"] is True


def test_expected_timeline_matches_the_plan_example():
    """계획안: 물리 입력 0 → 눌림 확정 30 → LED 켜짐 1,030 → 꺼짐 4,030 → 계속 누르면 대기."""
    spec, _ = ready(SPEC)
    edges, done, level = M.expected_edges(spec["rules"][0], 30, 0, 6000)
    assert edges == [(1030, 1), (4030, 0)] and level == 0 and done == 6030
    assert M.expected_edges(spec["rules"][0], 30, 0, 999)[0] == []   # 999 ms 에 떼면 꺼짐 유지
    assert M.expected_edges(spec["rules"][0], 30, 0, 1000)[0] == [(1030, 1), (4030, 0)]  # 도달과 해제가 겹치면 「이상」
    assert M.expected_edges(spec["rules"][0], 30, 0, 30)[0] == []    # 인정 시간과 같은 흔들림은 거른다
    rep = {**spec["rules"][0], "after": "repeat", "hold_ms": 200, "on_ms": 100}
    assert M.expected_edges(rep, 30, 0, 800)[0] == [(230, 1), (330, 0), (530, 1), (630, 0), (830, 1), (930, 0)]  # 830 은 해제 확정과 같은 틱


def test_pins_used_by_the_rules_are_checked_and_others_are_left_alone():
    spec, pins = ready(SPEC)
    assert [p["signal_id"] for p in pins] == ["KEY1", "LED1"]  # SPARE 는 조건표에 없어 초기화하지 않는다
    assert M.pin_check(PART, PINS, pins)["ok"] is True          # 대조 안 한 SPARE 가 있어도 막지 않는다
    loose = [pin("KEY1", "PA0", "gpio_in", "low", verified=False), PINS[1]]
    r = M.pin_check(PART, loose, M.used_pins(spec, loose))
    assert not r["ok"] and r["unknown"][0]["code"] == "PIN_UNCONFIRMED"
    swd = [pin("KEY1", "PA13", "gpio_in", "low"), PINS[1]]
    r = M.pin_check(PART, swd, M.used_pins(spec, swd))
    assert [v["code"] for v in r["violations"]] == ["SWD_RESERVED"]
    twice = PINS + [pin("LED3", "PB1", "gpio_out", "high")]
    assert M.pin_check(PART, twice, M.used_pins(spec, twice))["violations"][0]["code"] == "PIN_DOUBLE_USE"


def test_config_is_the_only_generated_code(tmp_path):
    spec, pins = ready(SPEC)
    comp = M.compose(tmp_path / "w", spec, pins, None)
    assert comp["startup"] == "rdax_minimal" and comp["port"] == "rdax_basic"
    assert sorted(comp["files"]) == ["User/rdax_config.c", "User/rdax_main.c", "User/rdax_port.h", "User/rdax_port_gd32f3x0.c",
                                     "User/rdax_rules.c", "User/rdax_rules.h"]
    for name in ("rdax_rules.c", "rdax_main.c"):
        assert (tmp_path / "w" / "User" / name).read_text(encoding="utf-8") == (M.MODULE_DIR / name).read_text(encoding="utf-8")
    cfg = comp["config"]
    assert "{0u, 0u, 0u, 0u, RDAX_PULL_NONE},  /* KEY1 PA0 */" in cfg and "{1u, 1u, 1u, 1u, RDAX_PULL_NONE},  /* LED1 PB1 */" in cfg
    assert "{0u, 1u, RDAX_ACT_PULSE, RDAX_AFTER_WAIT, 1000u, 3000u},  /* R03 */" in cfg
    assert "rdax_debounce_ms = 30u" in cfg


def test_board_bundle_is_checked_before_composing(tmp_path):
    t = tmp_path / "tpl"
    (t / "User").mkdir(parents=True)
    (t / "User" / "app.c").write_text("int main(void) { return 0; }\n")
    assert M.template_state(t)["usable"] is False
    (t / "User" / "app.c").unlink()
    (t / "Startup").mkdir()
    (t / "Startup" / "startup_gd32f3x0.s").write_text("/* 합성 */\n")
    (t / "User" / "rdax_port.c").write_text("/* 합성 보드 포트 */\n")
    st = M.template_state(t)
    assert st["usable"] and st["startup"] == "vendor" and st["port"] == "board"


# ---------------------------------------------------------------- 필수 시험
SPECS = [
    SPEC,
    {"debounce_ms": 1, "rules": [{"input": "KEY1", "output": "LED1", "action": "pulse", "hold_ms": 200, "on_ms": 100, "after": "repeat"},
                                 {"input": "KEY2", "output": "LED2", "action": "toggle", "hold_ms": 0, "after": "wait_release"}]},
    {"debounce_ms": 2, "rules": [{"input": "KEY1", "output": "LED1", "action": "on", "hold_ms": 50, "after": "repeat"},
                                 {"input": "KEY2", "output": "LED2", "action": "toggle", "hold_ms": 60, "after": "repeat"}]},
    {"debounce_ms": 30, "rules": [{"input": "KEY2", "output": "LED2", "action": "pulse", "hold_ms": 0, "on_ms": 1, "after": "wait_release"}]},
]


@need_host
@pytest.mark.parametrize("raw", SPECS)
def test_required_tests_pass_on_the_module_code(tmp_path, raw):
    spec, pins = ready(raw)
    M.compose(tmp_path / "w", spec, pins, None)
    tests = M.required_tests(spec, pins)
    assert len(tests) == 7 * len(spec["rules"])
    r = M.run_required(tmp_path / "w", HOST_GCC, tests, pins)
    assert r["status"] == "passed", [t for t in r["tests"] if t["status"] != "passed"]
    assert r["passed"] == r["total"] and not r["skipped"]


@need_host
def test_plan_example_reads_back_as_the_timeline(tmp_path):
    spec, pins = ready(SPEC)
    M.compose(tmp_path / "w", spec, pins, None)
    r = M.run_required(tmp_path / "w", HOST_GCC, M.required_tests(spec, pins), pins)
    by = {t["id"]: t for t in r["tests"]}
    assert by["R03-2"]["detail"] == "출력 바뀜 없음"
    assert by["R03-3"]["detail"] == "LED1 켜짐 1,160 ms → LED1 꺼짐 4,160 ms"  # 시작 130 ms + 확정 30 + 1,000
    assert by["R03-4"]["edges"] == 2 and by["R03-7"]["detail"].endswith("꺼짐 2,660 ms")  # 리셋하면 꺼지고 다시 켜지지 않음


@need_host
@pytest.mark.parametrize("old,new,broken", [
    (">= u->hold_ms", "> u->hold_ms", {"R03-3", "R03-5"}),                                            # 「이상」을 「초과」로
    ("return (uint8_t)(rdax_pins[pin].active_high ? (on != 0u) : (on == 0u));", "return on;", None),  # 출력 극성 무시
    ("after == RDAX_AFTER_REPEAT", "after == RDAX_AFTER_WAIT", {"R03-4"}),                          # 계속 누르면 다시 켜짐
    ("stable[i] = 1u;  /*", "stable[i] = 0u;  /*", {"R03-1"}),                                           # 부팅 때 눌린 채 켜짐
])
def test_a_broken_module_fails_the_required_tests(tmp_path, old, new, broken):
    """시험이 기대값을 따로 계산하는지: 모듈을 일부러 고장 내면 해당 시험이 실패해야 한다."""
    spec, pins = ready({"debounce_ms": 30, "rules": [{**R03, "output": "LED2"}]})
    M.compose(tmp_path / "w", spec, pins, None)
    path = tmp_path / "w" / "User" / "rdax_rules.c"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")
    r = M.run_required(tmp_path / "w", HOST_GCC, M.required_tests(spec, pins), pins)
    failed = {t["id"] for t in r["tests"] if t["status"] == "failed"}
    assert r["status"] == "failed" and r["failed_rules"] == ["R03"]
    if broken:
        assert broken <= failed
    else:
        assert len(failed) == 7  # LED2 는 Low 가 켜짐이라 전원 투입 직후부터 틀린다


# ---------------------------------------------------------------- HEX 검사
def elf_of(image: bytes, at: int = 0x08000000) -> bytes:
    head = b"\x7fELF" + bytes([1, 1, 1]) + bytes(9) + struct.pack("<HHIIIIIHHHHHH", 2, 40, 1, at | 1, 52, 0, 0, 52, 32, 1, 40, 0, 0)
    ph = struct.pack("<IIIIIIII", 1, 84, at, at, len(image), len(image), 5, 4)
    return head + ph + image


def hex_of(image: bytes, at: int = 0x08000000) -> bytes:
    def rec(addr: int, kind: int, data: bytes) -> str:
        raw = bytes([len(data), addr >> 8 & 0xFF, addr & 0xFF, kind]) + data
        return ":" + (raw + bytes([-sum(raw) & 0xFF])).hex().upper()
    rows = [rec(0, 4, (at >> 16).to_bytes(2, "big"))] + [rec((at + i) & 0xFFFF, 0, image[i:i + 16]) for i in range(0, len(image), 16)]
    return ("\n".join([*rows, ":00000001FF"]) + "\n").encode()


IMAGE = bytes.fromhex("0020002009010008") + bytes(range(8, 256)) * 6


def test_hex_is_read_back_against_the_elf_load_image():
    r = M.inspect_build(hex_of(IMAGE), elf_of(IMAGE), PART, [])
    assert r["ok"] and [c["key"] for c in r["checks"]] == ["format", "elf", "range", "vector", "keep"]
    assert r["segments"] == [{"start": "0x08000000", "end": "0x080005D7", "bytes": 1496}] and r["pages"] == 2
    bent = bytearray(IMAGE)
    bent[300] ^= 0xFF
    r = M.inspect_build(hex_of(bytes(bent)), elf_of(IMAGE), PART, [])
    assert not r["ok"] and "0x0800012C" in next(c for c in r["checks"] if c["key"] == "elf")["detail"]
    r = M.inspect_build(hex_of(IMAGE), elf_of(IMAGE), PART, [{"start": "0x08000400", "end": "0x080007FF", "label": "보정"}])
    assert not next(c for c in r["checks"] if c["key"] == "keep")["ok"]  # 0x5FF 에서 끝나도 0x400 쪽 전체를 지운다
    r = M.inspect_build(hex_of(bytes.fromhex("0040002009010008") + IMAGE[8:]), elf_of(bytes.fromhex("0040002009010008") + IMAGE[8:]), PART, [])
    assert not next(c for c in r["checks"] if c["key"] == "vector")["ok"]  # RAM 8 KB 밖의 스택
    r = M.inspect_build(b"hello", elf_of(IMAGE), PART, [])
    assert not r["ok"] and r["checks"][0]["key"] == "format"
    again = M.inspect_build(hex_of(IMAGE), elf_of(IMAGE), PART, [], previous=hex_of(bytes(bent)))
    assert again["vs_previous"] == {"changed_bytes": 1, "changed_pages": 1}


def test_write_eligibility_keeps_each_reason():
    good = {"pins": {"ok": True}, "tests": {"status": "passed"}, "hex": {"ok": True}, "compose": {"startup": "vendor"},
            "target": {"startup": "vendor"}, "flash_board": True}
    assert M.eligibility(good) == {"ok": True, "why": []}
    ref = M.eligibility({**good, "compose": {"startup": "rdax_minimal"}, "flash_board": False})
    assert not ref["ok"] and len(ref["why"]) == 2 and "참고 결과" in ref["why"][0]


# ---------------------------------------------------------------- API
class Tools:
    """실제 ToolchainManager 에서 require 만 바꾼다. arm=False 면 대상 컴파일러가 없는 서버."""
    def __init__(self, real, arm: bool = True):
        self.real, self.arm = real, arm

    def __getattr__(self, name):
        return getattr(self.real, name)

    def require(self, tool_id: str) -> dict:
        if tool_id == "arm_none_eabi_gcc" and self.arm and ARM_GCC:
            d = Path(ARM_GCC).parent
            return {"status": "ok", "paths": {k: str(d / f"arm-none-eabi-{k}") for k in ("gcc", "objcopy", "size", "nm")}}
        if tool_id == "mingw_gcc" and HOST_GCC:
            return {"status": "ok", "paths": {"gcc": HOST_GCC}}
        return {"status": "tool_required", "missing_tool_id": tool_id}


@pytest.fixture
def client(settings, request):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="이회로", role="member", discipline="hw")
    engine.bb.get_project(PID, "[합성] 버튼 · LED 시험판")
    import core.toolchain_manager as tm

    real = tm.ToolchainManager
    tools = Tools(real(settings.data_dir / "toolchains"), arm=getattr(request, "param", True))
    tm.ToolchainManager = lambda *a, **k: tools  # type: ignore[assignment]
    try:
        with TestClient(create_app(engine)) as c:
            c.engine = engine
            yield c
    finally:
        tm.ToolchainManager = real  # type: ignore[assignment]


def ok(res):
    assert res.status_code == 200, res.text
    return res.json()


def board(c, pins=PINS):
    ok(c.put(f"/api/projects/{PID}/fw/boards", json={"board": BOARD, "mcu_part": PART, "bindings": pins}, headers=K))


def wait(c, mid):
    for _ in range(400):
        m = ok(c.get(f"{BASE}/{mid}", headers=K))
        if m["status"] != "running":
            return m
        time.sleep(0.05)
    raise AssertionError("만들기가 끝나지 않았습니다")


def save(c, spec):
    return ok(c.put(BASE + "/spec", json={"board": BOARD, "spec": spec}, headers=K))


def make(c, sid, **extra):
    return ok(c.post(BASE, json={"board": BOARD, "spec_id": sid, **extra}, headers=K))


SYN_STARTUP = """/* 합성 시험용 시작 파일: 코어 벡터 16개 · .data 복사 · .bss 비우기 · SystemInit · main (제조사 파일 아님) */
    .syntax unified
    .cpu cortex-m4
    .thumb
    .section .isr_vector,"a",%progbits
    .word _estack
    .word Reset_Handler
    .rept 13
    .word Default_Handler
    .endr
    .word SysTick_Handler
    .text
    .thumb_func
    .global Reset_Handler
Reset_Handler:
    ldr r0, =_sidata
    ldr r1, =_sdata
    ldr r2, =_edata
1:  cmp r1, r2
    bhs 2f
    ldr r3, [r0], #4
    str r3, [r1], #4
    b 1b
2:  ldr r1, =_sbss
    ldr r2, =_ebss
    movs r3, #0
3:  cmp r1, r2
    bhs 4f
    str r3, [r1], #4
    b 3b
4:  bl SystemInit
    bl main
    b .
    .thumb_func
    .weak Default_Handler
Default_Handler:
    b .
    .weak SysTick_Handler
    .thumb_set SysTick_Handler, Default_Handler
"""
SYN_SYSTEM = "#include <stdint.h>\n/* 합성 */\nuint32_t SystemCoreClock = 8000000u;\nvoid SystemInit(void);\nvoid SystemInit(void) { }\n"


def bundle_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Board_B/Startup/startup_gd32f3x0.s", SYN_STARTUP)
        zf.writestr("Board_B/User/system_gd32f3x0.c", SYN_SYSTEM)
    return buf.getvalue()


def test_spec_is_versioned_and_blank_decisions_come_back_as_questions(client):
    board(client)
    draft = save(client, {"rules": [{k: v for k, v in R03.items() if k not in ("after", "on_ms")}]})
    assert draft["new"] and draft["spec"]["seq"] == 1 and [q["field"] for q in draft["check"]["questions"]] == ["on_ms", "after"]
    res = client.post(BASE, json={"board": BOARD, "spec_id": draft["spec"]["id"]}, headers=K)
    assert res.status_code == 400 and "얼마 동안" in res.json()["detail"]["message"]
    bad = client.put(BASE + "/spec", json={"board": BOARD, "spec": {"rules": [{**R03, "input": "NOPE"}]}}, headers=K)
    assert bad.status_code == 400 and bad.json()["detail"]["problems"][0]["code"] == "INPUT_UNKNOWN"
    one = save(client, SPEC)
    assert one["spec"]["seq"] == 2 and save(client, SPEC)["new"] is False
    five = save(client, {**SPEC, "rules": [{**R03, "on_ms": 5000}]})
    assert five["diff"]["text"] == "R03 켜 둘 시간 3,000 ms → 5,000 ms"
    back = save(client, SPEC)  # 예전 판으로 되돌려도 새 판이다
    assert back["new"] and back["spec"]["seq"] == 4
    home = ok(client.get(BASE, params={"board": BOARD}, headers=K))
    assert home["spec"]["seq"] == 4 and home["diff"]["text"] == "R03 켜 둘 시간 5,000 ms → 3,000 ms"
    assert [s["signal_id"] for s in home["signals"]] == ["KEY1", "LED1", "KEY2", "LED2", "SPARE"]
    assert home["flash_board"] is None and home["templates"] == []
    assert client.get(BASE, params={"board": "없는 판"}, headers=K).status_code == 404


@need_arm
def test_make_without_a_board_bundle_is_a_reference_result(client):
    board(client)
    sid = save(client, SPEC)["spec"]["id"]
    first = make(client, sid)
    assert first["reused"] is False
    m = wait(client, first["make"]["id"])
    res = m["result"]
    assert m["status"] == "done" and [s["status"] for s in m["steps"]] == ["ok"] * 8
    assert res["tests"]["status"] == "passed" and res["tests"]["passed"] == 7
    assert res["target"]["status"] == "built" and res["target"]["startup"] == "rdax_minimal_core_vectors_only"
    assert res["hex"]["ok"] and res["hex"]["segments"][0]["start"] == "0x08000000"
    assert res["write"]["ok"] is False and "참고 결과" in res["write"]["why"][0] and res["bench"] == {"status": "unverified"}
    assert make(client, sid)["reused"] is True  # 같은 조건표 · 보드 · 도구면 다시 빌드하지 않는다
    hexf = client.get(f"{BASE}/{m['id']}/hex", headers=K)
    assert hexf.status_code == 200 and hexf.content.startswith(b":")
    z = zipfile.ZipFile(io.BytesIO(client.get(f"{BASE}/{m['id']}/bundle", headers=K).content))
    assert {"manifest.json", "required_tests.csv", "rdax_config.c", "target/firmware.hex", "target/firmware.elf"} <= set(z.namelist())
    offer = client.post(f"{BASE}/{m['id']}/offer", headers=K)
    assert offer.status_code == 409 and offer.json()["detail"]["why"]


@need_arm
def test_board_bundle_and_registration_make_a_write_candidate(client):
    board(client)
    src = ok(client.post(f"/api/projects/{PID}/fw/sources", files={"file": ("board_b.zip", bundle_zip())},
                         data={"board": BOARD, "revision": "묶음 01"}, headers=K))
    ok(client.put(f"/api/projects/{PID}/fw/flash/boards", json={"board": BOARD, "rev": "REV 1.0",
                                                                "keep": [{"start": "0x0800FC00", "end": "0x0800FFFF", "label": "설정"}]}, headers=L))
    home = ok(client.get(BASE, params={"board": BOARD}, headers=K))
    assert home["templates"][0]["startup"] == "vendor" and home["templates"][0]["port"] == "rdax_basic"
    sid = save(client, SPEC)["spec"]["id"]
    m = wait(client, make(client, sid, template_id=src["id"])["make"]["id"])
    res = m["result"]
    assert res["target"]["startup"] == "vendor" and res["hex"]["ok"] and res["hex"]["keep_registered"]
    assert res["write"] == {"ok": True, "why": []}
    got = ok(client.post(f"{BASE}/{m['id']}/offer", headers=K))
    assert got["duplicate"] is False and ok(client.post(f"{BASE}/{m['id']}/offer", headers=K))["duplicate"] is True
    hexes = ok(client.get(f"/api/projects/{PID}/fw/flash", headers=K))["hexes"]
    assert [(h["id"], h["status"]) for h in hexes] == [(got["id"], "draft")]  # 팀장 승인은 따로
    # 보존 영역이 바뀌면 전에 만든 결과로 올리지 않는다
    ok(client.put(f"/api/projects/{PID}/fw/flash/boards", json={"board": BOARD, "rev": "REV 1.0",
                                                                "keep": [{"start": "0x0800F800", "end": "0x0800FFFF", "label": "설정"}]}, headers=L))
    assert client.post(f"{BASE}/{m['id']}/offer", headers=K).status_code == 409


@need_host
def test_pins_not_checked_stop_before_building(client):
    board(client, [pin("KEY1", "PA0", "gpio_in", "low", verified=False), PINS[1]])
    sid = save(client, SPEC)["spec"]["id"]
    m = wait(client, make(client, sid)["make"]["id"])
    steps = {s["key"]: s["status"] for s in m["steps"]}
    assert m["status"] == "done" and steps["pins"] == "blocked" and steps["target"] == "skipped"
    assert m["result"]["write"]["ok"] is False
    assert client.get(f"{BASE}/{m['id']}/hex", headers=K).status_code == 404


@need_host
@pytest.mark.parametrize("client", [False], indirect=True)
def test_missing_arm_compiler_waits_and_can_be_pressed_again(client):
    board(client)
    sid = save(client, SPEC)["spec"]["id"]
    m = wait(client, make(client, sid)["make"]["id"])
    steps = {s["key"]: s["status"] for s in m["steps"]}
    assert m["status"] == "incomplete" and steps["tests"] == "ok" and steps["target"] == "waiting"
    assert make(client, sid)["reused"] is False  # 설치 뒤 다시 누르면 새로 진행한다
