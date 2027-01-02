"""Engine 4.34.0: 펌웨어 근거 사슬 · 자연어 조건표 초안 · 검증 템플릿 (RD-AX 5.0 작업 단위 18, ADR 100).

통합설계안 v1.2 14.4(펌웨어 행 · 보드 기록 연결) · 24.5(예상 동작을 먼저 보인다) · 19.3(이전 시험의 구조만 가져오고 시료 · 승인 · 결과는 비운다),
지능개선안 6.1(「이대로 진행해도 돼?」의 HEX 행) · 6.2(펌웨어: 자연어 → 조건표 초안, 모듈이 표현하지 못하는 동작은 별도 구현 검토)를 구현한다.

- 근거 사슬: 보드 하나의 HEX 마다 조건표 → 필수 시험 → HEX 검사 → 기록 후보 → 기록 승인 → 보드 기록(검증) → 실물 동작 → 시험 대조를
  각 기록에서 다시 읽어 잇는다. 앞 단계가 통과했다고 뒤 단계를 채우지 않는다. 다른 보드판 · 다른 HEX 의 시험은 합격 근거로 세지 않는다.
- 자연어 초안: 정해진 낱말 규칙으로만 읽는다(모델 0회). 읽지 못한 칸은 비워 질문으로 돌려주고, 표현할 수 없는 동작은 규칙을 만들지 않는다.
- 검증 템플릿: 전 과정이 기록으로 확인된 사슬만 저장한다. 다른 보드에 적용하면 핀은 「대조 전」, 측정 설계는 작업안으로 만들고
  기판 판본 · HEX · 승인 · 시료 · 결과는 비운다.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .db_utils import connect, retry_locked
from .fw_make import ACTIONS, AFTERS, MODULES, check_spec, expected_edges, spec_diff, spec_key

STAGES = (("spec", "조건표"), ("tests", "필수 시험"), ("hex", "HEX 검사"), ("candidate", "기록 후보"), ("approve", "기록 승인"),
          ("write", "보드 기록"), ("behavior", "실물 동작"), ("lab", "시험 대조"))
STATE_KO = {"ok": "확인", "failed": "실패", "waiting": "대기", "unknown": "결과 모름", "none": "기록 없음"}
PLAN_KEYS = ("test_no", "req_key", "title", "channel", "time_column", "quantity", "unit", "time_unit", "level_unit", "target", "lower",
             "upper", "vih", "vil", "max_step", "rail_lo", "rail_hi", "min_repeats")
PIN_KEYS = ("signal_id", "pin", "function", "resource", "active_level", "voltage_v", "pull")

DDL = """CREATE TABLE IF NOT EXISTS fw_bench_templates (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, mcu_part TEXT NOT NULL, body_json TEXT NOT NULL, source_json TEXT NOT NULL,
    print TEXT NOT NULL, made_by TEXT NOT NULL, made_at TEXT NOT NULL, UNIQUE (print))"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canon(v: Any) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _same(a: str, b: str) -> bool:
    n = lambda v: re.sub(r"[\s_\-.]", "", str(v or "")).upper()  # noqa: E731
    return bool(n(a)) and n(a) == n(b)


def _st(state: str, detail: str, **ref: Any) -> dict[str, Any]:
    return {"state": state, "label": STATE_KO[state], "detail": detail, **({"ref": ref} if ref else {})}


# ================================================================ 근거 사슬
def _lab_stage(results: list[dict[str, Any]]) -> dict[str, Any]:
    """시료 · 시험마다 마지막 결과 하나. 합격 판정용만 세고 비교용은 따로 적는다(평균 없음)."""
    last: dict[tuple[str, str], dict[str, Any]] = {}
    for r in sorted(results, key=lambda r: r["created_at"], reverse=True):
        last.setdefault((r["test_no"], r["sample_id"]), r)
    rows = list(last.values())
    acc = [r for r in rows if r["purpose"] == "acceptance"]
    cmp_ = len(rows) - len(acc)
    n = {v: sum(1 for r in acc if r["verdict"] == v) for v in ("PASS", "FAIL", "INDETERMINATE")}
    text = f"합격 판정용 {len(acc)}건 중 통과 {n['PASS']}·실패 {n['FAIL']}·미판정 {n['INDETERMINATE']}" + (f" (비교용 {cmp_}건 별도)" if cmp_ else "")
    refs = [{"result_id": r["id"], "test_no": r["test_no"], "sample_id": r["sample_id"], "verdict": r["verdict"], "purpose": r["purpose"]}
            for r in sorted(rows, key=lambda r: (r["test_no"], r["sample_id"]))]
    if not acc:
        st = _st("none", "이 보드판 · HEX 로 기록한 합격 판정용 시험이 없습니다." + (f" 비교용 {cmp_}건은 합격 근거로 세지 않습니다." if cmp_ else ""))
    elif n["FAIL"]:
        st = _st("failed", text)
    elif n["INDETERMINATE"]:
        st = _st("unknown", text)
    else:
        st = _st("ok", text)
    st["results"] = refs
    st["tests"] = sorted({r["test_no"] for r in acc if r["verdict"] == "PASS"})
    return st


