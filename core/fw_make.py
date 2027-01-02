"""Engine 4.20.0: 핀표 · 조건표로 펌웨어 만들기 (계획안 05장 4 · 6절, FW-03, ADR 073).

회로 담당이 IDE 없이 보드 핀표와 조건표(입력 · 누름 시간 · 출력 · 동작)만으로 새 HEX 와 검사표를 얻는다.
- 조건표는 정해진 칸만 받는다. 표로 표현할 수 없는 동작은 만들지 않고 「별도 구현 요청」으로 돌려보낸다(모델 호출 0회).
- 코드는 검증된 기본 모듈(core/fw_modules)을 그대로 쓰고, 조건표에서는 설정 표(rdax_config.c) 하나만 만든다.
- 필수 시험: 조건표에서 기대값을 따로 계산하고(이 파일의 expected_edges), 같은 입력을 호스트에서 실제 모듈 C 코드에 넣어 나온 출력과 비교한다.
  RD-AX 가 만든 코드만 실행하므로 팀장의 「PC 시험 허용」(올린 코드 실행)과 별개다.
- HEX 검사는 빌드와 따로 한다: HEX 를 다시 읽어 ELF 적재 구간과 주소마다 대조하고, 벡터 · 용량 · 지울 쪽 · 보존 영역을 본다.
- 실행 종료 · HEX 검사 · 기록 후보 자격 · 실물 동작은 서로 대신하지 않는 네 값이다. 실물 동작은 늘 「미확인」이다.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import re
import shutil
import struct
import subprocess
import tempfile
import time
import uuid
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse

from .blackboard import safe_name
from .db_utils import connect, retry_locked
from .fw_verifier import load_catalog, part_info

MODULE_DIR = Path(__file__).with_name("fw_modules")
MODULES = {"rules": "rules 1", "port": "gd32f3x0 1", "main": "main 1"}
MODULE_FILES = ("rdax_rules.h", "rdax_rules.c", "rdax_port.h")
ACTIONS = {"pulse": "켜고 정한 시간 뒤 끔", "on": "켬", "off": "끔", "toggle": "켜짐 · 꺼짐 바꿈"}
AFTERS = {"wait_release": "뗀 뒤 다시 눌러야 동작", "repeat": "누르고 있으면 반복"}
ACTION_C = {"pulse": "RDAX_ACT_PULSE", "on": "RDAX_ACT_ON", "off": "RDAX_ACT_OFF", "toggle": "RDAX_ACT_TOGGLE"}
AFTER_C = {"wait_release": "RDAX_AFTER_WAIT", "repeat": "RDAX_AFTER_REPEAT"}
PULL_C = {"none": "RDAX_PULL_NONE", "up": "RDAX_PULL_UP", "down": "RDAX_PULL_DOWN"}
PORTS = {"A": 0, "B": 1, "C": 2, "D": 3, "F": 5}
MAX_RULES, MAX_PINS = 8, 16
HOLD_MAX, ON_MAX, DEBOUNCE_MAX, REPEAT_MIN = 60_000, 300_000, 500, 50
TEST_TIMEOUT_S = 30.0
PAGE_BYTES = 1024  # GD32F3x0 Flash 지우기 단위
STEP_LABELS = (("fix", "기준 고정"), ("pins", "핀 대조"), ("spec", "조건표 확인"), ("compose", "모듈 조합"),
               ("tests", "필수 시험"), ("target", "대상 빌드"), ("hex", "HEX 검사"), ("bundle", "결과 묶음"))
TEST_NAMES = {1: "부팅 때 눌린 채", 2: "기준보다 짧게", 3: "기준 시간 딱 맞게", 4: "계속 누름", 5: "다시 누름",
              6: "접점 흔들림", 7: "동작 중 리셋"}
# 바뀐 칸 → 실물에서 다시 볼 시험 번호(필수 시험은 늘 전부 다시 돌린다)
RECHECK = {"hold_ms": (2, 3, 4, 5, 6), "on_ms": (3, 4, 5, 7), "after": (4,), "action": (1, 2, 3, 4, 5, 6, 7),
           "input": (1, 2, 3, 4, 5, 6, 7), "output": (1, 2, 3, 4, 5, 6, 7)}
FIELD_LABELS = {"input": "입력", "output": "출력", "action": "동작", "hold_ms": "누름 시간", "on_ms": "켜 둘 시간",
                "after": "계속 누르면"}

DDL = [
    """CREATE TABLE IF NOT EXISTS fw_specs (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, board TEXT NOT NULL, seq INTEGER NOT NULL, spec_json TEXT NOT NULL,
        spec_sha TEXT NOT NULL, made_by TEXT NOT NULL, made_at TEXT NOT NULL, UNIQUE (project_id, board, seq))""",
    """CREATE TABLE IF NOT EXISTS fw_makes (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, board TEXT NOT NULL, spec_id TEXT NOT NULL, template_id TEXT NOT NULL DEFAULT '',
        make_key TEXT NOT NULL, status TEXT NOT NULL, steps_json TEXT NOT NULL, result_json TEXT NOT NULL DEFAULT '',
        started_by TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT NOT NULL DEFAULT '', UNIQUE (project_id, make_key))""",
    "CREATE INDEX IF NOT EXISTS idx_fw_makes_board ON fw_makes(project_id, board, started_at)",
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _int(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"\s*\d{1,7}\s*", value.replace(",", "")):
        return int(value.replace(",", ""))
    return None


# ---------------------------------------------------------------- 조건표 확인
def spec_problem(code: str, message: str, rule: str = "", field: str = "") -> dict[str, str]:
    return {"code": code, "rule": rule, "field": field, "message": message}


def check_spec(raw: Any, bindings: list[dict[str, Any]]) -> dict[str, Any]:
    """조건표를 정리한다. problems 는 고쳐야 만들 수 있는 것, questions 는 사람이 정해야 하는 빈칸이다."""
    problems: list[dict[str, str]] = []
    questions: list[dict[str, Any]] = []
    raw = raw if isinstance(raw, dict) else {}
    deb = _int(raw.get("debounce_ms", 30))
    if deb is None or not 1 <= deb <= DEBOUNCE_MAX:
        problems.append(spec_problem("DEBOUNCE_RANGE", f"흔들림 인정 시간은 1 ~ {DEBOUNCE_MAX} ms 사이로 적어 주세요.", field="debounce_ms"))
        deb = 30
    rows = raw.get("rules") if isinstance(raw.get("rules"), list) else []
    if not rows:
        problems.append(spec_problem("NO_RULES", "규칙이 하나도 없습니다."))
    if len(rows) > MAX_RULES:
        problems.append(spec_problem("TOO_MANY_RULES", f"규칙은 {MAX_RULES}개까지 만들 수 있습니다."))
        rows = rows[:MAX_RULES]
    by_signal = {b["signal_id"]: b for b in bindings}
    rules: list[dict[str, Any]] = []
    used_in: dict[str, str] = {}
    used_out: dict[str, str] = {}
    ids: set[str] = set()
    for n, r in enumerate(rows, 1):
        r = r if isinstance(r, dict) else {}
        rid = str(r.get("id") or "").strip().upper() or f"R{n:02d}"
        if not re.fullmatch(r"R\d{2}", rid) or rid in ids:
            problems.append(spec_problem("RULE_ID", f"{n}번째 규칙 번호는 R01처럼 겹치지 않게 적어 주세요.", rid))
            rid = f"R{n:02d}"
        ids.add(rid)
        inp, out = str(r.get("input") or "").strip(), str(r.get("output") or "").strip()
        action = str(r.get("action") or "pulse")
        after = str(r.get("after") or "")
        hold, on = _int(r.get("hold_ms", 0)), _int(r.get("on_ms")) if r.get("on_ms") not in (None, "") else None
        b_in, b_out = by_signal.get(inp), by_signal.get(out)
        if not b_in:
            problems.append(spec_problem("INPUT_UNKNOWN", f"{rid}: 입력 「{inp or '빈칸'}」이 보드 핀표에 없습니다.", rid, "input"))
        elif b_in["function"] not in ("gpio_in", "exti"):
            problems.append(spec_problem("INPUT_NOT_GPIO", f"{rid}: {inp}은 디지털 입력 핀이 아닙니다.", rid, "input"))
        if not b_out:
            problems.append(spec_problem("OUTPUT_UNKNOWN", f"{rid}: 출력 「{out or '빈칸'}」이 보드 핀표에 없습니다.", rid, "output"))
        elif b_out["function"] != "gpio_out":
            problems.append(spec_problem("OUTPUT_NOT_GPIO", f"{rid}: {out}은 디지털 출력 핀이 아닙니다.", rid, "output"))
        if inp and inp in used_in:
            problems.append(spec_problem("INPUT_TWICE", f"{rid}: {inp}은 {used_in[inp]}에서 이미 씁니다. 한 입력에 규칙 하나만 만들 수 있습니다. "
                                         "짧게 · 길게 누름을 나누는 동작은 별도 구현 요청으로 넘겨 주세요.", rid, "input"))
        if out and out in used_out:
            problems.append(spec_problem("OUTPUT_TWICE", f"{rid}: {out}은 {used_out[out]}에서 이미 바꿉니다. 한 출력은 규칙 하나만 바꿀 수 있습니다.", rid, "output"))
        used_in.setdefault(inp, rid)
        used_out.setdefault(out, rid)
        if action not in ACTIONS:
            problems.append(spec_problem("ACTION", f"{rid}: 동작은 {', '.join(ACTIONS.values())} 가운데 하나입니다.", rid, "action"))
            action = "pulse"
        if hold is None or not 0 <= hold <= HOLD_MAX:
            problems.append(spec_problem("HOLD_RANGE", f"{rid}: 누름 시간은 0 ~ {HOLD_MAX:,} ms 사이로 적어 주세요.", rid, "hold_ms"))
            hold = 0
        if action == "pulse":
            if on is None:
                questions.append({"rule": rid, "field": "on_ms", "ask": f"{rid}: {out or '출력'}을 얼마 동안 켜 둘까요?", "choices": []})
            elif not 1 <= on <= ON_MAX:
                problems.append(spec_problem("ON_RANGE", f"{rid}: 켜 둘 시간은 1 ~ {ON_MAX:,} ms 사이로 적어 주세요.", rid, "on_ms"))
                on = None
        else:
            on = 0
        if after not in AFTERS:
            questions.append({"rule": rid, "field": "after", "ask": f"{rid}: 동작한 뒤에도 {inp or '입력'}을 누르고 있으면 어떻게 할까요?",
                              "choices": [{"value": k, "label": v} for k, v in AFTERS.items()]})
            after = ""
        elif after == "repeat" and hold < REPEAT_MIN:
            problems.append(spec_problem("REPEAT_HOLD", f"{rid}: 반복하려면 누름 시간이 {REPEAT_MIN} ms 이상이어야 합니다.", rid, "after"))
        rules.append({"id": rid, "input": inp, "output": out, "action": action, "hold_ms": hold, "on_ms": on, "after": after,
                      "note": str(r.get("note") or "").strip()[:200]})
    spec = {"debounce_ms": deb, "rules": rules}
    return {"spec": spec, "problems": problems, "questions": questions, "ready": not problems and not questions}


def spec_key(spec: dict[str, Any]) -> str:
    """원문 메모는 동작을 바꾸지 않으므로 빌드 열쇠에서 뺀다."""
    core = {"debounce_ms": spec["debounce_ms"], "rules": [{k: v for k, v in r.items() if k != "note"} for r in spec["rules"]]}
    return _sha(_canon(core).encode())


def _ms(v: Any) -> str:
    return f"{v:,} ms" if isinstance(v, int) else "빈칸"


def _field_text(rule: dict[str, Any], field: str) -> str:
    v = rule.get(field)
    if field == "action":
        return ACTIONS.get(v, str(v))
    if field == "after":
        return AFTERS.get(v, "빈칸")
    if field in ("hold_ms", "on_ms"):
        return _ms(v)
    return str(v or "빈칸")


def spec_diff(old: Optional[dict[str, Any]], new: dict[str, Any]) -> dict[str, Any]:
    """이전 조건표와 달라진 칸 · 다시 볼 시험. 메모만 바뀐 것은 동작 변화로 세지 않는다."""
    if not old:
        return {"first": True, "changes": [], "recheck": [], "text": ""}
    before = {r["id"]: r for r in old.get("rules", [])}
    after = {r["id"]: r for r in new.get("rules", [])}
    changes: list[dict[str, Any]] = []
    recheck: set[str] = set()
    for rid in sorted(set(before) | set(after)):
        a, b = before.get(rid), after.get(rid)
        if not a or not b:
            changes.append({"rule": rid, "field": "rule", "label": "규칙", "before": "없음" if not a else "있음", "after": "있음" if b else "뺌"})
            if b:
                recheck |= {f"{rid}-{n}" for n in TEST_NAMES}
            continue
        for f in FIELD_LABELS:
            if a.get(f) != b.get(f):
                changes.append({"rule": rid, "field": f, "label": FIELD_LABELS[f], "before": _field_text(a, f), "after": _field_text(b, f)})
                recheck |= {f"{rid}-{n}" for n in RECHECK[f]}
    if old.get("debounce_ms") != new.get("debounce_ms"):
        changes.append({"rule": "", "field": "debounce_ms", "label": "흔들림 인정", "before": _ms(old.get("debounce_ms")),
                        "after": _ms(new.get("debounce_ms"))})
        recheck |= {f"{r['id']}-{n}" for r in new.get("rules", []) for n in (2, 3, 6)}
    text = " · ".join(f"{(c['rule'] + ' ') if c['rule'] else ''}{c['label']} {c['before']} → {c['after']}" for c in changes)
    return {"first": False, "changes": changes, "recheck": sorted(recheck), "text": text}


# ---------------------------------------------------------------- 핀
def pin_code(pin: str) -> Optional[tuple[int, int]]:
    m = re.fullmatch(r"P([A-F])(\d{1,2})", (pin or "").upper())
    if not m or m.group(1) not in PORTS or int(m.group(2)) > 15:
        return None
    return PORTS[m.group(1)], int(m.group(2))


def used_pins(spec: dict[str, Any], bindings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """조건표가 쓰는 핀만 보드 핀표 순서대로. 조건표에 없는 핀은 초기화하지도 건드리지도 않는다."""
    names = {r["input"] for r in spec["rules"]} | {r["output"] for r in spec["rules"]}
    out = []
    for b in bindings:
        if b["signal_id"] in names:
            code = pin_code(b["pin"])
            out.append({"signal_id": b["signal_id"], "pin": b["pin"], "port": code[0] if code else None, "bit": code[1] if code else None,
                        "output": b["function"] == "gpio_out", "active_high": b.get("active_level") == "high",
                        "active_level": b.get("active_level") or "", "pull": b.get("pull") or "none",
                        "verified": b.get("epistemic_state") == "verified"})
    return out


def pin_check(part: str, bindings: list[dict[str, Any]], pins: list[dict[str, Any]]) -> dict[str, Any]:
    """보드 전체의 충돌은 막고, 조건표가 쓰는 핀은 대조 · 극성 · 디버그 핀까지 본다."""
    from .fw_build import interface_check

    iface = interface_check(part, bindings)
    used = {p["signal_id"] for p in pins}
    blocks = [dict(v) for v in iface["violations"]]
    unknown = [u for u in iface["unknown"] if u.get("signal_id") in used or u.get("code") in ("PART_UNKNOWN", "PACKAGE_PINS_UNKNOWN")]
    swd = (load_catalog().get("swd_pins") or {})
    for p in pins:
        if p["port"] is None:
            blocks.append({"code": "PIN_NAME_INVALID", "signal_id": p["signal_id"], "pin": p["pin"]})
        if p["pin"] in swd:
            blocks.append({"code": "SWD_RESERVED", "signal_id": p["signal_id"], "pin": p["pin"],
                           "detail": f"{swd[p['pin']]} 핀입니다. 보드 기록이 SWD 로 이뤄지므로 만든 펌웨어가 이 핀을 쓰면 다시 기록할 수 없게 됩니다."})
    if len(pins) > MAX_PINS:
        blocks.append({"code": "TOO_MANY_PINS", "detail": f"핀은 {MAX_PINS}개까지 씁니다."})
    return {"ok": not blocks and not unknown, "violations": blocks, "unknown": unknown, "warnings": iface["warnings"]}


# ---------------------------------------------------------------- 코드 조합
def config_c(spec: dict[str, Any], pins: list[dict[str, Any]]) -> str:
    index = {p["signal_id"]: i for i, p in enumerate(pins)}
    lines = ["/* RD-AX 생성: 조건표 → 설정 표 (ADR 073). 이 파일만 조건표로 바뀌고, 동작 코드는 기본 모듈에 있다. */",
             '#include "rdax_rules.h"', "", "const rdax_pin_t rdax_pins[] = {"]
    for p in pins:
        lines.append(f"    {{{p['port']}u, {p['bit']}u, {1 if p['active_high'] else 0}u, {1 if p['output'] else 0}u, "
                     f"{PULL_C.get(p['pull'], 'RDAX_PULL_NONE')}}},  /* {p['signal_id']} {p['pin']} */")
    lines += ["};", f"const uint8_t rdax_pin_count = {len(pins)}u;", "", "const rdax_rule_t rdax_rules[] = {"]
    for r in spec["rules"]:
        lines.append(f"    {{{index[r['input']]}u, {index[r['output']]}u, {ACTION_C[r['action']]}, {AFTER_C[r['after']]}, "
                     f"{r['hold_ms']}u, {r['on_ms'] or 0}u}},  /* {r['id']} */")
    lines += ["};", f"const uint8_t rdax_rule_count = {len(spec['rules'])}u;",
              f"const uint32_t rdax_debounce_ms = {spec['debounce_ms']}u;", ""]
    return "\n".join(lines)


def template_state(template_dir: Optional[Path]) -> dict[str, Any]:
    """보드 묶음(시작 파일 · 클록 · 포트)으로 쓸 수 있는지. main 이 들어 있으면 조합하지 않는다."""
    if not template_dir:
        return {"usable": True, "kind": "none", "startup": "rdax_minimal", "port": "rdax_basic", "problems": []}
    problems = []
    user = template_dir / "User"
    for c in sorted(user.rglob("*.c")) if user.is_dir() else []:
        text = c.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"\bint\s+main\s*\(", text):
            problems.append(f"{c.relative_to(template_dir).as_posix()}에 main 이 있습니다. 보드 묶음에는 시작 파일 · 클록 · 포트만 넣어 주세요.")
    vendor = sorted(template_dir.rglob("startup_gd32f3x0.[sS]"))
    port = (user / "rdax_port.c").is_file()
    return {"usable": not problems, "kind": "board", "startup": "vendor" if vendor else "rdax_minimal",
            "port": "board" if port else "rdax_basic", "problems": problems}


def compose(work: Path, spec: dict[str, Any], pins: list[dict[str, Any]], template_dir: Optional[Path]) -> dict[str, Any]:
    """빌드할 폴더를 새로 만든다. 보드 묶음을 복사하고 기본 모듈과 설정 표를 User/ 에 넣는다."""
    if work.exists():
        shutil.rmtree(work)
    if template_dir:
        shutil.copytree(template_dir, work, ignore=shutil.ignore_patterns("Debug", "Release", "build*", "*.hex", "*.elf", "*.bin", "*.map", "*.o"))
    user = work / "User"
    user.mkdir(parents=True, exist_ok=True)
    tpl = template_state(template_dir)
    files: dict[str, str] = {}
    for name in MODULE_FILES:
        files[f"User/{name}"] = (MODULE_DIR / name).read_text(encoding="utf-8")
    if tpl["port"] == "rdax_basic":
        files["User/rdax_port_gd32f3x0.c"] = (MODULE_DIR / "rdax_port_gd32f3x0.c").read_text(encoding="utf-8")
    files["User/rdax_main.c"] = (MODULE_DIR / "rdax_main.c").read_text(encoding="utf-8")
    files["User/rdax_config.c"] = config_c(spec, pins)
    for rel, text in files.items():
        (work / rel).write_text(text, encoding="utf-8")
    return {**tpl, "files": {rel: _sha(text.encode()) for rel, text in files.items()}, "config": files["User/rdax_config.c"]}


# ---------------------------------------------------------------- 필수 시험
def expected_edges(rule: dict[str, Any], deb: int, t0: int, length: int, level: int = 0) -> tuple[list[tuple[int, int]], int, int]:
    """논리 입력이 t0 에서 length ms 눌렸다 떨어질 때 출력 논리값이 바뀌는 시각.
    모듈 코드와 따로, 규칙의 뜻으로부터 바로 계산한다. 반환: (바뀜 목록, 끝난 시각, 마지막 출력값)."""
    h, p, action, after = rule["hold_ms"], rule["on_ms"] or 0, rule["action"], rule["after"]
    if length <= deb:  # 흔들림 인정 시간보다 오래 이어져야 확정된다(그 시간이 지난 틱에 아직 눌려 있어야 함)
        return [], t0 + length, level
    press, release = t0 + deb, t0 + length + deb   # 눌림 확정 · 해제 확정
    edges: list[tuple[int, int]] = []
    fire = press + h
    done = release
    while fire <= release:
        if action == "pulse":
            if not level:
                edges.append((fire, 1))
            edges.append((fire + p, 0))
            level = 0
            done = max(release, fire + p)
            if release <= fire + p or after == "wait_release":
                break
            fire = fire + p + h
        else:
            new = {"on": 1, "off": 0}.get(action, level ^ 1)
            if new != level:
                edges.append((fire, new))
            level = new
            if fire == release or after == "wait_release":
                break
            fire += h
    return edges, done, level


def _raw(pin: dict[str, Any], pressed: int) -> int:
    return pressed if pin["active_high"] else 1 - pressed


def required_tests(spec: dict[str, Any], pins: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """규칙마다 7가지 시험. 입력은 실제 레벨로 바꿔 넣고, 기대 출력도 실제 레벨로 적는다(극성까지 확인)."""
    index = {p["signal_id"]: i for i, p in enumerate(pins)}
    deb = spec["debounce_ms"]
    out: list[dict[str, Any]] = []
    for rule in spec["rules"]:
        i, o = index[rule["input"]], index[rule["output"]]
        h, p = rule["hold_ms"], rule["on_ms"] or 0
        t0 = 100 + deb
        span = max(h, deb + 1)

        def scen(n: int, presses: list[tuple[int, int]], resets: tuple[int, ...] = (), boot_held: int = 0, skip: str = "") -> None:
            changes: list[tuple[int, int, int]] = []
            edges: list[tuple[int, int]] = []
            level, end = 0, 0
            if boot_held:
                changes += [(0, i, 1), (boot_held, i, 0)]
                end = boot_held + deb
            for start, length in presses:
                changes += [(start, i, 1), (start + length, i, 0)]
                e, done, level = expected_edges(rule, deb, start, length, level)
                edges += e
                end = max(end, done)
            for r in resets:  # 리셋하면 출력이 꺼지고, 그 뒤로는 바뀌지 않아야 한다(눌린 채라 뗄 때까지 기다림)
                before = [(t, v) for t, v in edges if t < r]
                edges = before + ([(r, 0)] if before and before[-1][1] == 1 else [])
            changes.sort()
            out.append({"id": f"{rule['id']}-{n}", "rule": rule["id"], "name": TEST_NAMES[n], "skip": skip,
                        "changes": [(t, pin, _raw(pins[pin], v)) for t, pin, v in changes],
                        "resets": list(resets), "end": end + p + deb + 200,
                        "expect": [(o, t, _raw(pins[o], v)) for t, v in edges],
                        "idle": {k: _raw(q, 0) for k, q in enumerate(pins)}})

        boot = h + p + deb + 200
        scen(1, [(boot + deb + 100, span)], boot_held=boot)
        scen(2, [(t0, h - 1 if h - 1 > deb else deb)])  # 기준보다 1 ms 짧게, 또는 확정되지 않을 만큼 짧게
        scen(3, [(t0, span)])
        scen(4, [(t0, h + 2 * p + 2 * h + 300)])
        first_end = t0 + span + deb + p
        scen(5, [(t0, span), (first_end + deb + 100, span)])
        glitches = [(t0 + k * (deb + 5), deb) for k in range(5)]  # 인정 시간과 꼭 같은 길이의 흔들림은 거른다
        scen(6, glitches + [(t0 + 5 * (deb + 5) + 20, span)])
        fire = t0 + deb + h
        scen(7, [(t0, h + p + 500)], resets=(fire + (max(1, p // 2) if p else 5),))
    return out


def harness_c(tests: list[dict[str, Any]], pins: list[dict[str, Any]]) -> str:
    """시험 입력만 담은 호스트 실행 파일. 판정은 하지 않고 바뀐 출력만 찍는다(판정은 파이썬이 기대값과 비교)."""
    lines = ["/* RD-AX 생성: 필수 시험 입력. 판정은 서버가 따로 계산한 기대값과 비교한다. */",
             "#include <stdio.h>", '#include "rdax_rules.h"', "",
             "typedef struct { unsigned long at; unsigned char pin; unsigned char raw; } chg_t;",
             "typedef struct { const char *id; const chg_t *chg; unsigned n_chg; const unsigned long *rst; unsigned n_rst; unsigned long end; } scen_t;", ""]
    run = [t for t in tests if not t["skip"]]
    for k, t in enumerate(run):
        ch = t["changes"] or [(0, 0, 0)]
        lines.append(f"static const chg_t c{k}[] = {{" + ", ".join(f"{{{a}ul, {b}u, {c}u}}" for a, b, c in ch) + "};")
        rs = t["resets"] or [0]
        lines.append(f"static const unsigned long r{k}[] = {{" + ", ".join(f"{x}ul" for x in rs) + "};")
    lines.append("static const scen_t scen[] = {")
    for k, t in enumerate(run):
        lines.append(f'    {{"{t["id"]}", c{k}, {len(t["changes"])}u, r{k}, {len(t["resets"])}u, {t["end"]}ul}},')
    if not run:
        lines.append('    {"none", 0, 0u, 0, 0u, 0ul},')
    idle = ", ".join(f"{_raw(p, 0)}u" for p in pins) or "0u"
    lines += ["};", f"static const unsigned char idle[] = {{{idle}}};", "",
              "int main(void)", "{",
              f"    unsigned s, n_scen = {len(run)}u;",
              "    for (s = 0u; s < n_scen; s++) {",
              "        uint8_t raw[RDAX_MAX_PINS] = {0u}, on[RDAX_MAX_PINS] = {0u}, prev[RDAX_MAX_PINS] = {0u};",
              "        unsigned long now; unsigned c = 0u, r = 0u, i;",
              "        const scen_t *t = &scen[s];",
              "        for (i = 0u; i < rdax_pin_count; i++) { raw[i] = idle[i]; }",
              "        for (now = 0ul; now <= t->end; now++) {",
              "            while (c < t->n_chg && t->chg[c].at == now) { raw[t->chg[c].pin] = t->chg[c].raw; c++; }",
              "            if (now == 0ul || (r < t->n_rst && t->rst[r] == now)) {",
              "                rdax_rules_init((uint32_t)now);",
              "                if (now != 0ul) { r++; }",
              "            }",
              "            rdax_rules_step((uint32_t)now, raw, on);",
              "            for (i = 0u; i < rdax_pin_count; i++) {",
              "                if (!rdax_pins[i].output) { continue; }",
              "                { uint8_t lv = rdax_level((uint8_t)i, on[i]);",
              '                  if (now == 0ul) { printf("I %s %u %u\\n", t->id, i, (unsigned)lv); }',
              '                  else if (lv != prev[i]) { printf("E %s %u %lu %u\\n", t->id, i, now, (unsigned)lv); }',
              "                  prev[i] = lv; }",
              "            }",
              "        }",
              '        printf("D %s\\n", t->id);',
              "    }",
              "    return 0;", "}", ""]
    return "\n".join(lines)


def judge_tests(tests: list[dict[str, Any]], output: str, pins: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[str, dict[str, Any]] = {t["id"]: {"init": {}, "edges": [], "done": False} for t in tests}
    for line in output.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] in seen:
            got = seen[parts[1]]
            if parts[0] == "I" and len(parts) == 4:
                got["init"][int(parts[2])] = int(parts[3])
            elif parts[0] == "E" and len(parts) == 5:
                got["edges"].append((int(parts[2]), int(parts[3]), int(parts[4])))
            elif parts[0] == "D":
                got["done"] = True
    results = []
    for t in tests:
        base = {"id": t["id"], "rule": t["rule"], "name": t["name"]}
        if t["skip"]:
            results.append({**base, "status": "skipped", "detail": t["skip"]})
            continue
        got = seen[t["id"]]
        want_init = {k: _raw(p, 0) for k, p in enumerate(pins) if p["output"]}
        expect = sorted(t["expect"], key=lambda e: (e[1], e[0]))
        actual = sorted(got["edges"], key=lambda e: (e[1], e[0]))
        if not got["done"]:
            results.append({**base, "status": "failed", "detail": "시험이 끝까지 돌지 않았습니다."})
        elif got["init"] != want_init:
            results.append({**base, "status": "failed", "detail": "전원 투입 직후 출력이 꺼진 레벨이 아닙니다."})
        elif actual != expect:
            diff = next(((e, a) for e, a in zip(expect + [None] * len(actual), actual + [None] * len(expect)) if e != a), (None, None))
            results.append({**base, "status": "failed", "expect": expect, "actual": actual,
                            "detail": f"기대 {_edge_text(diff[0], pins)} · 실제 {_edge_text(diff[1], pins)}"})
        else:
            results.append({**base, "status": "passed", "edges": len(expect),
                            "detail": " → ".join(_edge_text(e, pins) for e in expect) or "출력 바뀜 없음"})
    return results


def _edge_text(edge: Optional[tuple[int, int, int]], pins: list[dict[str, Any]]) -> str:
    if not edge:
        return "없음"
    pin, at, lv = edge
    p = pins[pin]
    on = (lv == 1) == p["active_high"]
    return f"{p['signal_id']} {'켜짐' if on else '꺼짐'} {at:,} ms"


def run_required(work: Path, gcc: str, tests: list[dict[str, Any]], pins: list[dict[str, Any]]) -> dict[str, Any]:
    src = work / "User"
    host = work / "host_test"
    host.mkdir(exist_ok=True)
    (host / "rdax_required.c").write_text(harness_c(tests, pins), encoding="utf-8")
    exe = host / "rdax_required.exe"
    flags = ["-std=c99", "-Wall", "-Werror", "-O1", "-I", str(src)]
    comp = subprocess.run([gcc, *flags, str(host / "rdax_required.c"), str(src / "rdax_rules.c"), str(src / "rdax_config.c"), "-o", str(exe)],
                          capture_output=True, text=True, timeout=120, cwd=str(host))
    if comp.returncode != 0:
        return {"status": "failed", "compile_error": (comp.stderr or "")[-2000:], "tests": [], "passed": 0, "total": len(tests)}
    try:
        from .fw_build import _limits

        run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=TEST_TIMEOUT_S, cwd=str(host),
                             env={"PATH": "", "LANG": "C"}, preexec_fn=_limits())
    except subprocess.TimeoutExpired:
        return {"status": "failed", "detail": f"{TEST_TIMEOUT_S:g}초 안에 끝나지 않았습니다.", "tests": [], "passed": 0, "total": len(tests)}
    results = judge_tests(tests, run.stdout or "", pins)
    passed = sum(1 for r in results if r["status"] == "passed")
    failed = [r for r in results if r["status"] == "failed"]
    status = "failed" if failed or run.returncode != 0 else "passed"
    return {"status": status, "tests": results, "passed": passed, "skipped": sum(1 for r in results if r["status"] == "skipped"),
            "total": len(results), "failed_rules": sorted({r["rule"] for r in failed})}


# ---------------------------------------------------------------- HEX 검사 (빌드와 따로)
def elf_load_image(data: bytes) -> dict[int, int]:
    """ELF32 리틀엔디언의 적재 구간(PT_LOAD, 파일에 든 부분)을 물리 주소로 펼친다."""
    if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
        raise ValueError("32비트 리틀엔디언 ELF가 아닙니다.")
    phoff, = struct.unpack_from("<I", data, 28)
    phentsize, phnum = struct.unpack_from("<HH", data, 42)
    image: dict[int, int] = {}
    for k in range(phnum):
        p_type, p_offset, _vaddr, p_paddr, p_filesz = struct.unpack_from("<IIIII", data, phoff + k * phentsize)
        if p_type != 1 or not p_filesz:
            continue
        for j, b in enumerate(data[p_offset:p_offset + p_filesz]):
            image[p_paddr + j] = b
    return image


def segments(addresses: list[int]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for a in sorted(addresses):
        if out and a == out[-1]["_end"] + 1:
            out[-1]["_end"] = a
        else:
            out.append({"_start": a, "_end": a})
    return [{"start": f"0x{s['_start']:08X}", "end": f"0x{s['_end']:08X}", "bytes": s["_end"] - s["_start"] + 1} for s in out]


def inspect_build(hex_bytes: bytes, elf_bytes: bytes, part: str, keep: list[dict[str, Any]],
                  previous: Optional[bytes] = None) -> dict[str, Any]:
    """빌드가 만든 HEX 를 다시 읽는다. checks 가 모두 ok 여야 통과다."""
    from .fw_flash import FLASH_ORIGIN, RAM_ORIGIN, keep_pages, pages_of, parse_hex

    checks: list[dict[str, Any]] = []
    info = part_info(part) or {}
    flash, ram = int(info.get("flash_kb") or 0) * 1024, int(info.get("ram_kb") or 0) * 1024

    def add(key: str, label: str, ok: bool, detail: str) -> None:
        checks.append({"key": key, "label": label, "ok": ok, "detail": detail})

    try:
        image = parse_hex(hex_bytes)
    except ValueError as exc:
        add("format", "형식 · 체크섬", False, str(exc))
        return {"ok": False, "checks": checks, "sha256": _sha(hex_bytes)}
    add("format", "형식 · 체크섬", True, f"레코드 해석 완료 · 기록할 바이트 {len(image):,}")
    try:
        elf = elf_load_image(elf_bytes)
        diff = [a for a in set(elf) | set(image) if elf.get(a) != image.get(a)]
        add("elf", "ELF 적재 구간과 대조", not diff,
            "주소마다 같음" if not diff else f"다른 주소 {len(diff):,}곳 (처음 0x{min(diff):08X})")
    except (ValueError, struct.error) as exc:
        add("elf", "ELF 적재 구간과 대조", False, f"ELF를 읽지 못했습니다: {exc}")
    lo, hi = min(image), max(image)
    inside = FLASH_ORIGIN <= lo and hi < FLASH_ORIGIN + flash
    add("range", "Flash 범위", inside, f"0x{lo:08X} ~ 0x{hi:08X} · {part} Flash {flash // 1024} KB")
    vec = all(FLASH_ORIGIN + k in image for k in range(8))
    if vec:
        sp, pc = (int.from_bytes(bytes(image[FLASH_ORIGIN + i + k] for k in range(4)), "little") for i in (0, 4))
        ok = RAM_ORIGIN < sp <= RAM_ORIGIN + ram and not sp & 7 and bool(pc & 1) and (pc & ~1) in image
        add("vector", "시작 주소(벡터 표)", ok, f"스택 0x{sp:08X} · 시작 0x{pc:08X}")
    else:
        add("vector", "시작 주소(벡터 표)", False, "0x08000000 에 벡터 표가 없습니다.")
    pages = pages_of(image, PAGE_BYTES)
    clash = sorted(set(pages) & keep_pages(keep, PAGE_BYTES)) if keep else []
    if keep:
        add("keep", "보존 영역", not clash, "지우는 쪽이 보존 영역과 겹치지 않음" if not clash else
            f"0x{FLASH_ORIGIN + clash[0] * PAGE_BYTES:08X} 쪽을 지우게 됩니다")
    else:
        add("keep", "보존 영역", True, "보드 기록 등록에 보존 영역이 없습니다")
    erase = [f"0x{FLASH_ORIGIN + pg * PAGE_BYTES:08X}" for pg in (pages[0], pages[-1])] if pages else []
    report = {"ok": all(c["ok"] for c in checks), "checks": checks, "sha256": _sha(hex_bytes), "bytes": len(image),
              "segments": segments(list(image)), "pages": len(pages), "page_bytes": PAGE_BYTES,
              "erase": {"first": erase[0], "last": erase[-1]} if erase else {}, "keep_registered": bool(keep)}
    if previous:
        try:
            old = parse_hex(previous)
            changed = [a for a in set(old) | set(image) if old.get(a) != image.get(a)]
            report["vs_previous"] = {"changed_bytes": len(changed), "changed_pages": len(pages_of(changed, PAGE_BYTES)) if changed else 0}
        except ValueError:
            report["vs_previous"] = {"unreadable": True}
    return report


# ---------------------------------------------------------------- 저장소
def _row(cur: Any, row: tuple[Any, ...]) -> dict[str, Any]:
    return {d[0]: v for d, v in zip(cur.description, row)}


class MakeStore:
    def __init__(self, db_path: Path, workspace: Path):
        self._db = db_path
        self._ws = workspace
        with closing(connect(db_path)) as conn, conn:
            for stmt in DDL:
                conn.execute(stmt)

    def make_dir(self, pid: str, mid: str) -> Path:
        return self._ws.resolve() / safe_name(pid) / "fw_box" / "makes" / safe_name(mid)

    def _one(self, sql: str, args: tuple[Any, ...]) -> Optional[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _row
            return conn.execute(sql, args).fetchone()

    def _all(self, sql: str, args: tuple[Any, ...]) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _row
            return conn.execute(sql, args).fetchall()

    @staticmethod
    def _spec_out(r: dict[str, Any]) -> dict[str, Any]:
        return {"id": r["id"], "board": r["board"], "seq": r["seq"], "spec": json.loads(r["spec_json"]), "made_by": r["made_by"],
                "made_at": r["made_at"]}

    def specs(self, pid: str, board: str) -> list[dict[str, Any]]:
        return [self._spec_out(r) for r in self._all("SELECT * FROM fw_specs WHERE project_id=? AND board=? ORDER BY seq DESC", (pid, board))]

    def spec(self, pid: str, sid: str) -> Optional[dict[str, Any]]:
        r = self._one("SELECT * FROM fw_specs WHERE project_id=? AND id=?", (pid, sid))
        return self._spec_out(r) if r else None

    @retry_locked
    def save_spec(self, pid: str, board: str, spec: dict[str, Any], who: str) -> tuple[dict[str, Any], bool]:
        text = _canon(spec)
        sha = _sha(text.encode())
        with closing(connect(self._db)) as conn, conn:
            conn.row_factory = _row
            last = conn.execute("SELECT * FROM fw_specs WHERE project_id=? AND board=? ORDER BY seq DESC LIMIT 1", (pid, board)).fetchone()
            if last and last["spec_sha"] == sha:  # 마지막 판과 같으면 새 판을 만들지 않는다(예전 판으로 되돌리면 새 판이다)
                return self._spec_out(last), False
            seq = (last["seq"] if last else 0) + 1
            sid = "fws_" + uuid.uuid4().hex[:12]
            conn.execute("INSERT INTO fw_specs VALUES (?,?,?,?,?,?,?,?)", (sid, pid, board, seq, text, sha, who, _now()))
        return self.spec(pid, sid) or {}, True

    @staticmethod
    def _make_out(r: dict[str, Any]) -> dict[str, Any]:
        return {"id": r["id"], "board": r["board"], "spec_id": r["spec_id"], "template_id": r["template_id"], "status": r["status"],
                "steps": json.loads(r["steps_json"]), "result": json.loads(r["result_json"]) if r["result_json"] else None,
                "started_by": r["started_by"], "started_at": r["started_at"], "finished_at": r["finished_at"]}

    def make(self, pid: str, mid: str) -> Optional[dict[str, Any]]:
        r = self._one("SELECT * FROM fw_makes WHERE project_id=? AND id=?", (pid, mid))
        return self._make_out(r) if r else None

    def makes(self, pid: str, board: str, limit: int = 20) -> list[dict[str, Any]]:
        return [self._make_out(r) for r in self._all("SELECT * FROM fw_makes WHERE project_id=? AND board=? ORDER BY started_at DESC LIMIT ?",
                                                     (pid, board, limit))]

    def last_hex(self, pid: str, board: str, exclude: str) -> Optional[bytes]:
        for m in self.makes(pid, board, 10):
            if m["id"] != exclude and m["status"] == "done" and (m["result"] or {}).get("hex", {}).get("ok"):
                p = self.make_dir(pid, m["id"]) / "firmware.hex"
                if p.is_file():
                    return p.read_bytes()
        return None

    @retry_locked
    def start(self, pid: str, board: str, spec_id: str, template_id: str, key: str, who: str) -> tuple[dict[str, Any], bool]:
        with closing(connect(self._db)) as conn, conn:
            conn.row_factory = _row
            old = conn.execute("SELECT * FROM fw_makes WHERE project_id=? AND make_key=?", (pid, key)).fetchone()
            if old:
                return self._make_out(old), False
            mid = "fwm_" + uuid.uuid4().hex[:12]
            steps = [{"key": k, "label": label, "status": "pending", "detail": ""} for k, label in STEP_LABELS]
            conn.execute("INSERT INTO fw_makes(id, project_id, board, spec_id, template_id, make_key, status, steps_json, started_by, started_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?)", (mid, pid, board, spec_id, template_id, key, "running",
                                                          json.dumps(steps, ensure_ascii=False), who, _now()))
        return self.make(pid, mid) or {}, True

    @retry_locked
    def save(self, mid: str, steps: list[dict[str, Any]], status: str = "running", result: Optional[dict[str, Any]] = None) -> None:
        with closing(connect(self._db)) as conn, conn:
            conn.execute("UPDATE fw_makes SET steps_json=?, status=?, result_json=?, finished_at=? WHERE id=?",
                         (json.dumps(steps, ensure_ascii=False), status, json.dumps(result, ensure_ascii=False) if result is not None else "",
                          _now() if status != "running" else "", mid))

    @retry_locked
    def forget(self, pid: str, mid: str) -> None:
        """도구 설치 뒤 같은 조건표로 다시 누를 수 있게 열쇠만 푼다. 기록은 남긴다."""
        with closing(connect(self._db)) as conn, conn:
            conn.execute("UPDATE fw_makes SET make_key = make_key || ':' || id WHERE project_id=? AND id=?", (pid, mid))


def make_key(spec: dict[str, Any], board: dict[str, Any], template: Optional[dict[str, Any]], tools: dict[str, str],
             keep: list[dict[str, Any]]) -> str:
    cfg = {"spec": spec_key(spec), "part": board["mcu_part"], "bindings": board["bindings"], "template": (template or {}).get("tree_sha", ""),
           "tools": tools, "modules": MODULES, "keep": keep, "v": "fw-make-1"}
    return _sha(_canon(cfg).encode())


# ---------------------------------------------------------------- 실행
def eligibility(result: dict[str, Any]) -> dict[str, Any]:
    """기록 후보로 올릴 수 있는지와 그 이유. 팀장 승인 · 실제 기록은 보드 기록 화면(ADR 065)이 따로 한다."""
    why: list[str] = []
    if (result.get("pins") or {}).get("ok") is not True:
        why.append("조건표가 쓰는 핀 가운데 회로도와 대조하지 않았거나 충돌하는 핀이 있습니다.")
    if (result.get("tests") or {}).get("status") != "passed":
        why.append("필수 시험을 모두 통과하지 않았습니다.")
    if (result.get("hex") or {}).get("ok") is not True:
        why.append("HEX 검사를 통과하지 않았습니다.")
    comp = result.get("compose") or {}
    if comp.get("startup") != "vendor" or (result.get("target") or {}).get("startup") != "vendor":
        why.append("보드 묶음의 제조사 시작 파일 없이 만든 참고 결과입니다. 시작 파일 · 클록이 든 보드 묶음을 골라 다시 만들어 주세요.")
    if not result.get("flash_board"):
        why.append("보드 기록 등록(기판 판본 · 보존 영역)이 없습니다.")
    return {"ok": not why, "why": why}


def execute(store: MakeStore, fw_store: Any, manager: Any, pid: str, mid: str, *, keep: list[dict[str, Any]],
            flash_board: bool) -> dict[str, Any]:
    from .arm_gcc_builder import build_gcc
    from .fw_build import tool_state

    mk = store.make(pid, mid) or {}
    spec_row = store.spec(pid, mk["spec_id"]) or {}
    board = fw_store.board(pid, mk["board"]) or {}
    template = fw_store.source(pid, mk["template_id"]) if mk["template_id"] else None
    steps = mk["steps"]
    S = {s["key"]: s for s in steps}
    result: dict[str, Any] = {"bench": {"status": "unverified"}, "modules": MODULES, "spec_seq": spec_row.get("seq")}
    out = store.make_dir(pid, mid)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    base = Path(tempfile.mkdtemp(prefix="rdax_fwmake_"))

    def mark(key: str, status: str, detail: str, **data: Any) -> None:
        S[key].update({"status": status, "detail": detail, **({"data": data} if data else {})})
        store.save(mid, steps)

    def finish(final: str) -> dict[str, Any]:
        result["write"] = eligibility({**result, "flash_board": flash_board})
        for s in steps:
            if s["status"] == "pending":
                s["status"] = "skipped"
        store.save(mid, steps, final, result)
        if final == "incomplete":
            store.forget(pid, mid)
        return store.make(pid, mid) or {}

    try:
        tools = tool_state(manager)
        spec = spec_row["spec"]
        mark("fix", "ok", f"조건표 {spec_row['seq']}판 · 규칙 {len(spec['rules'])}개 · {board.get('mcu_part', '-')}"
             + (f" · 보드 묶음 {template['revision']}" if template else " · 보드 묶음 없음"),
             spec_id=spec_row["id"], template=(template or {}).get("tree_sha", ""), modules=MODULES)
        checked = check_spec(spec, board.get("bindings", []))
        pins = used_pins(checked["spec"], board.get("bindings", []))
        pc = pin_check(board.get("mcu_part", ""), board.get("bindings", []), pins)
        result["pins"] = {**pc, "used": pins}
        if pc["violations"]:
            mark("pins", "blocked", f"막는 항목 {len(pc['violations'])}건. 핀표를 고친 뒤 다시 만들어 주세요.", violations=pc["violations"])
        elif pc["unknown"]:
            mark("pins", "blocked", f"확인 전 {len(pc['unknown'])}건. 조건표가 쓰는 핀을 회로도와 대조하고 극성을 정해 주세요.", unknown=pc["unknown"])
        else:
            mark("pins", "ok", f"조건표가 쓰는 핀 {len(pins)}개 대조 완료", warnings=pc["warnings"])
        result["spec"] = {k: checked[k] for k in ("problems", "questions", "ready")}
        if not checked["ready"]:
            mark("spec", "blocked", f"고칠 칸 {len(checked['problems'])}건 · 정할 칸 {len(checked['questions'])}건")
        else:
            mark("spec", "ok", f"규칙 {len(spec['rules'])}개 · 흔들림 인정 {spec['debounce_ms']} ms")
        if not pc["ok"] or not checked["ready"]:
            return finish("done")
        tpl_dir = fw_store.source_dir(pid, template["id"]) if template else None
        tpl = template_state(tpl_dir)
        if not tpl["usable"]:
            mark("compose", "blocked", " ".join(tpl["problems"]))
            result["compose"] = tpl
            return finish("done")
        work = base / "project"
        comp = compose(work, checked["spec"], pins, tpl_dir)
        result["compose"] = {k: v for k, v in comp.items() if k != "config"}
        (out / "rdax_config.c").write_text(comp["config"], encoding="utf-8")
        mark("compose", "ok", f"기본 모듈 {', '.join(MODULES.values())} · 포트 {'보드 묶음' if comp['port'] == 'board' else 'RD-AX 기본'}"
             f" · 시작 파일 {'제조사' if comp['startup'] == 'vendor' else 'RD-AX 최소(참고용)'}")
        tests = required_tests(checked["spec"], pins)
        if tools["mingw_gcc"]["status"] != "ok":
            result["tests"] = {"status": "tool_required"}
            mark("tests", "waiting", "필수 시험용 호스트 GCC가 서버에 없습니다. 공학 툴체인에서 설치한 뒤 다시 만들면 이어서 진행합니다.")
            return finish("incomplete")
        res = run_required(work, tools["mingw_gcc"]["paths"]["gcc"], tests, pins)
        result["tests"] = res
        (out / "required_tests.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        if res["status"] != "passed":
            what = res.get("compile_error") and "시험 코드를 컴파일하지 못했습니다." or f"{res['total'] - res['passed'] - res.get('skipped', 0)}건 실패"
            mark("tests", "failed", f"{res['passed']}/{res['total']} 통과 · {what}", tests=res.get("tests"))
            mark("target", "blocked", "필수 시험이 실패해 대상 빌드를 하지 않았습니다.")
            return finish("done")
        mark("tests", "ok", f"{res['passed']}/{res['total']} 통과" + (f" · 건너뜀 {res['skipped']}" if res.get("skipped") else ""))
        target = build_gcc(work, manager=manager, mcu_part=board["mcu_part"], pin_states={}, out_dir=base / "target",
                           run_id=mid, pins_verified=True, work_base=base / "iso")
        result["target"] = {k: v for k, v in target.items() if k not in ("artifacts", "log_tail")}
        if target.get("status") == "tool_required":
            mark("target", "waiting", "대상 컴파일러(Arm GCC)가 서버에 없습니다. 공학 툴체인에서 설치한 뒤 다시 만들면 이어서 진행합니다.")
            return finish("incomplete")
        if target.get("status") != "built":
            result["target"]["log_tail"] = target.get("log_tail", "")
            mark("target", "failed", f"빌드 실패({target.get('code', '')}). 기록을 펌웨어 담당에게 전해 주세요.")
            return finish("done")
        arts = target["artifacts"]
        for kind in ("hex", "elf", "bin", "map"):
            shutil.copy2(arts[kind]["path"], out / f"firmware.{kind}")
        fits = "" if target.get("memory_fits") else " · 용량 초과"
        mark("target", "ok" if target.get("memory_fits") else "failed",
             f"Flash {target.get('flash_bytes')} B · RAM {target.get('ram_bytes')} B{fits}")
        hx = inspect_build((out / "firmware.hex").read_bytes(), (out / "firmware.elf").read_bytes(), board["mcu_part"], keep,
                           store.last_hex(pid, mk["board"], mid))
        hx["keep_used"] = keep
        if not target.get("memory_fits"):
            hx["checks"].append({"key": "size", "label": "용량", "ok": False, "detail": "Flash 또는 RAM 한도를 넘습니다."})
            hx["ok"] = False
        result["hex"] = hx
        bad = [c for c in hx["checks"] if not c["ok"]]
        mark("hex", "ok" if not bad else "failed", "모든 항목 통과" if not bad else " · ".join(f"{c['label']}: {c['detail']}" for c in bad))
        return finish("done")
    except Exception as exc:  # noqa: BLE001 — 멈춘 단계를 남긴다
        for s in steps:
            if s["status"] == "pending":
                s["status"], s["detail"] = "failed", f"내부 오류: {type(exc).__name__}"
                break
        result["error"] = str(exc)[:500]
        return finish("incomplete")
    finally:
        shutil.rmtree(base, ignore_errors=True)
        try:
            bundle(store, pid, mid)
        except Exception:  # noqa: BLE001 — 묶음은 결과 판정과 별개다
            pass


def bundle(store: MakeStore, pid: str, mid: str) -> None:
    mk = store.make(pid, mid)
    if not mk or mk["status"] == "running":
        return
    out = store.make_dir(pid, mid)
    spec = store.spec(pid, mk["spec_id"]) or {}
    name = f"fw-make-{mk['board']}-{spec.get('seq', 0):02d}-{mid[-6:]}.zip"
    manifest = {"make": mid, "board": mk["board"], "spec": spec.get("spec"), "spec_seq": spec.get("seq"), "steps": mk["steps"],
                "result": {k: v for k, v in (mk["result"] or {}).items() if k not in ("tests",)},
                "bench": "실물 동작 미확인", "generated_at": _now()}
    rows = ["id,rule,name,status,detail"] + [",".join(str(t.get(k, "")).replace(",", " ") for k in ("id", "rule", "name", "status", "detail"))
                                             for t in ((mk["result"] or {}).get("tests") or {}).get("tests", [])]
    with zipfile.ZipFile(out / name, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        zf.writestr("required_tests.csv", ("\n".join(rows) + "\n").encode("utf-8-sig"))
        for f in ("rdax_config.c", "firmware.hex", "firmware.elf", "firmware.bin", "firmware.map"):
            if (out / f).is_file():
                zf.write(out / f, f if f == "rdax_config.c" else f"target/{f}")
    result = mk["result"] or {}
    result["bundle"] = {"name": name}
    steps = mk["steps"]
    for s in steps:
        if s["key"] == "bundle":
            s["status"], s["detail"] = "ok", f"결과 묶음 {name}"
    store.save(mid, steps, mk["status"], result)


# ---------------------------------------------------------------- API
def install(app: Any, engine: Any, *, fw_store: Any, ensure_visible: Callable[..., Any], who: Callable[..., str],
            audit: Callable[..., None], manager: Any) -> MakeStore:
    from .fw_build import tool_state

    store = MakeStore(engine.settings.db_path, engine.settings.workspace_dir)
    app.state.fw_make = store
    tasks: set[Any] = set()

    def need_view(request: Request, pid: str) -> Any:
        ctx = ensure_visible(request, pid)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "펌웨어 만들기를 볼 권한이 없습니다.")
        return ctx

    def changed(pid: str, message: str) -> None:
        engine.events.broadcast({"type": "project", "project_id": pid, "message": message})

    def flash_reg(pid: str, board: str) -> Optional[dict[str, Any]]:
        fl = getattr(app.state, "fw_flash", None)
        return fl.board(pid, board) if fl else None

    def the_board(pid: str, name: str) -> dict[str, Any]:
        b = fw_store.board(pid, name)
        if not b:
            raise HTTPException(404, "펌웨어 빌드 화면에서 보드와 핀 연결표를 먼저 정해 주세요.")
        return b

    def templates(pid: str, board: str) -> list[dict[str, Any]]:
        out = []
        for s in fw_store.sources(pid):
            if s["board"] == board:
                st = template_state(fw_store.source_dir(pid, s["id"]))
                out.append({"id": s["id"], "revision": s["revision"], "usable": st["usable"], "startup": st["startup"],
                            "port": st["port"], "problems": st["problems"], "uploaded_at": s["uploaded_at"]})
        return out

    @app.get("/api/projects/{project_id}/fw/make")
    async def fw_make_home(project_id: str, request: Request, board: str = "") -> dict[str, Any]:
        need_view(request, project_id)
        b = the_board(project_id, board)
        specs = store.specs(project_id, b["board"])
        cur = specs[0] if specs else None
        checked = check_spec(cur["spec"], b["bindings"]) if cur else None
        diff = spec_diff(specs[1]["spec"] if len(specs) > 1 else None, cur["spec"]) if cur else None
        reg = flash_reg(project_id, b["board"])
        return {"board": b["board"], "mcu_part": b["mcu_part"], "spec": cur, "check": checked, "diff": diff,
                "specs": [{k: s[k] for k in ("id", "seq", "made_by", "made_at")} for s in specs[:10]],
                "makes": store.makes(project_id, b["board"]), "templates": await asyncio.to_thread(templates, project_id, b["board"]),
                "signals": [{"signal_id": x["signal_id"], "function": x["function"], "pin": x["pin"], "active_level": x["active_level"],
                             "verified": x["epistemic_state"] == "verified"} for x in b["bindings"]],
                "actions": ACTIONS, "afters": AFTERS, "modules": MODULES,
                "flash_board": {"rev": reg["rev"], "keep": reg["keep"]} if reg else None,
                "limits": {"rules": MAX_RULES, "hold_ms": HOLD_MAX, "on_ms": ON_MAX, "debounce_ms": DEBOUNCE_MAX, "repeat_min": REPEAT_MIN}}

    @app.put("/api/projects/{project_id}/fw/make/spec")
    async def fw_make_spec(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        need_view(request, project_id)
        b = the_board(project_id, str(body.get("board") or ""))
        checked = check_spec(body.get("spec"), b["bindings"])
        if checked["problems"]:
            raise HTTPException(400, {"message": checked["problems"][0]["message"], "problems": checked["problems"]})
        prev = store.specs(project_id, b["board"])
        row, new = await asyncio.to_thread(store.save_spec, project_id, b["board"], checked["spec"], who(request))
        if new:
            audit(request, "펌웨어 조건표 저장", project_id, f"{b['board']} {row['seq']}판 규칙 {len(checked['spec']['rules'])}개")
            engine.changes.record(entity="fw_spec", label="펌웨어 조건표", project_id=project_id, entity_id=row["id"],
                                  title=f"{b['board']} 조건표 {row['seq']}판", verb="저장", need="view_artifacts")
            changed(project_id, "펌웨어 조건표 갱신")
        return {"spec": row, "new": new, "check": checked, "diff": spec_diff(prev[0]["spec"] if prev and new else None, row["spec"])}

    @app.post("/api/projects/{project_id}/fw/make")
    async def fw_make_run(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        need_view(request, project_id)
        b = the_board(project_id, str(body.get("board") or ""))
        sp = store.spec(project_id, str(body.get("spec_id") or ""))
        if not sp or sp["board"] != b["board"]:
            raise HTTPException(404, "이 보드의 조건표를 찾을 수 없습니다.")
        checked = check_spec(sp["spec"], b["bindings"])
        if not checked["ready"]:
            first = (checked["problems"] or checked["questions"])[0]
            raise HTTPException(400, {"message": first.get("message") or first.get("ask"), "problems": checked["problems"],
                                      "questions": checked["questions"]})
        tid = str(body.get("template_id") or "")
        tpl = fw_store.source(project_id, tid) if tid else None
        if tid and (not tpl or tpl["board"] != b["board"]):
            raise HTTPException(404, "이 보드의 보드 묶음을 찾을 수 없습니다.")
        reg = flash_reg(project_id, b["board"])
        keep = (reg or {}).get("keep") or []
        tools = {k: v["status"] for k, v in (await asyncio.to_thread(tool_state, manager)).items()}
        key = make_key(sp["spec"], b, tpl, tools, keep)
        mk, new = store.start(project_id, b["board"], sp["id"], tid, key, who(request))
        if new:
            audit(request, "펌웨어 만들기 실행", project_id, f"{b['board']} 조건표 {sp['seq']}판")
            engine.changes.record(entity="fw_make", label="펌웨어 만들기", project_id=project_id, entity_id=mk["id"],
                                  title=f"{b['board']} 조건표 {sp['seq']}판", verb="실행", need="view_artifacts")

            async def go() -> None:
                await asyncio.to_thread(execute, store, fw_store, manager, project_id, mk["id"], keep=keep, flash_board=bool(reg))
                changed(project_id, "펌웨어 만들기 완료")
            t = asyncio.get_running_loop().create_task(go())
            tasks.add(t)
            t.add_done_callback(tasks.discard)
        return {"make": mk, "reused": not new}

    @app.get("/api/projects/{project_id}/fw/make/{make_id}")
    async def fw_make_get(project_id: str, make_id: str, request: Request) -> dict[str, Any]:
        need_view(request, project_id)
        mk = store.make(project_id, make_id)
        if not mk:
            raise HTTPException(404, "만들기 기록을 찾을 수 없습니다.")
        return mk

    def artifact(project_id: str, make_id: str, request: Request, what: str) -> FileResponse:
        need_view(request, project_id)
        mk = store.make(project_id, make_id)
        if not mk:
            raise HTTPException(404, "만들기 기록을 찾을 수 없습니다.")
        res = mk["result"] or {}
        if what == "hex":
            path = store.make_dir(project_id, make_id) / "firmware.hex"
            if not path.is_file() or not (res.get("hex") or {}).get("ok"):
                raise HTTPException(404, "검사를 통과한 HEX가 없습니다.")
            spec = store.spec(project_id, mk["spec_id"]) or {}
            name = f"{safe_name(mk['board'])}-spec{spec.get('seq', 0):02d}-{make_id[-6:]}.hex"
            audit(request, "펌웨어 만들기 HEX 내려받기", project_id, name)
            return FileResponse(path, filename=name, media_type="application/octet-stream")
        name = (res.get("bundle") or {}).get("name", "")
        path = store.make_dir(project_id, make_id) / name if name else None
        if not path or not path.is_file():
            raise HTTPException(404, "결과 묶음이 아직 없습니다.")
        audit(request, "펌웨어 만들기 묶음 내려받기", project_id, name)
        return FileResponse(path, filename=name, media_type="application/zip")

    @app.get("/api/projects/{project_id}/fw/make/{make_id}/hex")
    async def fw_make_hex(project_id: str, make_id: str, request: Request) -> FileResponse:
        return artifact(project_id, make_id, request, "hex")

    @app.get("/api/projects/{project_id}/fw/make/{make_id}/bundle")
    async def fw_make_bundle(project_id: str, make_id: str, request: Request) -> FileResponse:
        return artifact(project_id, make_id, request, "bundle")

    @app.post("/api/projects/{project_id}/fw/make/{make_id}/offer")
    async def fw_make_offer(project_id: str, make_id: str, request: Request) -> dict[str, Any]:
        """기록 후보로 올린다(승인 전). 팀장 승인과 기록은 보드 기록 화면에서 따로 한다."""
        need_view(request, project_id)
        mk = store.make(project_id, make_id)
        if not mk or mk["status"] != "done":
            raise HTTPException(404, "끝난 만들기 기록을 찾을 수 없습니다.")
        res = mk["result"] or {}
        if not (res.get("write") or {}).get("ok"):
            raise HTTPException(409, {"message": "기록 후보 자격이 없습니다.", "why": (res.get("write") or {}).get("why", [])})
        fl, reg, b = getattr(app.state, "fw_flash", None), flash_reg(project_id, mk["board"]), the_board(project_id, mk["board"])
        if not fl or not reg:
            raise HTTPException(400, "보드 기록 화면에서 기판 판본을 먼저 등록해 주세요.")
        if _canon(reg.get("keep") or []) != _canon(((res.get("hex") or {}).get("keep_used")) or reg.get("keep") or []):
            raise HTTPException(409, "만든 뒤 보존 영역이 바뀌었습니다. 다시 만들어 주세요.")
        data = (store.make_dir(project_id, make_id) / "firmware.hex").read_bytes()
        if _sha(data) != res["hex"]["sha256"]:
            raise HTTPException(409, "저장된 HEX가 검사한 파일과 다릅니다.")
        spec = store.spec(project_id, mk["spec_id"]) or {}
        name = f"{mk['board']}-spec{spec.get('seq', 0):02d}-{make_id[-6:]}.hex"
        try:
            got = await asyncio.to_thread(fl.add_hex, project_id, reg, b["mcu_part"], name, data, who(request))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not got["duplicate"]:
            audit(request, "펌웨어 만들기 결과를 기록 후보로 올림", project_id, f"{mk['board']} {name}")
            engine.changes.record(entity="fw_hex", label="기록용 HEX", project_id=project_id, entity_id=got["id"], title=name,
                                  verb="올림", need="view_artifacts")
            changed(project_id, "기록용 HEX 갱신")
        return got

    return store
