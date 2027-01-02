// Platform 4.30.0 · 회로 · 부품 추천 · 펌웨어 빌드 · 설계함 탭이 함께 쓰는 낱말과 셈 (순수 함수, ADR 050)
//  서버의 검사 이름과 상태 코드를 사람의 말로 한곳에서 바꾼다. 괜찮은 것에는 표시를 붙이지 않고, 색은 막힌 것 ■ 과 확인할 것 ▲ 에만 쓴다.
//  기준이 있는 값은 「기준의 몇 배」로 바꿔 한 선에 맞춘다(과제 목표 lib/goals.ts 와 같은 읽는 법).
import type { DesignItem, DesignPrim, DesignSource, DesignStatus, FwBinding, FwBoard, FwRun, FwStep, PartPick, PartRole } from "../api/client";
import type { MarkShape } from "../components/Glyphs";
import type { WordTone } from "../components/ui";

export interface State { tone: WordTone; shape?: MarkShape; text: string }
const plain = (text: string): State => ({ tone: "neutral", text });
const stop = (text: string): State => ({ tone: "danger", shape: "stop", text });
const care = (text: string): State => ({ tone: "warn", shape: "warn", text });
const rest = (text: string): State => ({ tone: "muted", shape: "idle", text });
const live = (text: string): State => ({ tone: "run", shape: "run", text });
/** 상태를 만드는 다섯 가지 말투. AI 실행 기록(lib/runView.ts)도 같은 뜻으로 쓴다 */
export const say = { plain, stop, care, rest, live };

// ── 회로 ────────────────────────────────────────────────────────────────────
export interface CircuitFinding { code?: string; severity: string; target: string; detail: string }
export interface CircuitCheck { verifier: string; status: string; reason?: string; findings: CircuitFinding[] }

const CHECK_NAME: Record<string, string> = {
  "ecad.erc": "전기 규칙", "ecad.complete": "부품 · 핀 · 연결", "ecad.kicad_erc": "KiCad 검사", "spice.meas": "시뮬레이션 기준",
  "ecad.rules": "설계 규칙", "parts.exists": "부품 실존 · 공급", "ecad.graph": "설계 관계 기록",
};
export const checkName = (v: string) => CHECK_NAME[v] ?? v;
/** 검사 하나 · 측정 하나의 결과 */
export function checkState(status: string): State {
  switch (status.toLowerCase()) {
    case "pass": return plain("통과");
    case "fail": return stop("실패");
    case "skipped": return rest("미실행");
    default: return care("미판정");
  }
}
const CHECK_ORDER = ["fail", "indeterminate", "skipped", "pass"];
/** 급한 것부터: 실패 → 미판정 → 미실행 → 통과 */
export const sortChecks = <T extends { status: string }>(list: T[]): T[] => {
  const rank = (s: string) => { const i = CHECK_ORDER.indexOf(s.toLowerCase()); return i < 0 ? 1 : i; };
  return [...list].sort((a, b) => rank(a.status) - rank(b.status));
};
/** 지적 하나의 무게. 화면에는 모양과 색으로, 낭독기와 말풍선에는 글자로 */
export const SEVERITY: Record<string, State> = { blocker: stop("먼저 고칠 것"), major: care("고칠 것"), minor: rest("가벼운 지적"), info: rest("참고") };
const SEV_ORDER = Object.keys(SEVERITY);
export const sortFindings = (list: CircuitFinding[]): CircuitFinding[] =>
  [...list].sort((a, b) => (SEV_ORDER.indexOf(a.severity) + 1 || 9) - (SEV_ORDER.indexOf(b.severity) + 1 || 9));
const TARGET_NAME: Record<string, string> = { board: "보드 전체", ir: "설계 자료", cutoff: "차단 경로" };
export const targetName = (t: string) => TARGET_NAME[t] ?? simName(t);

// 시뮬레이션 이름은 SPICE 가 읽을 수 있게 영문으로만 붙는다(startup · open_led · i_led_avg). 아는 낱말이면 우리말로 읽는다
const SIM_AT: Record<string, string> = { in: "입력", out: "출력", led: "LED", load: "부하", bat: "배터리", battery: "배터리", sw: "스위치", fb: "되먹임", gate: "게이트", coil: "코일", line: "입력" };
const SIM_WHAT: Record<string, string> = { v: "전압", i: "전류", p: "전력", t: "시간", f: "주파수", eff: "효율", efficiency: "효율", temp: "온도", ripple: "리플" };
const SIM_HOW: Record<string, string> = {
  avg: "평균", mean: "평균", max: "최대", peak: "최대", min: "최소", pp: "변동폭", rms: "실효값",
  startup: "기동", start: "기동", steady: "정상 상태", nominal: "정상 동작", normal: "정상 동작", open: "개방", short: "단락", step: "급변", overload: "과부하", charge: "충전", discharge: "방전", shutdown: "정지",
};
/** 어디의 · 무엇이 · 어떻게 순서로 다시 놓는다. 모르는 낱말이 하나라도 있으면 적힌 그대로 둔다 */
export function simName(id: string): string {
  const at: string[] = [], what: string[] = [], how: string[] = [];
  for (const w of id.toLowerCase().split(/[_\s-]+/).filter(Boolean)) {
    const glued = /^([vip])(in|out|led|bat|sw|fb|load)$/.exec(w); // vout · iled 처럼 붙여 쓴 것
    if (glued) { at.push(SIM_AT[glued[2]]); what.push(SIM_WHAT[glued[1]]); }
    else if (SIM_AT[w]) at.push(SIM_AT[w]);
    else if (SIM_WHAT[w]) what.push(SIM_WHAT[w]);
    else if (SIM_HOW[w]) how.push(SIM_HOW[w]);
    else if (/^[a-z]{1,2}\d+$/.test(w)) at.push(w.toUpperCase()); // 부품 번호
    else return id;
  }
  return [...at, ...what, ...how].join(" ") || id;
}
/** 부품 번호만 가리키는 지적이면 부품표의 그 줄로 이어 준다(U3.4 처럼 핀까지 적힌 것도 부품 U3 의 일이다) */
export const targetPart = (t: string, refs: Set<string>): string | null => (refs.has(t) ? t : refs.has(t.split(".")[0]) ? t.split(".")[0] : null);