def build_chain(*, board: dict[str, Any], flash_board: Optional[dict[str, Any]], specs: list[dict[str, Any]], make: Optional[dict[str, Any]],
                hex_row: Optional[dict[str, Any]], job: Optional[dict[str, Any]], jobs: int, lab: list[dict[str, Any]], sha: str) -> dict[str, Any]:
    """HEX 하나의 사슬. 각 단계는 그 단계의 기록만 읽는다(앞 단계가 통과했다고 채우지 않는다)."""
    from .fw_flash import STATES as JOB_STATES, proofs

    res = (make or {}).get("result") or {}
    spec = next((s for s in specs if make and s["id"] == make["spec_id"]), None)
    latest = specs[0] if specs else None
    st: dict[str, dict[str, Any]] = {}
    if spec:
        st["spec"] = _st("ok", f"조건표 {spec['seq']}판 · 규칙 {len(spec['spec']['rules'])}개 · 흔들림 인정 {spec['spec']['debounce_ms']} ms",
                         spec_id=spec["id"], seq=spec["seq"])
    else:
        st["spec"] = _st("none", "펌웨어 만들기를 거치지 않고 올린 HEX 입니다. 조건표와 필수 시험 근거가 없습니다.")
    t = res.get("tests") or {}
    if not make:
        st["tests"] = _st("none", "필수 시험 기록이 없습니다.")
    elif t.get("status") == "passed":
        st["tests"] = _st("ok", f"{t.get('passed')}/{t.get('total')} 통과")
    elif t.get("status") == "tool_required":
        st["tests"] = _st("waiting", "필수 시험용 호스트 GCC 가 없어 멈췄습니다.")
    elif t:
        st["tests"] = _st("failed", f"{t.get('passed', 0)}/{t.get('total', 0)} 통과")
    else:
        st["tests"] = _st("none", "필수 시험 전에 멈췄습니다.")
    h = res.get("hex") or {}
    if make and h:
        bad = [c["label"] for c in h.get("checks", []) if not c.get("ok")]
        st["hex"] = _st("ok", f"ELF 적재 구간 대조 · 벡터 · 보존 영역 · 용량 통과 · {h.get('pages', 0)}쪽") if h.get("ok") else _st("failed", " · ".join(bad) + " 불일치")
    elif hex_row:
        st["hex"] = _st("ok", f"형식 · 범위 · 벡터 · 보존 영역 검사 통과 · {hex_row['info'].get('pages', 0)}쪽 (ELF 대조 없음)")
    else:
        st["hex"] = _st("none", "HEX 검사 기록이 없습니다.")
    w = res.get("write") or {}
    if make:
        st["candidate"] = _st("ok", "핀 대조 · 필수 시험 · HEX 검사 · 제조사 시작 파일 · 보드 기록 등록이 모두 있습니다.") if w.get("ok") \
            else _st("none", (w.get("why") or ["기록 후보 판정 전입니다."])[0])
    else:
        st["candidate"] = _st("none" if not hex_row else "ok", "직접 올린 HEX 입니다." if hex_row else "기록 후보가 아닙니다.")
    if not hex_row:
        st["approve"] = _st("none", "기록 후보로 올리지 않았습니다.")
    elif hex_row["status"] == "approved":
        st["approve"] = _st("ok", f"{hex_row['rev']} 기록 승인", hex_id=hex_row["id"], by=hex_row["decided_by"], at=hex_row["decided_at"])
    elif hex_row["status"] == "draft":
        st["approve"] = _st("waiting", f"{hex_row['rev']} 에 대한 팀장 기록 승인이 남았습니다.", hex_id=hex_row["id"])
    else:
        st["approve"] = _st("failed", f"팀장이 기록 승인을 거뒀습니다. {hex_row.get('note') or ''}".strip(), hex_id=hex_row["id"])
    pv = proofs(job) if job else None
    if not job:
        st["write"] = _st("none", "이 HEX 로 기록한 보드가 없습니다.")
    else:
        v = pv["verified"]
        label = f"{JOB_STATES[job['state']]} · 기판 끝자리 {job['uid'][-8:] or '—'}" + (f" · 기록 {jobs}회" if jobs > 1 else "")
        st["write"] = _st({"ok": "ok", "failed": "failed", "unknown": "unknown", "running": "waiting"}.get(v, "waiting" if job["state"] == "waiting" else "none"),
                          label, job_id=job["id"], rev=job["rev"])
    if not job or pv["verified"] != "ok":
        st["behavior"] = _st("none", "기록 검증을 통과한 보드에서 사람이 적습니다.")
    elif job["behavior"] == "confirmed":
        st["behavior"] = _st("ok", f"확인: {job['behavior_note']}", by=job["behavior_by"], at=job["behavior_at"])
    elif job["behavior"] == "failed":
        st["behavior"] = _st("failed", f"이상: {job['behavior_note']}", by=job["behavior_by"], at=job["behavior_at"])
    else:
        st["behavior"] = _st("none", "실물 동작을 아직 적지 않았습니다.")
    st["lab"] = _lab_stage(lab)

    stages = [{"key": k, "name": n, **st[k]} for k, n in STAGES]
    newer = spec and latest and latest["seq"] > spec["seq"]
    recheck = spec_diff(spec["spec"], latest["spec"]) if newer else None
    rev = (hex_row or {}).get("rev") or (flash_board or {}).get("rev") or ""
    return {"sha256": sha, "board": board["board"], "mcu_part": board["mcu_part"], "rev": rev,
            "hex_id": (hex_row or {}).get("id", ""), "hex_name": (hex_row or {}).get("name", "") or f"만들기 {(make or {}).get('id', '')[-6:]}",
            "make_id": (make or {}).get("id", ""), "stages": stages, "headline": headline(stages, rev),
            "verified": all(s["state"] == "ok" for s in stages) and bool(spec),
            "newer_spec": {"seq": latest["seq"], "text": recheck["text"], "recheck": recheck["recheck"]} if newer and recheck else None,
            "replay": replay_basis(make, spec), "print": hashlib.sha256(_canon([s["state"] for s in stages] + [sha, rev]).encode()).hexdigest()[:16]}


