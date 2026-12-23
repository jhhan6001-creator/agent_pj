"""Core PR 3: GD32F310 핀 · 주변장치 CSP 검사 + REQ-07 순수 C99 상태기계 + GCC 호스트 전수 BMC(CEGAR).

- 핀 CSP(F01): 선택한 패키지에 없는 핀, 같은 핀 중복 사용, 같은 번호 핀의 EXTI 라인 공유, 자원(타이머 채널 · ADC) 중복,
  5V 신호의 비-5VT 핀 연결을 차단한다. AF 매핑표는 아직 카탈로그에 없으므로 '미확인'으로만 표시한다(통과로 간주하지 않음).
- 상태기계: User/safety_interlock.c 를 MCU 헤더 의존성이 없는 순수 C99 로 생성한다. CHG_STAT 은 구동 허용 판정에 쓰지 않는다.
- BMC: 호스트 GCC 로 Tests/bmc_req07.c 를 컴파일 · 실행해 모든 상태 × 입력 비트마스크 × 디바운스 값(1..8) 조합을 BFS 로 전수 탐색한다.
  위반 시 최단 반례 트레이스만 돌려주고, CEGAR 루프는 최대 2회(2-Strike)까지 수정안을 받는다.
- 검증 상태는 5단계로 분리한다: source_ready · pin_csp_ok · host_bmc_passed · target_link_hex_ok · bench_verified(기본 false).
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Optional

CATALOG_DIR = Path(__file__).with_name("mcu_catalog")
REQ07_PIN_KEYS = ("SIG-CHG-PRESENT.pin", "SIG-CHG-PRESENT.asserted_level", "mcu_part")
DEBOUNCE_RANGE = tuple(range(1, 9))
MAX_STRIKES = 2


def load_catalog(family: str = "gd32f310") -> dict:
    return json.loads((CATALOG_DIR / f"{family.lower()}.json").read_text(encoding="utf-8"))


def part_info(part: str, catalog: dict | None = None) -> Optional[dict]:
    cat = catalog or load_catalog()
    info = (cat.get("parts") or {}).get((part or "").upper())
    if not info:
        return None
    pkg = (cat.get("packages") or {}).get(info["package"]) or {}
    return {**info, "part": part.upper(), "pins": pkg.get("pins")}


def package_pin_table(part: str, catalog: dict | None = None) -> dict:
    """선택한 형번의 패키지 핀만 돌려준다(다른 패키지 핀표를 상위에 노출하지 않음, F01)."""
    info = part_info(part, catalog)
    if not info:
        return {"status": "unknown", "part": part, "pins": [], "reason": "카탈로그에 없는 형번"}
    if not info["pins"]:
        return {"status": "unknown", "part": info["part"], "package": info["package"], "pins": [],
                "reason": "이 패키지의 핀 목록이 카탈로그에 없습니다(데이터시트 대조 필요)."}
    return {"status": "reference", "part": info["part"], "package": info["package"], "pins": list(info["pins"])}


_PIN_RE = re.compile(r"^P([A-F])(\d{1,2})$")


def _pin_number(pin: str) -> Optional[int]:
    m = _PIN_RE.match((pin or "").upper())
    return int(m.group(2)) if m else None


def pin_csp(bindings: list[dict], part: str, catalog: dict | None = None) -> dict:
    """핀 바인딩 제약 검사. bindings: {signal_id, pin, function(gpio_in|gpio_out|exti|timer_ch|adc|uart),
    resource?, voltage_v?, epistemic_state?}. 위반이 있으면 ok=False, 판단 근거가 없으면 unknown 에 남긴다."""
    t0 = time.perf_counter()
    cat = catalog or load_catalog()
    violations: list[dict] = []
    warnings: list[dict] = []
    unknown: list[dict] = []
    info = part_info(part, cat)
    if not info:
        unknown.append({"code": "PART_UNKNOWN", "detail": f"카탈로그에 없는 형번: {part}"})
    pins_in_pkg = set(info["pins"] or []) if info else set()
    if info and not info["pins"]:
        unknown.append({"code": "PACKAGE_PINS_UNKNOWN", "detail": f"{info['package']} 핀 목록 미수록"})
    not5v = set(cat.get("not_5v_tolerant") or [])
    seen_pin: dict[str, str] = {}
    exti_line: dict[int, str] = {}
    resources: dict[str, str] = {}
    for b in bindings:
        sig, pin, fn = b.get("signal_id", "?"), (b.get("pin") or "").upper(), b.get("function", "gpio_in")
        if b.get("epistemic_state", "unknown") != "verified" or not pin:
            unknown.append({"code": "PIN_UNCONFIRMED", "signal_id": sig, "detail": "핀 또는 극성이 확인되지 않았습니다."})
            if not pin:
                continue
        num = _pin_number(pin)
        if num is None:
            violations.append({"code": "PIN_NAME_INVALID", "signal_id": sig, "pin": pin})
            continue
        if info and info["pins"] and pin not in pins_in_pkg:
            violations.append({"code": "PIN_NOT_IN_PACKAGE", "signal_id": sig, "pin": pin,
                               "detail": f"{info['part']}({info['package']})에 없는 핀"})
        if pin in seen_pin:
            violations.append({"code": "PIN_DOUBLE_USE", "signal_id": sig, "pin": pin, "other": seen_pin[pin]})
        seen_pin.setdefault(pin, sig)
        if fn == "exti":
            if num in exti_line and exti_line[num] != sig:
                violations.append({"code": "EXTI_LINE_CONFLICT", "signal_id": sig, "pin": pin, "line": num,
                                   "other": exti_line[num],
                                   "detail": f"EXTI{num} 은 핀 번호 {num} 인 모든 포트가 공유합니다."})
            exti_line.setdefault(num, sig)
        res = (b.get("resource") or "").upper()
        if res:
            if res in resources:
                violations.append({"code": "RESOURCE_DOUBLE_USE", "signal_id": sig, "resource": res,
                                   "other": resources[res]})
            resources.setdefault(res, sig)
            warnings.append({"code": "AF_MAP_UNVERIFIED", "signal_id": sig, "resource": res,
                             "detail": "AF · 채널 매핑표가 카탈로그에 없어 미확인입니다."})
        v = b.get("voltage_v")
        if isinstance(v, (int, float)) and v > 3.6 and pin in not5v:
            violations.append({"code": "FIVE_V_NOT_TOLERANT", "signal_id": sig, "pin": pin, "voltage_v": v})
        if pin in (cat.get("swd_pins") or {}):
            warnings.append({"code": "SWD_PIN_USED", "signal_id": sig, "pin": pin,
                             "detail": f"{cat['swd_pins'][pin]} 겸용 핀. 디버그 연결을 잃을 수 있습니다."})
    elapsed_ms = (time.perf_counter() - t0) * 1000
    ok = not violations and not unknown
    return {"ok": ok, "status": "violation" if violations else ("unknown" if unknown else "ok"),
            "violations": violations, "warnings": warnings, "unknown": unknown,
            "part": info["part"] if info else part, "package": info["package"] if info else None,
            "elapsed_ms": round(elapsed_ms, 3)}


def req07_pins_verified(pin_states: dict[str, str]) -> tuple[bool, list[str]]:
    missing = [k for k in REQ07_PIN_KEYS if (pin_states or {}).get(k) != "verified"]
    return not missing, missing


# ---------------------------------------------------------------------- 상태기계 코드 생성
SI_HEADER = """\
/* RD-AX 생성: REQ-07 외부 충전 전원 연결 시 출력 차단 — 순수 C99 상태기계 (MCU 헤더 의존 없음) */
#ifndef SAFETY_INTERLOCK_H
#define SAFETY_INTERLOCK_H
#include <stdint.h>