const UNIT_MARK: Record<string, string> = { uh: "µH", nh: "nH", mh: "mH", uf: "µF", nf: "nF", pf: "pF", ohm: "Ω", kohm: "kΩ", mohm: "mΩ", megohm: "MΩ" };
/** 부품 값: 자료에 적힌 uH · ohm 을 기호로 바꾼다. 이름만 적힌 값(「SS34」)은 그대로 둔다 */
export const partValue = (value: string, unit: string) => [value, UNIT_MARK[unit.toLowerCase()] ?? unit].filter(Boolean).join("\u00a0");

export function supplyState(r: { lifecycle?: string; exists?: boolean }): State {
  const life = (r.lifecycle ?? "").trim().toLowerCase();
  if (["obsolete", "discontinued", "eol", "단종"].includes(life)) return stop("단종");
  if (["nrnd", "not recommended for new designs"].includes(life)) return care("새 설계에 권하지 않음");
  if (!r.exists || !life || life === "unknown") return care("미확인");
  return plain(["active", "활성"].includes(life) ? "공급 중" : r.lifecycle!);
}
/** 재고처럼 숫자로 온 값은 천 단위를 끊는다. 비어 있으면 빈 글자(화면이 「미확인」을 붙인다) */
export function countText(v?: number | string | null): string {
  if (v === null || v === undefined || v === "") return "";
  const n = Number(String(v).replace(/,/g, ""));
  return Number.isFinite(n) ? n.toLocaleString("ko-KR") : String(v);
}

// ── 설계함: PCB 와 하우징 ────────────────────────────────────────────────────
export const fitState = (s: DesignStatus | "" | undefined): State =>
  s === "pass" ? plain("적합") : s === "fail" ? stop("부적합") : s === "undetermined" ? care("미판정") : s === "na" ? { tone: "muted", text: "해당 없음" } : rest("검사 전");

/** 검사한 한 곳. 기준이 없어서 판정하지 못한 것은 그 자리의 잘못이 아니므로 색을 붙이지 않는다 */
export const spotState = (it: DesignItem): State => (it.value_mm !== undefined && (it.limit_mm === null || it.limit_mm === undefined) ? { tone: "muted", text: "기준 없음" } : fitState(it.status));
export const isCheck = (it: DesignItem) => it.kind === "hole" || isGap(it);
/** 넓을수록 좋은 값: 외곽 간격 · 개구 여유 · 금지 구역까지의 간격(4.74.0 FIT-01). 공차를 뺀 값으로 판정한다 */
export const isGap = (it: Pick<DesignItem, "kind">) => it.kind === "outline" || it.kind === "opening" || it.kind === "keepout";
/** 판본을 바꿔도 같은 자리를 이어서 보게 하는 이름. 번호는 앞에 붙는 지적 수에 따라 밀린다 */
export const spotKey = (it: DesignItem) => (isCheck(it) ? pointName(it.title) : it.id);