def headline(stages: list[dict[str, Any]], rev: str = "") -> str:
    """「이대로 진행해도 돼?」의 HEX 행(지능개선안 6.1). 처음 막힌 단계 하나만 말한다."""
    s = {x["key"]: x for x in stages}
    if s["spec"]["state"] == "none":
        return "조건표 · 필수 시험 근거가 없는 HEX 입니다. 펌웨어 만들기로 다시 만들면 근거가 이어집니다."
    if s["tests"]["state"] != "ok":
        return "필수 시험을 통과하지 않아 대상 빌드 결과를 쓸 수 없습니다." if s["tests"]["state"] == "failed" else "필수 시험이 끝나지 않았습니다."
    if s["hex"]["state"] != "ok":
        return "HEX 검사를 통과하지 않았습니다. 기록 후보로 올릴 수 없습니다."
    if s["candidate"]["state"] != "ok":
        return f"빌드는 끝났습니다. 기록 후보가 아닌 이유가 남아 있습니다: {s['candidate']['detail']}"
    if s["approve"]["state"] == "none":
        return "빌드는 끝났습니다. 기록 후보로 아직 올리지 않았습니다."
    if s["approve"]["state"] == "waiting":
        return "빌드는 끝났습니다. 이 보드판에 대한 기록 승인이 남아 있습니다."
    if s["approve"]["state"] == "failed":
        return "이 HEX 는 팀장이 기록 승인을 거뒀습니다. 다시 승인받기 전에는 기록하지 않습니다."
    w = s["write"]["state"]
    if w == "none":
        return "기록 승인은 끝났습니다. 보드에 아직 기록하지 않았습니다."
    if w == "waiting":
        return "보드 기록이 진행 중입니다. 결과가 오기 전에는 검증으로 보지 않습니다."
    if w == "unknown":
        return "기록 결과를 모릅니다. 같은 보드를 다시 읽어 확인하기 전에는 다시 쓰지 않습니다."
    if w == "failed":
        return "기록 검증이 실패했습니다. 이 보드는 이 HEX 와 같지 않습니다."
    b = s["behavior"]["state"]
    if b == "none":
        return "기록 검증은 통과했습니다. 실물 동작 확인이 남아 있습니다."
    if b == "failed":
        return "기록은 맞지만 실물 동작에 이상이 적혀 있습니다."
    lab = s["lab"]["state"]
    if lab == "none":
        return "실물 동작은 확인했습니다. 이 보드판 · HEX 의 합격 판정용 시험 기록이 없습니다."
    if lab == "failed":
        return f"시험 대조에 실패한 시료가 있습니다. {s['lab']['detail']}"
    if lab == "unknown":
        return f"시험 대조에 미판정이 남아 있습니다. {s['lab']['detail']}"
    return f"{rev + ' · ' if rev else ''}이 HEX 의 조건표부터 시험 대조까지 전 과정이 기록으로 확인됩니다."