typedef enum { SI_IDLE = 0, SI_RUNNING = 1, SI_BLOCKED_CHG = 2, SI_FAULT = 3 } si_mode_t;

typedef struct {
    uint8_t chg_present_raw;   /* SIG-CHG-PRESENT: 외부 전원 존재(디바운스 전) */
    uint8_t chg_stat_charging; /* CHG_STAT: 충전 IC 의 충전 진행 표시 — 구동 허용 판정에 쓰지 않음 */
    uint8_t sensor_fault;
    uint8_t start_req;
    uint8_t stop_req;
} si_inputs_t;

typedef struct {
    uint8_t mode;
    uint8_t chg_cnt;
    uint8_t chg_confirmed;
    uint8_t need_restart;
    uint8_t drive;            /* drive_enable_cmd */
    uint8_t debounce;         /* 디바운스 틱 수(1..8) */
} si_state_t;

void si_init(si_state_t *s, uint8_t debounce_ticks);
void si_step(si_state_t *s, const si_inputs_t *in);
#endif
"""

SI_SOURCE = """\
/* RD-AX 생성: REQ-07 상태기계. auto_resume_policy={policy} — 'auto' 가 확인되기 전에는 케이블 해제 뒤 재시작 요청이 있어야 재구동한다. */
#include "safety_interlock.h"