export const mmText = (v: number) => `${Number(v.toFixed(3))}\u00a0mm`; // 문장 안에서도 수와 단위는 떨어지지 않는다
/** 기준을 벗어난 정도. 1이 기준선이고 넘으면 벗어난 것이다. 간격은 넓을수록 좋으므로 뒤집어 견준다(기준 ÷ 공차 끝의 간격) */
export function fitRatio(it: Pick<DesignItem, "kind" | "value_mm" | "worst_mm" | "limit_mm">): number | null {
  if (it.limit_mm === null || it.limit_mm === undefined || it.value_mm === undefined) return null;
  if (isGap(it)) { const real = it.worst_mm ?? it.value_mm; return real > 0 ? it.limit_mm / real : Infinity; }
  return it.limit_mm > 0 ? it.value_mm / it.limit_mm : it.value_mm > 0 ? Infinity : 0;
}
/** 줄에 적는 값과 기준. 간격은 공차를 뺀 값을 적는다: 판정이 그 값으로 이뤄진다 */
export function fitText(it: DesignItem): { value: string; rule: string } | null {
  if (it.value_mm === undefined) return null;
  const has = it.limit_mm !== null && it.limit_mm !== undefined;
  if (isGap(it)) return { value: mmText(it.worst_mm ?? it.value_mm), rule: has ? `${mmText(it.limit_mm!)} 이상` : "" };
  return { value: mmText(it.value_mm), rule: has ? `${mmText(it.limit_mm!)} 이하` : "" };
}
/** 짧은 이름과 지름: 「PCB 홀 4 (Ø3.20)」 → 「홀 4」 · 「Ø3.2」 */
export const pointName = (title: string) => title.replace(/^PCB\s+/, "").replace(/\s*\([^)]*\)\s*$/, "").trim();
export const pointSize = (title: string) => { const d = /Ø\s*([\d.]+)/.exec(title); return d ? `Ø${Number(d[1])}` : ""; };
/** 고른 줄 아래의 설명: 어느 쪽으로 얼마나 어긋났고 기준까지 얼마나 남았나 */
export function fitNote(it: DesignItem): string {
  if (it.value_mm === undefined) return it.detail;
  const out: string[] = [], real = isGap(it) ? it.worst_mm ?? it.value_mm : it.value_mm;
  if (it.dx_mm !== undefined && it.dy_mm !== undefined && it.value_mm > 0) {
    out.push(`하우징 홀보다 ${[it.dx_mm && `X ${signed(it.dx_mm)}`, it.dy_mm && `Y ${signed(it.dy_mm)}`].filter(Boolean).join(", ")}\u00a0mm 벗어나 있습니다.`);
  }
  if (it.kind === "opening" && it.opening_width_mm !== undefined && it.part_width_mm !== undefined && it.offset_mm !== undefined) {
    out.push(`개구 폭 ${mmText(it.opening_width_mm)}, 부품 폭 ${mmText(it.part_width_mm)}, 중심이 ${it.axis === "x" ? "X" : "Y"} ${signed(it.offset_mm)}\u00a0mm 어긋나 좁은 쪽이 ${mmText(it.value_mm)} 남습니다.`);
  }
  if (isGap(it) && it.worst_mm !== undefined) out.push(`도면 간격 ${mmText(it.value_mm)}에서 조립 · 하우징 공차를 뺀 값입니다.`);
  if (it.limit_mm === null || it.limit_mm === undefined) return [...out, "기준이 등록되지 않아 판정하지 않았습니다."].join(" ");
  if (it.status === "undetermined") return [...out, it.detail].join(" ");
  const room = Number((isGap(it) ? real - it.limit_mm : it.limit_mm - real).toFixed(3));
  out.push(room >= 0 ? `기준까지 ${mmText(room)} 남습니다.` : isGap(it) ? `기준보다 ${mmText(-room)} 모자랍니다.` : `기준을 ${mmText(-room)} 넘습니다.`);
  return out.join(" ");
}
/** 두 원본 파일에서 같은 자리를 찾는 좌표(4.74.0 FIT-01). 파일 단위가 mm 가 아니면 그 단위로 적는다 */
export function sourceText(src: DesignSource): string {
  const one = (name: string, v?: [number, number], unit?: string) => (v ? `${name} 원본 ${Number(v[0].toFixed(3))}, ${Number(v[1].toFixed(3))}\u00a0${unit || "mm"}` : "");
  return [one("PCB", src.pcb_file ?? src.pcb_mm, src.pcb_file ? src.pcb_unit : "mm"), one("하우징", src.mech_file ?? src.mech_mm, src.mech_file ? src.mech_unit : "mm")]
    .filter(Boolean).join(" · ");
}
export const signed = (v: number) => `${v > 0 ? "+" : ""}${Number(v.toFixed(3))}`;
/** 판정 한 문장 */
export function fitSummary(verdict: DesignStatus, items: DesignItem[]): string {
  const checks = items.filter(isCheck), total = checks.length;
  const fail = checks.filter((i) => i.status === "fail").length, open = checks.filter((i) => i.status === "undetermined").length;
  if (!total) return "아직 견줄 수 있는 곳이 없습니다.";
  if (open === total && checks.every((i) => i.value_mm !== undefined && spotState(i).text === "기준 없음")) return `기준이 등록되지 않아 ${total}곳의 값만 적었습니다.`;
  const rest = open ? `, ${open}곳은 판정하지 못했습니다` : "";
  if (fail) return `${total}곳 가운데 ${fail}곳이 기준을 벗어났습니다${rest}.`;
  if (open) return `${total}곳 가운데 ${open}곳을 판정하지 못했습니다.`;
  return verdict === "pass" ? `${total}곳이 모두 기준 안에 있습니다.` : `${total}곳은 모두 기준 안이지만 확인할 것이 남아 있습니다.`;
}
export function turnText(a: Pick<Align, "rotation_deg" | "mirror">): string {
  const deg = ((Math.round(a.rotation_deg) % 360) + 360) % 360;
  return a.mirror ? (deg ? `뒤집고 ${deg}° 돌림` : "뒤집음") : deg ? `${deg}° 돌림` : "그대로";
}
/** SVG 로 그릴 때 쓰는 같은 옮김(화면은 y 가 아래로 커진다) */
export const alignTransform = (a: Align) => `translate(${a.tx_mm} ${-a.ty_mm}) rotate(${-a.rotation_deg})${a.mirror ? " scale(-1 1)" : ""}`;