def replay_basis(make: Optional[dict[str, Any]], spec: Optional[dict[str, Any]]) -> dict[str, Any]:
    """같은 결과를 다시 만들 때 필요한 값. 같은 열쇠면 펌웨어 만들기는 새로 빌드하지 않고 같은 기록을 연다."""
    if not make:
        return {"possible": False, "why": "만들기 기록이 없어 같은 조건으로 다시 만들 수 없습니다."}
    res = make.get("result") or {}
    return {"possible": True, "spec_key": spec_key(spec["spec"])[:16] if spec else "",
            "modules": res.get("modules") or {}, "template_id": make.get("template_id", ""), "startup": (res.get("target") or {}).get("startup", ""),
            "modules_now_same": (res.get("modules") or {}) == MODULES}


class ChainReader:
    """저장소 네 곳(보드 핀표 · 만들기 · 보드 기록 · 시험 대조)을 읽어 사슬을 잇는다. 쓰지 않는다."""

    def __init__(self, fw_store: Any, make_store: Any, flash_store: Any, lab_store: Any):
        self.fw, self.make, self.flash, self.lab = fw_store, make_store, flash_store, lab_store

    def chains(self, pid: str, board_name: str, *, lead: bool = False) -> dict[str, Any]:
        board = self.fw.board(pid, board_name)
        if not board:
            raise KeyError(board_name)
        specs = self.make.specs(pid, board["board"])
        makes = [m for m in self.make.makes(pid, board["board"], limit=50) if m["status"] == "done"]
        reg = self.flash.board(pid, board["board"]) if self.flash else None
        hexes = [h for h in (self.flash.hexes(pid) if self.flash else []) if h["board"] == board["board"]]
        jobs = [j for j in (self.flash.jobs(pid, limit=200) if self.flash else []) if j["board"] == board["board"] and j["kind"] == "write"]
        results = [r for r in self.lab.results(pid) if lead or r["share"] != "lead_only"] if self.lab else []
        by_sha: dict[str, dict[str, Any]] = {}
        for m in makes:
            sha = ((m.get("result") or {}).get("hex") or {}).get("sha256") or ""
            if sha and ((m["result"] or {}).get("hex") or {}).get("ok"):
                by_sha.setdefault(sha, {"make": m, "hexes": []})
        for h in hexes:
            by_sha.setdefault(h["sha256"], {"make": None, "hexes": []})["hexes"].append(h)
        out = []
        for sha, got in by_sha.items():
            rows = got["hexes"] or [None]
            for hx in rows:
                js = [j for j in jobs if hx and j["hex_id"] == hx["id"]]
                done = [j for j in js if j["state"] not in ("not_written",)]
                job = (done or js or [None])[0]
                lab = [r for r in results if (r.get("sample") or {}).get("hex_sha256") == sha and _same((r.get("sample") or {}).get("board", ""), board["board"])
                       and (not hx or _same((r.get("sample") or {}).get("board_rev", ""), hx["rev"]))]
                out.append(build_chain(board=board, flash_board=reg, specs=specs, make=got["make"], hex_row=hx, job=job, jobs=len(js), lab=lab, sha=sha))
        stamp = {c["sha256"]: max([h["uploaded_at"] for h in hexes if h["sha256"] == c["sha256"]] +
                                  [m["started_at"] for m in makes if ((m.get("result") or {}).get("hex") or {}).get("sha256") == c["sha256"]] or [""])
                 for c in out}
        out.sort(key=lambda c: stamp.get(c["sha256"], ""), reverse=True)
        return {"board": board["board"], "mcu_part": board["mcu_part"], "rev": (reg or {}).get("rev", ""), "chains": out,
                "verified": [c["sha256"] for c in out if c["verified"]]}

    def one(self, pid: str, key: str, *, lead: bool = False) -> Optional[dict[str, Any]]:
        """HEX 지문 · 기록용 HEX 번호 · 만들기 번호로 사슬 하나를 찾는다(코파일럿 선택 대상 재조회)."""
        for b in self.fw.boards(pid):
            try:
                got = self.chains(pid, b["board"], lead=lead)
            except KeyError:
                continue
            for c in got["chains"]:
                if key and key in (c["sha256"], c["hex_id"], c["make_id"]):
                    return c
        return None