#define SI_AUTO_RESUME {auto_resume}

void si_init(si_state_t *s, uint8_t debounce_ticks)
{{
    s->mode = SI_IDLE;
    s->chg_cnt = 0u;
    s->chg_confirmed = 0u;
    s->need_restart = 0u;
    s->drive = 0u;
    s->debounce = (debounce_ticks == 0u) ? 1u : debounce_ticks;
}}

void si_step(si_state_t *s, const si_inputs_t *in)
{{
    uint8_t was_running = (uint8_t)(s->mode == SI_RUNNING);
    /* SIG-CHG-PRESENT 히스테리시스 디바운스 */
    if (in->chg_present_raw) {{
        if (s->chg_cnt < s->debounce) {{ s->chg_cnt++; }}
    }} else if (s->chg_cnt > 0u) {{
        s->chg_cnt--;
    }}
    if (s->chg_cnt >= s->debounce) {{
        s->chg_confirmed = 1u;
    }} else if (s->chg_cnt == 0u) {{
        s->chg_confirmed = 0u;
    }}
    /* CHG_STAT 은 표시용이며 판정에 쓰지 않는다 */
    if (in->sensor_fault) {{
        s->mode = SI_FAULT;
        s->need_restart = 1u;
    }} else if (s->chg_confirmed) {{
        /* 차단 진입 시점에만 재시작 필요 여부를 정한다(차단이 여러 주기 이어져도 자동 재개 정책을 유지) */
        if (s->mode != SI_BLOCKED_CHG && (!SI_AUTO_RESUME || !was_running)) {{ s->need_restart = 1u; }}
        s->mode = SI_BLOCKED_CHG;
    }} else if (s->mode == SI_BLOCKED_CHG || s->mode == SI_FAULT) {{
        s->mode = (SI_AUTO_RESUME && !s->need_restart) ? SI_RUNNING : SI_IDLE;
    }}
    if (s->mode == SI_IDLE && in->start_req && !s->chg_confirmed && !in->sensor_fault) {{
        s->mode = SI_RUNNING;
        s->need_restart = 0u;
    }}
    if (s->mode == SI_RUNNING && in->stop_req) {{
        s->mode = SI_IDLE;
    }}
    s->drive = (uint8_t)((s->mode == SI_RUNNING) && !s->chg_confirmed && !in->sensor_fault);
}}
"""

BMC_HARNESS = r"""
/* RD-AX 생성: REQ-07 호스트 전수 모델 체커(BFS). 모든 상태 × 입력 비트마스크(5비트) × 디바운스 1..8 */
#include <stdio.h>
#include <string.h>
#include "safety_interlock.h"