type Pt = [number, number];
export interface Align { rotation_deg: number; tx_mm: number; ty_mm: number; mirror: boolean }
/** core/dxf2d.py 의 Xform 과 같은 차례: (뒤집으면 x 반전) → 회전 → 이동 */
export function place(p: Pt, a: Align): Pt {
  const x = a.mirror ? -p[0] : p[0], t = (a.rotation_deg * Math.PI) / 180;
  return [Math.cos(t) * x - Math.sin(t) * p[1] + a.tx_mm, Math.sin(t) * x + Math.cos(t) * p[1] + a.ty_mm];
}
export const placePrim = (p: DesignPrim, a: Align): DesignPrim => (p.t === "l" ? { ...p, a: place(p.a, a), b: place(p.b, a) }
  : { ...p, c: place(p.c, a), a: place(p.a, a), b: place(p.b, a), sweep: a.mirror ? -p.sweep : p.sweep });

const xy = (p: Pt) => `${p[0]} ${-p[1]}`;
/** 이어진 선분 · 호를 SVG 경로로. CAD 는 위가 +y, 화면은 아래가 +y 다 */
export function pathOf(prims: DesignPrim[]): string {
  if (!prims.length) return "";
  let d = `M ${xy(prims[0].a)}`;
  for (const p of prims) {
    if (p.t === "l") { d += ` L ${xy(p.b)}`; continue; }
    const turn = p.sweep > 0 ? 0 : 1;
    if (Math.abs(Math.abs(p.sweep) - 360) < 1e-6) {
      const mid: Pt = [2 * p.c[0] - p.a[0], 2 * p.c[1] - p.a[1]];
      d += ` A ${p.r} ${p.r} 0 0 ${turn} ${xy(mid)} A ${p.r} ${p.r} 0 0 ${turn} ${xy(p.b)}`;
    } else d += ` A ${p.r} ${p.r} 0 ${Math.abs(p.sweep) > 180 ? 1 : 0} ${turn} ${xy(p.b)}`;
  }
  return d;
}
/** 원 하나를 경로로(기판에 뚫린 홀을 같은 경로 안의 빈자리로 그릴 때) */
export const circlePath = (c: Pt, r: number) => `M ${c[0] - r} ${-c[1]} a ${r} ${r} 0 1 0 ${2 * r} 0 a ${r} ${r} 0 1 0 ${-2 * r} 0 Z`;

export type Box = [number, number, number, number];
export function boundsOf(prims: DesignPrim[], circles: { c: Pt; r: number }[] = []): Box | null {
  const xs: number[] = [], ys: number[] = [];
  const add = (x: number, y: number) => { xs.push(x); ys.push(y); };
  for (const p of prims) {
    add(...p.a); add(...p.b);
    if (p.t === "a") { add(p.c[0] - p.r, p.c[1] - p.r); add(p.c[0] + p.r, p.c[1] + p.r); }
  }
  for (const c of circles) { add(c.c[0] - c.r, c.c[1] - c.r); add(c.c[0] + c.r, c.c[1] + c.r); }
  return xs.length ? [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)] : null;
}
/** 눈금 간격: 화면에서 48px 보다 넓은 가장 작은 1 · 2 · 5 단위(mm) */
export function gridStep(mmPerPx: number, minPx = 48): number {
  const want = mmPerPx * minPx;
  const base = 10 ** Math.floor(Math.log10(want));
  return base * ([1, 2, 5, 10].find((k) => base * k >= want * 0.999) ?? 10);
}