# ================================================================ 자연어 → 조건표 초안 (모델 0회)
_UNSUPPORTED = (
    (r"짧게.*길게|길게.*짧게|두\s*번\s*(누르|클릭)|더블\s*클릭", "press_split", "짧게 · 길게 누름이나 두 번 누름을 나누는 동작"),
    (r"깜빡|점멸|blink", "blink", "주기적으로 깜빡이는 출력"),
    (r"PWM|pwm|밝기|디밍|듀티", "pwm", "밝기 · 세기를 조절하는 PWM 출력"),
    (r"센서|ADC|adc|온도|전압을\s*읽|전류를\s*읽|측정(하|해)", "sensor", "센서 · 아날로그 값 읽기"),
    (r"UART|uart|I2C|i2c|SPI|spi|통신|블루투스|BLE|시리얼", "comm", "통신으로 주고받기"),
    (r"동시에\s*누르|함께\s*누르|같이\s*누르", "combo", "두 입력을 함께 누르는 조합"),
)
_IN_WORDS = r"버튼|스위치|키|입력"
_OUT_WORDS = r"LED|led|램프|불|모터|히터|진동|출력|부저"
_NUM = r"(\d+(?:[.,]\d+)?)\s*(밀리초|ms|초|분)"


def _to_ms(num: str, unit: str) -> int:
    v = float(num.replace(",", "."))
    return int(round(v * {"밀리초": 1, "ms": 1, "초": 1000, "분": 60_000}[unit]))


def _pick(clause: str, signals: list[dict[str, Any]], words: str) -> tuple[Optional[str], str]:
    """이름이 나오면 그 신호, 일반 낱말이면 후보가 하나일 때만. (신호, 근거 낱말)."""
    named = [s["signal_id"] for s in signals if re.search(rf"(?<![A-Za-z0-9_]){re.escape(s['signal_id'])}(?![A-Za-z0-9_])", clause, re.I)]
    if len(named) == 1:
        return named[0], named[0]
    if len(named) > 1:
        return None, ""
    m = re.search(words, clause)
    if m and len(signals) == 1:
        return signals[0]["signal_id"], m.group(0)
    return None, m.group(0) if m else ""


def _after(rule: dict[str, Any], clause: str, filled: list[dict[str, str]]) -> None:
    once = re.search(r"한\s*번만|재입력\s*무시|다시\s*눌러야|뗀\s*뒤|떼고\s*다시", clause)
    again = re.search(r"반복|계속\s*누르고\s*있으면\s*(다시|또)|누르는\s*동안\s*계속", clause)
    if again:
        rule["after"] = "repeat"
        filled.append({"rule": rule["id"], "field": "after", "value": AFTERS["repeat"], "from": again.group(0)})
    elif once:
        rule["after"] = "wait_release"
        filled.append({"rule": rule["id"], "field": "after", "value": AFTERS["wait_release"], "from": once.group(0)})