#define NIN 32
#define MAXS 4096
#define MAX_DEPTH 64
#define CHECK_MANUAL_RESUME %(manual)d

static unsigned key(const si_state_t *s) {
    return (unsigned)s->mode | ((unsigned)s->chg_cnt << 2) | ((unsigned)s->chg_confirmed << 6)
         | ((unsigned)s->need_restart << 7) | ((unsigned)s->drive << 8);
}
static si_inputs_t dec(int m) {
    si_inputs_t in;
    in.chg_present_raw = (uint8_t)(m & 1); in.chg_stat_charging = (uint8_t)((m >> 1) & 1);
    in.sensor_fault = (uint8_t)((m >> 2) & 1); in.start_req = (uint8_t)((m >> 3) & 1);
    in.stop_req = (uint8_t)((m >> 4) & 1);
    return in;
}
static si_state_t states[MAXS];
static int parent[MAXS], via[MAXS];
static int seen[1 << 10];

static void trace(int idx, int last_in, const char *prop, int deb) {
    int path[MAX_DEPTH + 2], n = 0, i;
    int cur = idx;
    while (cur >= 0 && n < MAX_DEPTH) { path[n++] = cur; cur = parent[cur]; }
    printf("{\"result\":\"violation\",\"property\":\"%%s\",\"debounce\":%%d,\"trace\":[", prop, deb);
    for (i = n - 1; i >= 0; i--) {
        si_state_t *s = &states[path[i]];
        printf("{\"step\":%%d,\"in\":%%d,\"mode\":%%d,\"chg_confirmed\":%%d,\"drive\":%%d}%%s",
               n - 1 - i, via[path[i]], s->mode, s->chg_confirmed, s->drive, i > 0 ? "," : "");
    }
    printf("],\"violating_input\":%%d}\n", last_in);
}