// ── 펌웨어 검증 빌드 ─────────────────────────────────────────────────────────
/** 한 판본의 마지막 실행을 한 낱말로 */
export function runState(run: Pick<FwRun, "status" | "result"> | undefined | null): State {
  if (!run) return rest("빌드 전");
  if (run.status === "running") return live("빌드 중");
  const { pc, target, error } = run.result ?? {};
  if (error) return stop("실행 오류");
  if (pc?.status === "failed") return stop("PC 시험 실패");
  switch (target?.status) {
    case "built": return target.memory_fits === false ? stop("메모리 초과") : plain("빌드 성공");
    case "blocked": return stop("핀 충돌");
    case "blocked_unconfirmed_pin": return stop("핀 확인 필요");
    case "build_failed": return stop("빌드 실패");
    case "tool_required": return care("컴파일러 없음");
    default: return pc?.status === "tool_required" ? care("컴파일러 없음") : rest("끝나지 않음");
  }
}
/** 세 가지 증거 가운데 둘(PC 시험 · 대상 빌드)의 상태와, 값이 없을 때 그 까닭. 실보드 시험은 이 화면이 하지 않는다 */
export function pcState(pc: { status: string } | undefined): State & { why: string } {
  switch (pc?.status) {
    case "passed": return { ...plain("통과"), why: "" };
    case "failed": return { ...stop("실패"), why: "" };
    case "no_tests": return { ...rest("시험 코드 없음"), why: "소스에 tests/test_*.c를 넣으면 함께 실행합니다." };
    case "not_allowed": return { ...care("실행 허용 전"), why: "팀장이 보드 설정에서 허용하면 실행합니다." };
    case "tool_required": return { ...care("컴파일러 없음"), why: "서버에 PC 시험용 컴파일러가 필요합니다." };
    default: return { ...rest("하지 않음"), why: "빌드를 시작하면 가장 먼저 실행합니다." };
  }
}
export function targetState(run: Pick<FwRun, "status" | "result"> | undefined | null): State & { why: string } {
  const t = run?.result?.target, s = runState(run);
  switch (t?.status) {
    case "built": return { ...(t.memory_fits === false ? stop("메모리 초과") : plain("만들었음")), why: "" };
    case "blocked": return run?.result?.pc.status === "failed" ? { ...rest("하지 않음"), why: "PC 시험을 모두 통과하면 만듭니다." } : { ...s, why: "핀 지적을 고치면 만듭니다." };
    case "blocked_unconfirmed_pin": return { ...s, why: "모든 핀을 회로도와 대조하면 만듭니다." };
    case "build_failed": return { ...s, why: "빌드 기록에서 첫 오류를 확인해 주세요." };
    case "tool_required": return { ...s, why: "서버에 Arm GCC가 필요합니다." };
    default: return { ...rest("하지 않음"), why: "PC 시험을 통과하면 만듭니다." };
  }
}
/** 실행 하나를 한 문장으로: 무엇까지 확인했고 무엇이 남았나 */
export function runLine(run: Pick<FwRun, "status" | "result" | "steps"> | undefined | null): string {
  if (!run) return "아직 빌드하지 않았습니다. 기준 고정부터 검토 묶음까지 한 번에 진행합니다.";
  if (run.status === "running") { const at = run.steps.find((s) => s.status === "pending"); return at ? `${at.label} 단계를 진행하고 있습니다.` : "마무리하고 있습니다."; }
  const { pc, target, error } = run.result ?? {};
  if (error) return error;
  if (pc?.status === "failed") return `PC 시험 ${pc.total ?? 0}개 가운데 ${(pc.total ?? 0) - (pc.passed ?? 0)}개가 실패해 대상 빌드를 하지 않았습니다.`;
  switch (target?.status) {
    case "built": {
      if (target.memory_fits === false) return "실행 파일이 MCU 메모리보다 큽니다. 보드에 기록할 수 없습니다.";
      return `${pc?.status === "passed" ? `PC 시험 ${pc.total}개를 통과하고 실행 파일을 만들었습니다.` : "PC 시험 없이 실행 파일을 만들었습니다."} 실보드에서는 아직 시험하지 않았습니다.`;
    }
    case "blocked": return "핀이 겹쳐 빌드를 멈췄습니다. 아래 지적을 고친 뒤 다시 빌드해 주세요.";
    case "blocked_unconfirmed_pin": return "회로도와 대조하지 않은 핀이 있어 실행 파일을 만들지 않았습니다.";
    case "build_failed": return "컴파일하지 못했습니다. 아래 빌드 기록에서 첫 오류를 확인해 주세요.";
    case "tool_required": return "서버에 컴파일러가 없어 끝내지 못했습니다. 설치한 뒤 다시 빌드해 주세요.";
    default: return "빌드가 끝나지 않았습니다. 다시 빌드해 주세요.";
  }
}
/** 이 결과에서 다음에 할 일 하나. 같은 소스와 설정으로 다시 눌러도 서버는 같은 기록을 열므로, 고칠 것이 있으면 고치는 곳으로 보낸다 */
export type FwMove = "wait" | "build" | "source" | "pins" | "tool" | "bundle";
export function fwMove(run: Pick<FwRun, "status" | "result"> | undefined | null, /** 이 결과 뒤에 보드 설정이 바뀌었나 */ stale = false): FwMove {
  if (!run) return "build";
  if (run.status === "running") return "wait";
  const { pc, target, error } = run.result ?? {};
  if (stale || error) return "build";
  if (pc?.status === "failed") return "source";
  switch (target?.status) {
    case "built": return target.memory_fits === false ? "source" : "bundle";
    case "build_failed": return "source";
    case "blocked": case "blocked_unconfirmed_pin": return "pins";
    case "tool_required": return "tool";
    default: return "build";
  }
}
export interface Proof { key: "pc" | "target" | "bench"; name: string; state: State; why: string; /** 여기까지 확인했다 */ done: boolean }
/** 세 가지 증거. 서로 대신하지 않으며, 실보드 시험은 이 화면이 하지 않으므로 늘 비어 있다 */
export function proofsOf(run: Pick<FwRun, "status" | "result" | "steps"> | undefined | null): Proof[] {
  const going = run?.status === "running" ? stepStates(run.steps, true) : null;
  const at = (key: string) => { const i = run?.steps.findIndex((s) => s.key === key) ?? -1; return { ...(going?.[i] ?? rest("대기")), why: "" }; };
  const pc = going ? at("pc_test") : pcState(run?.result?.pc), target = going ? at("target") : targetState(run);
  const passed = (key: string) => run?.steps.find((s) => s.key === key)?.status === "ok";
  return [
    { key: "pc", name: "PC 시험", state: pc, why: pc.why, done: passed("pc_test") },
    { key: "target", name: "대상 빌드", state: target, why: target.why, done: passed("target") && run?.result?.target.memory_fits !== false },
    { key: "bench", name: "실보드 시험", state: rest("미확인"), why: "이 화면에서는 하지 않습니다. 실행 파일을 기록한 보드에서 따로 확인해 주세요.", done: false },
  ];
}
/** 빌드 도구가 남긴 근거에서 이미 옆 칸이 말하는 것(실기 미검증)을 뺀다 */
export const badgeParts = (badge?: string) => (badge ?? "").split(" · ").filter((t) => t && t !== "실기 미검증");
/** 이전 빌드와 견준 크기. 첫 빌드에는 없다 */
export function sizeChange(t: { flash_delta_bytes?: number | null; ram_delta_bytes?: number | null } | undefined): string {
  const parts = ([["Flash", t?.flash_delta_bytes], ["RAM", t?.ram_delta_bytes]] as const).filter((p): p is readonly ["Flash" | "RAM", number] => typeof p[1] === "number");
  if (!parts.length) return "";
  const moved = parts.filter(([, v]) => v !== 0);
  return moved.length ? `이전 빌드보다 ${moved.map(([k, v]) => `${k} ${v > 0 ? "+" : "-"}${byteText(Math.abs(v))}`).join(", ")}` : "이전 빌드와 크기가 같습니다.";
}
/** 단계 아래의 한 줄. 옆 칸에 이미 있는 것(시험 결과 · 대상 빌드 · 바뀐 것)은 되풀이하지 않는다 */
export function stepNote(s: FwStep): string {
  if (s.key === "pc_test" || s.key === "target" || (s.key === "change" && s.status === "ok")) return "";
  if (s.key === "baseline") return /파일 [\d,]+개/.exec(s.detail)?.[0] ?? s.detail;
  if (s.key === "bundle") { const n = /([\d,]+)개 파일/.exec(s.detail)?.[1]; return n ? `파일 ${n}개` : s.detail; }
  return s.detail;
}
export interface FwFix { key: string; name: string; text: string; /** 시험이 남긴 출력 그대로 */ out?: string }
/** 고칠 것: 겹치거나 대조하지 않은 핀, 통과하지 못한 시험 */
export function fwFixes(steps: FwStep[]): FwFix[] {
  const data = (key: string) => steps.find((s) => s.key === key)?.data;
  const pins = data("interface"), tests: { name: string; status: string; output?: string }[] = data("pc_test")?.tests ?? [];
  const pin = (v: PinIssue, i: number, k: string): FwFix => ({ key: `${k}${i}`, name: [v.signal_id, v.pin || v.resource].filter(Boolean).join(" · ") || "보드 설정", text: pinIssue(v) });
  return [
    ...((pins?.violations ?? []) as PinIssue[]).map((v, i) => pin(v, i, "v")), ...((pins?.unknown ?? []) as PinIssue[]).map((v, i) => pin(v, i, "u")),
    ...tests.filter((t) => t.status !== "passed").map((t) => ({ key: t.name, name: t.name, text: ({ failed: "기대한 값과 다릅니다.", compile_error: "시험 코드를 컴파일하지 못했습니다.", timeout: "제한 시간 안에 끝나지 않았습니다." } as Record<string, string>)[t.status] ?? "", out: t.status === "timeout" ? "" : (t.output ?? "").trim() })),
  ];
}
/** 막지는 않지만 사람이 볼 것. 같은 까닭이면 한 줄로 모은다 */
export function pinWarnings(steps: FwStep[]): string[] {
  const list = (steps.find((s) => s.key === "interface")?.data?.warnings ?? []) as PinIssue[];
  const map = list.filter((w) => w.code === "AF_MAP_UNVERIFIED").map((w) => w.resource).filter(Boolean);
  return [
    ...(map.length ? [`${map.join(", ")}: 이 핀에서 쓸 수 있는 채널인지 카탈로그에 자료가 없어 대조하지 못했습니다. 데이터시트로 확인해 주세요.`] : []),
    ...list.filter((w) => w.code !== "AF_MAP_UNVERIFIED").map((w) => [w.signal_id, w.detail].filter(Boolean).join(": ")),
  ];
}
/** 실행 단계의 상태. 서버는 「하는 중」을 따로 적지 않으므로 도는 동안의 첫 대기 단계가 지금이다.
 *  막힌 자리는 처음 멈춘 단계 하나다. 그 뒤로 이어지는 「막힘」은 결과일 뿐이라 색을 붙이지 않는다 */