def draft_spec(text: str, bindings: list[dict[str, Any]]) -> dict[str, Any]:
    """하고 싶은 동작 글 → 조건표 초안. 읽은 칸 · 가정한 칸 · 정할 칸 · 별도 구현 검토를 따로 돌려준다."""
    text = (text or "").strip()[:1000]
    ins = [b for b in bindings if b["function"] in ("gpio_in", "exti")]
    outs = [b for b in bindings if b["function"] == "gpio_out"]
    deb_m = re.search(r"(흔들림|디바운스|채터링)[^\d]{0,8}(\d{1,3})\s*ms", text)
    deb = int(deb_m.group(2)) if deb_m else 30
    filled: list[dict[str, str]] = []
    assumed: list[dict[str, str]] = []
    unsupported: list[dict[str, str]] = []
    rules: list[dict[str, Any]] = []
    if deb_m:
        filled.append({"rule": "", "field": "debounce_ms", "value": f"{deb} ms", "from": deb_m.group(0)})
    clauses = [c.strip() for c in re.split(r"[.\n;]|그리고|또한|\s또\s", text) if c.strip()]
    for clause in clauses:
        skip = False
        for pat, kind, why in _UNSUPPORTED:
            m = re.search(pat, clause)
            if m:
                unsupported.append({"text": clause[:120], "kind": kind, "why": f"{why}은 지금 기본 모듈이 표현하지 못합니다. 규칙을 만들지 않고 별도 구현 검토로 보냅니다."})
                skip = True
                break
        if skip:
            continue
        if not re.search(rf"{_IN_WORDS}|누르|누를|눌러", clause) and not re.search(_OUT_WORDS, clause):
            continue
        acts = re.search(rf"{_OUT_WORDS}|켜|끄|꺼|구동|점등|토글|번갈아", clause) or any(
            re.search(rf"(?<![A-Za-z0-9_]){re.escape(s['signal_id'])}(?![A-Za-z0-9_])", clause, re.I) for s in outs)
        if not acts and rules:  # 「계속 누르면 한 번만 동작」처럼 앞 규칙을 더 설명하는 문장
            _after(rules[-1], clause, filled)
            continue
        rid = f"R{len(rules) + 1:02d}"
        inp, in_word = _pick(clause, ins, _IN_WORDS)
        out, out_word = _pick(clause, outs, _OUT_WORDS)
        rule: dict[str, Any] = {"id": rid, "input": inp or "", "output": out or "", "action": "pulse", "hold_ms": 0, "on_ms": None, "after": "", "note": clause[:200]}
        for field, got, word, pool, what in (("input", inp, in_word, ins, "입력"), ("output", out, out_word, outs, "출력")):
            if got:
                filled.append({"rule": rid, "field": field, "value": got, "from": word})
            elif not word and len(pool) == 1:  # 말하지 않았고 보드에 하나뿐일 때만 고르고, 고른 사실을 보인다
                rule[field] = pool[0]["signal_id"]
                assumed.append({"rule": rid, "field": field, "value": rule[field],
                                "why": f"{what}을 말하지 않아 보드 핀표의 하나뿐인 디지털 {what} {rule[field]}을 골랐습니다."})
        hold = re.search(rf"{_NUM}\s*(이상\s*)?(길게\s*)?(누르|눌러|누를)", clause)
        if hold:
            rule["hold_ms"] = _to_ms(hold.group(1), hold.group(2))
            filled.append({"rule": rid, "field": "hold_ms", "value": f"{rule['hold_ms']:,} ms", "from": hold.group(0)})
        else:
            assumed.append({"rule": rid, "field": "hold_ms", "value": "0 ms",
                            "why": "누름 시간을 말하지 않아 눌림을 인정하는 즉시 동작하는 것으로 두었습니다."})
        toggle = re.search(r"토글|번갈아|켜짐\s*·?\s*꺼짐|켜고\s*끄기를|상태를\s*바꾸", clause)
        dur = re.search(rf"{_NUM}\s*(동안|간)?\s*(켜|구동|동작|점등|돌|울)", clause)
        off_only = re.search(r"(끄|꺼)\s*(면|라|고|기|짐|줘|요|$)", clause) and not re.search(r"켜", clause)
        if toggle:
            rule["action"], rule["on_ms"] = "toggle", 0
            filled.append({"rule": rid, "field": "action", "value": ACTIONS["toggle"], "from": toggle.group(0)})
        elif dur:
            rule["on_ms"] = _to_ms(dur.group(1), dur.group(2))
            filled.append({"rule": rid, "field": "action", "value": ACTIONS["pulse"], "from": dur.group(0)})
            filled.append({"rule": rid, "field": "on_ms", "value": f"{rule['on_ms']:,} ms", "from": dur.group(0)})
        elif off_only:
            rule["action"], rule["on_ms"] = "off", 0
            filled.append({"rule": rid, "field": "action", "value": ACTIONS["off"], "from": off_only.group(0)})
        elif re.search(r"켜고.*(꺼|끄)|자동으로\s*(꺼|끄)", clause):
            filled.append({"rule": rid, "field": "action", "value": ACTIONS["pulse"], "from": "켜고 … 끔"})
        elif re.search(r"켜\s*(지|져|면|라|줘|기|고|요|$)|켬|점등", clause):
            rule["action"], rule["on_ms"] = "on", 0
            filled.append({"rule": rid, "field": "action", "value": ACTIONS["on"], "from": "켜"})
        _after(rule, clause, filled)
        rules.append(rule)
    spec = {"debounce_ms": deb, "rules": rules}
    checked = check_spec(spec, bindings) if rules else {"spec": spec, "problems": [], "questions": [], "ready": False}
    asks = list(checked["questions"])
    for r in rules:  # 입력 · 출력을 정하지 못한 칸은 고를 수 있게 묻는다(문제로 막지 않는다)
        for field, pool in (("input", ins), ("output", outs)):
            if not r[field]:
                asks.insert(0, {"rule": r["id"], "field": field, "ask": f"{r['id']}: 어느 {'입력' if field == 'input' else '출력'}을 쓸까요?",
                                "choices": [{"value": s["signal_id"], "label": f"{s['signal_id']} · {s['pin']}"} for s in pool]})
    problems = [p for p in checked["problems"] if p["code"] not in ("INPUT_UNKNOWN", "OUTPUT_UNKNOWN")]
    return {"spec": checked["spec"] if rules else spec, "filled": filled, "assumed": assumed, "questions": asks, "problems": problems,
            "unsupported": unsupported, "timeline": [timeline(r, deb) for r in checked["spec"]["rules"]] if rules else [],
            "ready": bool(rules) and checked["ready"] and not problems and not any(not r["input"] or not r["output"] for r in rules),
            "model_calls": 0}