int main(void) {
    int deb, total = 0, trans = 0, drive_seen = 0;
    for (deb = 1; deb <= 8; deb++) {
        int head = 0, tail = 0, m;
        memset(seen, 0, sizeof(seen));
        si_init(&states[0], (uint8_t)deb);
        parent[0] = -1; via[0] = -1; seen[key(&states[0])] = 1; tail = 1;
        while (head < tail) {
            si_state_t cur = states[head];
            for (m = 0; m < NIN; m++) {
                si_inputs_t in = dec(m);
                si_state_t nx = cur;
                si_step(&nx, &in);
                trans++;
                if (nx.drive) drive_seen = 1;
                if (nx.chg_confirmed && nx.drive) { states[tail] = nx; parent[tail] = head; via[tail] = m; trace(tail, m, "P1_chg_present_blocks_drive", deb); return 1; }
                {   /* P2 비간섭: CHG_STAT 비트만 뒤집어도 다음 상태 · 구동 판정이 같아야 한다(한 걸음 동일 → 모든 경로 동일) */
                    si_inputs_t alt = dec(m ^ 2);
                    si_state_t ny = cur;
                    si_step(&ny, &alt);
                    if (key(&ny) != key(&nx) || ny.drive != nx.drive) { states[tail] = nx; parent[tail] = head; via[tail] = m; trace(tail, m, "P2_chg_stat_independent", deb); return 1; }
                }
                if (in.sensor_fault && nx.drive) { states[tail] = nx; parent[tail] = head; via[tail] = m; trace(tail, m, "P3_sensor_fault_blocks_drive", deb); return 1; }
                if (CHECK_MANUAL_RESUME && !cur.drive && nx.drive && !in.start_req) { states[tail] = nx; parent[tail] = head; via[tail] = m; trace(tail, m, "P4_no_auto_resume", deb); return 1; }
                if (!seen[key(&nx)]) {
                    if (tail >= MAXS - 1) { printf("{\"result\":\"state_overflow\"}\n"); return 2; }
                    seen[key(&nx)] = 1; states[tail] = nx; parent[tail] = head; via[tail] = m; tail++;
                }
            }
            head++;
        }
        total += tail;
    }
    printf("{\"result\":\"pass\",\"states\":%%d,\"transitions\":%%d,\"debounce_checked\":[1,2,3,4,5,6,7,8],\"drive_reachable\":%%s}\n",
           total, trans, drive_seen ? "true" : "false");
    return drive_seen ? 0 : 3;
}
"""


def generate_safety_interlock(auto_resume_policy: str = "unknown") -> dict[str, str]:
    policy = auto_resume_policy if auto_resume_policy in ("auto", "manual") else "unknown"
    return {"User/safety_interlock.h": SI_HEADER,
            "User/safety_interlock.c": SI_SOURCE.format(policy=policy, auto_resume=1 if policy == "auto" else 0)}


def generate_bmc_harness(auto_resume_policy: str = "unknown") -> str:
    manual = 0 if auto_resume_policy == "auto" else 1
    return BMC_HARNESS % {"manual": manual}


def generate_board_c(bindings: list[dict], pin_states: dict[str, str]) -> str:
    """핀 미확정이면 타깃 빌드를 #error 로 막는 가드를 넣는다. 레지스터 주소는 생성하지 않는다(벤더 라이브러리 몫)."""
    ok, missing = req07_pins_verified(pin_states)
    lines = ["/* RD-AX 생성: 보드 핀 바인딩. 레지스터 접근은 GD32F3x0 표준 라이브러리 연결 후 구현한다. */",
             '#include "safety_interlock.h"', ""]
    if ok:
        lines.append("#define RDAX_PIN_CONFIRMED_REQ07 1")
    else:
        lines += ["#if !defined(RDAX_HOST_SIM) && !defined(RDAX_PIN_CONFIRMED_REQ07)",
                  f'#error "REQ-07 핀 미확정({", ".join(missing)}): 확인 전 타깃 빌드 금지"', "#endif"]
    for b in bindings:
        pin = b.get("pin") or "?"
        lines.append(f"/* {b.get('signal_id', '?')}: {pin} · {b.get('function', 'gpio_in')} · "
                     f"active={b.get('asserted_level', 'unknown')} · {b.get('epistemic_state', 'unknown')} */")
    lines += ["", "volatile si_inputs_t board_inputs;  /* 입력 샘플(벤더 HAL 연결 전에는 외부에서 채운다) */",
              "volatile uint8_t board_drive_enable;", "",
              "void board_apply(const si_state_t *s) { board_drive_enable = s->drive; }", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------------- BMC 실행
def run_bmc(si_source: str, *, gcc: Optional[str], auto_resume_policy: str = "unknown",
            workdir: Path | None = None, timeout_s: float = 30.0, sanitize: bool = True, trap: bool = False) -> dict:
    """호스트 GCC 로 BMC 를 컴파일 · 실행한다. gcc 가 없으면 tool_required."""
    if not gcc:
        return {"status": "tool_required", "missing_tool_id": "mingw_gcc"}
    own = workdir is None
    base = Path(workdir or tempfile.mkdtemp(prefix="rdax_bmc_"))
    (base / "Tests").mkdir(parents=True, exist_ok=True)
    (base / "User").mkdir(parents=True, exist_ok=True)
    (base / "User" / "safety_interlock.h").write_text(SI_HEADER, encoding="utf-8")
    (base / "User" / "safety_interlock.c").write_text(si_source, encoding="utf-8")
    (base / "Tests" / "bmc_req07.c").write_text(generate_bmc_harness(auto_resume_policy), encoding="utf-8")
    exe = base / "Tests" / ("bmc_req07.exe" if Path(gcc).suffix.lower() == ".exe" else "bmc_req07")
    flags = ["-std=c99", "-Wall", "-Wextra", "-Werror", "-O1", "-DRDAX_HOST_SIM"]
    if sanitize:
        flags += ["-fsanitize=undefined", "-fno-sanitize-recover=undefined"]
        if trap:  # Windows 용 GCC 에는 libubsan 이 없다. 위반 시 즉시 중단하는 방식은 라이브러리 없이 같은 검사를 한다.
            flags.append("-fsanitize-trap=undefined")
    cmd = [gcc, *flags, "-I", str(base / "User"), str(base / "Tests" / "bmc_req07.c"),
           str(base / "User" / "safety_interlock.c"), "-o", str(exe)]
    t0 = time.perf_counter()
    comp = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
    if comp.returncode != 0 and sanitize and not trap and "ubsan" in (comp.stderr or ""):
        return run_bmc(si_source, gcc=gcc, auto_resume_policy=auto_resume_policy, workdir=base,
                       timeout_s=timeout_s, trap=True)
    if comp.returncode != 0 and sanitize and "sanitize" in (comp.stderr or ""):
        return run_bmc(si_source, gcc=gcc, auto_resume_policy=auto_resume_policy, workdir=base,
                       timeout_s=timeout_s, sanitize=False)
    if comp.returncode != 0:
        return {"status": "compile_error", "stderr": (comp.stderr or "")[-2000:], "workdir": str(base)}
    t1 = time.perf_counter()
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=timeout_s)
    run_ms = (time.perf_counter() - t1) * 1000
    line = (run.stdout or "").strip().splitlines()[-1:] or [""]
    try:
        data = json.loads(line[0])
    except ValueError:
        return {"status": "run_error", "stdout": (run.stdout or "")[-2000:], "stderr": (run.stderr or "")[-2000:]}
    result = data.get("result")
    status = {"pass": "passed", "violation": "violated"}.get(result, "inconclusive")
    if result == "pass" and not data.get("drive_reachable"):
        status = "inconclusive"
    out = {"status": status, "run_ms": round(run_ms, 2), "compile_ms": round((t1 - t0) * 1000, 1),
           "sanitizer": sanitize, **{k: v for k, v in data.items() if k != "result"}}
    if not own:
        out["workdir"] = str(base)
    return out