export function stepStates(steps: FwStep[], running: boolean): State[] {
  const now = running ? steps.findIndex((s) => s.status === "pending") : -1;
  let stopped = false;
  return steps.map((s, i) => {
    if (i === now) return live("하는 중");
    switch (s.status) {
      case "ok": return plain("끝남");
      case "warn": stopped = true; return care("확인 필요");
      case "waiting": return care("컴파일러 없음");
      case "skipped": return { tone: "muted", text: "건너뜀" };
      case "failed": stopped = true; return stop("실패");
      case "blocked": { const first = !stopped; stopped = true; return first ? stop("막힘") : rest("하지 않음"); }
      default: return rest("대기");
    }
  });
}
interface PinIssue { code?: string; signal_id?: string; pin?: string; resource?: string; other?: string; line?: number; voltage_v?: number; detail?: string }
/** 핀 대조에서 나온 지적 한 줄. 코드만 있는 것은 문장으로 푼다 */
export function pinIssue(v: PinIssue): string {
  const text = ({
    PIN_NAME_INVALID: "핀 이름이 올바르지 않습니다.", PIN_DOUBLE_USE: `${v.other}와 같은 핀을 씁니다.`,
    EXTI_LINE_CONFLICT: `${v.other}와 외부 인터럽트 ${v.line}번 선이 겹칩니다.`, RESOURCE_DOUBLE_USE: `${v.other}와 같은 자원을 씁니다.`,
    FIVE_V_NOT_TOLERANT: `${v.voltage_v} V를 견디지 못하는 핀입니다.`,
  } as Record<string, string>)[v.code ?? ""];
  return text ?? v.detail ?? v.code ?? "";
}
export const PIN_FUNCTION: Record<string, string> = {
  gpio_in: "입력", gpio_out: "출력", exti: "외부 인터럽트", timer_ch: "타이머 채널", adc: "ADC", uart: "UART", spi: "SPI", i2c: "I2C", pwm: "PWM",
};
/** 회로도와 대조가 끝난 핀인가. 디지털 핀은 활성 레벨까지 정해야 서버가 확인한 핀으로 본다 */
export const pinSeen = (b: Pick<FwBinding, "epistemic_state" | "active_level" | "function">) => b.epistemic_state === "verified" && (!!b.active_level || !["gpio_in", "gpio_out", "exti"].includes(b.function));
/** 보드 한 줄 요약: 회로도와 대조한 핀이 몇 개인가 */
export function pinSummary(b: Pick<FwBoard, "bindings">): { ok: boolean; text: string } {
  const all = b.bindings.length, seen = b.bindings.filter(pinSeen).length;
  if (!all) return { ok: false, text: "핀 연결표 없음" };
  return seen === all ? { ok: true, text: `핀 ${all}개 모두 대조함` } : { ok: false, text: `핀 ${all}개 가운데 ${seen}개 대조함` };
}
/** 메모리는 KB 로, 1 KB 가 안 되면 B 로 */
export const byteText = (b: number) => (b < 1024 ? `${b.toLocaleString("ko-KR")} B` : `${Number((b / 1024).toFixed(1)).toLocaleString("ko-KR")} KB`);