def timeline(rule: dict[str, Any], deb: int) -> dict[str, Any]:
    """24.5: 기대 동작(보드 측정값 아님). 누름 인정 시점부터 센 시간 기준을 함께 적는다."""
    hold = rule.get("hold_ms") or 0
    on = rule.get("on_ms") if isinstance(rule.get("on_ms"), int) else None
    out: dict[str, Any] = {"rule": rule["id"], "press": 0, "recognized": deb, "basis": f"흔들림 인정 {deb} ms 뒤부터 누름 시간을 셉니다. "
                           "누른 순간부터 정확히 센 시간과 다를 수 있습니다.", "expected": True}
    if rule.get("action") == "pulse" and on is not None and rule.get("after"):
        edges, _, _ = expected_edges({**rule, "on_ms": on}, deb, 0, hold + on + deb + 500)
        out["edges"] = [{"t": t, "level": lv} for t, lv in edges[:6]]
    return out


# ================================================================ 검증 템플릿
def template_body(chain: dict[str, Any], board: dict[str, Any], spec: dict[str, Any], plans: list[dict[str, Any]]) -> dict[str, Any]:
    """구조만 가져온다: 핀 배치 · 조건표 · 측정 설계의 기준. 판본 · HEX · 승인 · 시료 · 결과는 넣지 않는다."""
    return {"mcu_part": board["mcu_part"], "modules": MODULES, "debounce_ms": spec["debounce_ms"],
            "bindings": [{k: b.get(k) for k in PIN_KEYS if b.get(k) not in (None, "")} for b in board["bindings"]
                         if any(b["signal_id"] in (r["input"], r["output"]) for r in spec["rules"])],
            "spec": {"debounce_ms": spec["debounce_ms"], "rules": [{k: v for k, v in r.items()} for r in spec["rules"]]},
            "tests": [{k: p["body"].get(k) for k in PLAN_KEYS if p["body"].get(k) not in (None, "")} for p in plans]}