def cegar(si_source: str, *, gcc: Optional[str], propose_fix: Callable[[dict, str], Optional[str]],
          auto_resume_policy: str = "unknown", max_strikes: int = MAX_STRIKES) -> dict:
    """BMC 위반 시 최단 반례만 수정 제안자(Codex fw_implement)에게 넘긴다. 최대 2회 실패하면 사람 검토로 넘긴다."""
    history = []
    source = si_source
    for attempt in range(max_strikes + 1):
        res = run_bmc(source, gcc=gcc, auto_resume_policy=auto_resume_policy)
        history.append({"attempt": attempt, "status": res["status"], "property": res.get("property")})
        if res["status"] != "violated":
            return {"status": res["status"], "attempts": attempt, "history": history, "source": source, "bmc": res}
        if attempt >= max_strikes:
            break
        feedback = {"property": res.get("property"), "debounce": res.get("debounce"), "trace": res.get("trace")}
        fixed = propose_fix(feedback, source)
        if not fixed:
            return {"status": "needs_human", "attempts": attempt + 1, "history": history, "source": source, "bmc": res}
        source = fixed
    return {"status": "needs_human", "attempts": max_strikes, "history": history, "source": source, "bmc": res}


def verification_badges(*, source_ready: bool, csp: dict | None, bmc: dict | None,
                        link: dict | None, bench_verified: bool = False) -> dict:
    """5단계 독립 검증 상태. 앞 단계가 통과해도 뒤 단계를 대신하지 않는다."""
    link_state = "not_run"
    if link and link.get("status") == "built":
        link_state = link.get("toolchain", "not_run")
    return {
        "source_ready": bool(source_ready),
        "pin_csp_ok": bool(csp and csp.get("ok")),
        "host_bmc_passed": bool(bmc and bmc.get("status") == "passed"),
        "target_link_hex_ok": link_state,
        "bench_verified": False,  # 실측 등록 기능 전까지 항상 false (인자는 기록만)
    }