// ── 부품 추천 ────────────────────────────────────────────────────────────────
export type RoleKey = "driver_ic" | "inductor" | "sense_resistor";
export const ROLE_NAME: Record<RoleKey, string> = { driver_ic: "구동 IC", inductor: "인덕터", sense_resistor: "전류 감지 저항" };

export interface PartField { key: string; name: string; /** 칸 안에 붙는 단위. 없으면 글 칸이다 */ unit?: string; need?: boolean; hint?: string }
/** 조건 칸을 뜻으로 묶는다. 위의 두 묶음은 꼭 필요하고, 아래 세 묶음은 적은 만큼만 본다 */
export const PART_GROUPS: { name: string; fields: PartField[] }[] = [
  { name: "전원", fields: [{ key: "vin_min_V", name: "최저 입력", unit: "V", need: true }, { key: "vin_max_V", name: "최고 입력", unit: "V", need: true }] },
  { name: "LED", fields: [{ key: "led_count", name: "직렬 수", unit: "개", need: true }, { key: "i_led_A", name: "목표 전류", unit: "A", need: true },
    { key: "vf_max_V", name: "Vf 최대", unit: "V", need: true }, { key: "vf_min_V", name: "Vf 최소", unit: "V" }] },
  { name: "회로 조건", fields: [{ key: "fsw_kHz", name: "스위칭 주파수", unit: "kHz" }, { key: "vref_V", name: "감지 기준 전압", unit: "V", hint: "IC 값" },
    { key: "headroom_V", name: "제어 여유", unit: "V", hint: "기본 1.0" }] }, // 4.76.0: 사례 H02 는 0.8 V
  { name: "제약", fields: [{ key: "max_height_mm", name: "허용 높이", unit: "mm" }, { key: "footprints", name: "허용 풋프린트", hint: "쉼표로 구분" }] },
  { name: "지금 쓰는 부품", fields: [{ key: "inductor", name: "인덕터 품번" }, { key: "sense_resistor", name: "감지 저항 품번" }] },
];
const PART_FIELDS = PART_GROUPS.flatMap((g) => g.fields);
const amount = (v?: string) => (/^\d*\.?\d+$/.test((v ?? "").trim()) ? Number(v) : NaN);