class TemplateStore:
    def __init__(self, db_path: Path):
        self._db = db_path
        with closing(connect(db_path)) as conn, conn:
            conn.execute(DDL)

    @staticmethod
    def _out(r: tuple[Any, ...]) -> dict[str, Any]:
        keys = ("id", "name", "mcu_part", "body_json", "source_json", "print", "made_by", "made_at")
        d = dict(zip(keys, r))
        return {**{k: d[k] for k in keys if not k.endswith("_json")}, "body": json.loads(d["body_json"]), "source": json.loads(d["source_json"])}

    def all(self) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            rows = conn.execute("SELECT id, name, mcu_part, body_json, source_json, print, made_by, made_at FROM fw_bench_templates "
                                "ORDER BY made_at DESC").fetchall()
        return [self._out(r) for r in rows]

    def get(self, tid: str) -> Optional[dict[str, Any]]:
        return next((t for t in self.all() if t["id"] == tid), None)

    @retry_locked
    def save(self, name: str, body: dict[str, Any], source: dict[str, Any], who: str) -> tuple[dict[str, Any], bool]:
        pr = hashlib.sha256(_canon(body).encode()).hexdigest()[:24]
        with closing(connect(self._db)) as conn, conn:
            old = conn.execute("SELECT id FROM fw_bench_templates WHERE print=?", (pr,)).fetchone()
            if old:
                return self.get(old[0]) or {}, False
            tid = "fwt_" + uuid.uuid4().hex[:12]
            conn.execute("INSERT INTO fw_bench_templates VALUES (?,?,?,?,?,?,?,?)",
                         (tid, name[:80], body["mcu_part"], _canon(body), _canon(source), pr, who, _now()))
        return self.get(tid) or {}, True


def apply_steps(body: dict[str, Any]) -> list[str]:
    """적용한 뒤 사람이 할 일. 템플릿이 대신하지 않는 것들이다."""
    return ["새 보드의 회로도와 핀을 하나씩 대조하고 극성을 확인", "보드 기록 화면에서 기판 판본 · 보존 영역 등록",
            "제조사 시작 파일이 든 보드 묶음을 올림", "펌웨어 만들기로 필수 시험 · HEX 검사를 다시 거침",
            f"측정 설계 {len(body.get('tests') or [])}건의 기준을 새 보드판으로 검토하고 승인", "기록 · 실물 동작 · 시료 측정은 새로 기록"]


def fresh_bindings(body: dict[str, Any]) -> list[dict[str, Any]]:
    """템플릿의 핀은 새 보드에서 「대조 전」이다. 같은 형번이라도 기판이 다르면 연결이 다를 수 있다."""
    return [{**{k: b.get(k) for k in PIN_KEYS}, "voltage_v": b.get("voltage_v"), "pull": b.get("pull") or "none",
             "resource": b.get("resource") or "", "epistemic_state": "unverified"} for b in body.get("bindings") or []]


def applicable(body: dict[str, Any], mcu_part: str) -> list[str]:
    """적용 조건(19.3 결정 보고: 재사용 전에 조건을 먼저 보인다). 빈 목록이면 그대로 적용할 수 있다."""
    why = []
    if mcu_part and mcu_part != body.get("mcu_part"):
        why.append(f"템플릿은 {body.get('mcu_part')} 용입니다. 이 보드는 {mcu_part} 입니다.")
    if (body.get("modules") or {}) != MODULES:
        why.append("템플릿을 만든 뒤 기본 모듈 판이 바뀌었습니다. 필수 시험 결과가 달라질 수 있습니다.")
    return why


def plan_for(test: dict[str, Any], board: str) -> dict[str, Any]:
    return {**{k: v for k, v in test.items() if k in PLAN_KEYS}, "board": board, "board_rev": "", "hex_sha256": ""}


def summary(body: dict[str, Any]) -> dict[str, Any]:
    rules = (body.get("spec") or {}).get("rules") or []
    return {"rules": [f"{r['id']} {r['input']} → {r['output']} · {ACTIONS.get(r['action'], r['action'])}" for r in rules],
            "pins": [f"{b['signal_id']} {b.get('pin', '')}" for b in body.get("bindings") or []],
            "tests": [f"{t.get('test_no')} {t.get('title')}" for t in body.get("tests") or []]}


def tests_of(plans: Iterable[dict[str, Any]], passed_tests: Iterable[str]) -> list[dict[str, Any]]:
    """사슬의 합격 근거가 된 시험 번호의 승인된 설계(시험 번호마다 가장 최신 승인판)."""
    want, seen, out = set(passed_tests), set(), []
    for p in sorted(plans, key=lambda p: (p["test_no"], -p["seq"])):
        if p["test_no"] in want and p["status"] == "approved" and p["test_no"] not in seen:
            seen.add(p["test_no"])
            out.append(p)
    return out