/** 조건 칸의 잘못: 칸 → 한마디. 숫자 칸은 0보다 큰 수만 받고, 아래위가 뒤바뀐 값은 고칠 칸에서 말한다 */
export function partErrors(form: Record<string, string>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const f of PART_FIELDS) {
    const v = (form[f.key] ?? "").trim();
    if (!v) { if (f.need) out[f.key] = "값이 필요합니다"; continue; }
    if (f.unit && !(amount(v) > 0)) out[f.key] = "0보다 큰 숫자로 적어 주세요";
    else if (f.key === "led_count" && !Number.isInteger(amount(v))) out[f.key] = "정수로 적어 주세요";
    else if (f.key === "vin_max_V" && amount(form.vin_min_V) > amount(v)) out[f.key] = "최저 입력보다 낮습니다";
    else if (f.key === "vf_min_V" && amount(v) > amount(form.vf_max_V)) out[f.key] = "Vf 최대보다 높습니다";
  }
  return out;
}
/** 조건 칸 → 보낼 값. 빈 칸은 빼고 보낸다 */
export function partBody(form: Record<string, string>) {
  const text = (k: string) => (form[k] ?? "").trim();
  return {
    ...Object.fromEntries(PART_FIELDS.filter((f) => f.unit && text(f.key)).map((f) => [f.key, amount(text(f.key))])),
    footprints: text("footprints").split(",").map((s) => s.trim()).filter(Boolean),
    current: { inductor: text("inductor"), sense_resistor: text("sense_resistor") },
  };
}
/** 적지 않아 기본값으로 계산한 것. 가정은 결과 옆에 늘 적는다 */
const ASSUMED: Record<string, (v: number) => string> = {
  ripple_ratio: (v) => `전류 리플 ${pct(v)}`, isat_margin: (v) => `포화 전류 여유 ${pct(v)}`, resistor_derating: (v) => `저항 정격의 ${pct(v)}까지 사용`,
  headroom_V: (v) => `제어 여유 ${v}\u00a0V`, current_tol_pct: (v) => `전류 오차 ±${v}%`,
};
const pct = (v: number) => `${Number((v * 100).toFixed(1))}%`;
export function assumedText(req: Record<string, any>): string {
  const used = ((req.defaults_used ?? []) as string[]).filter((k) => ASSUMED[k] && Number.isFinite(req[k])).map((k) => ASSUMED[k](req[k]));
  return [...(req.vf_min_V === null ? ["LED Vf 최소는 최대와 같게"] : []), ...used].join(", ");
}

export interface PickRow { part: PartPick; place: "pick" | "alt" | "need" | "out"; tag: string; now: boolean }
/** 후보를 한 표의 줄로: 권장 → 대안 → 자료 필요 → 제외. 뒤의 두 묶음은 지금 쓰는 부품, 걸린 조건이 적은(조금 모자란) 후보 순이다 */
export function pickRows(r: PartRole): PickRow[] {
  const now = r.current?.mpn;
  const row = (part: PartPick, at: PickRow["place"], tag: string): PickRow => ({ part, place: at, tag, now: part.mpn === now });
  const near = (list: PartPick[]) => list.map((p) => ({ p, n: p.mpn === now ? -1 : p.checks.filter((c) => c.status !== "pass").length })).sort((a, b) => a.n - b.n).map((x) => x.p);
  return [
    ...(r.recommended ? [row(r.recommended, "pick", "권장")] : []), ...r.alternatives.map((p, i) => row(p, "alt", `대안 ${i + 1}`)),
    ...near(r.need_data).map((p) => row(p, "need", "자료 필요")), ...near(r.excluded).map((p) => row(p, "out", "제외")),
  ];
}
/** 표의 열: 후보마다 본 조건을 처음 나온 차례로. 단종 · 사용 금지는 조건이 아니라 품번 옆의 말이다 */
export function pickCols(rows: PickRow[]): { name: string; need: string }[] {
  const cols = new Map<string, string>();
  for (const { part } of rows) for (const c of part.checks) if (c.name !== "사용 상태") cols.set(c.name, cols.get(c.name) || c.need || "");
  return [...cols].map(([name, need]) => ({ name, need }));
}

export interface VoltRow { key: string; name: string; from: number; to: number; text: string }
/** 입력 전압과 LED 직렬 전압을 한 축에 세운다. 두 막대가 떨어져 있는지 겹치는지가 구동 방식을 가른다. 채운 값만큼만 그린다 */
export function voltRows(form: Record<string, string>): { rows: VoltRow[]; max: number } {
  const n = (k: string) => { const v = amount(form[k]); return v > 0 ? v : null; };
  const t = (v: number) => Number(v.toFixed(2)).toString();
  const rows: VoltRow[] = [];
  const add = (key: string, name: string, a: number | null, b: number | null) => {
    if (a === null && b === null) return;
    const from = Math.min(a ?? b!, b ?? a!), to = Math.max(a ?? b!, b ?? a!);
    rows.push({ key, name, from, to, text: from === to ? `${t(to)}\u00a0V` : `${t(from)} ~ ${t(to)}\u00a0V` });
  };
  add("vin", "입력 전압", n("vin_min_V"), n("vin_max_V"));
  const count = n("led_count"), hi = n("vf_max_V"), lo = n("vf_min_V") ?? hi;
  if (count && hi) add("led", `LED ${count}개 직렬`, count * (lo ?? hi), count * hi);
  return { rows, max: Math.max(1, ...rows.map((r) => r.to)) * 1.12 };
}
