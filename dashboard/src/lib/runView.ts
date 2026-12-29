// Platform 4.30.0 · AI 분석 흐름도를 읽는 말과 셈 (순수 함수, ADR 050)
//  서버가 주는 것은 단계 사이의 앞뒤(계획)와 사건 기록이다. 여기서 그것을 「지금 어디까지 왔나 · 어디서 시간이 걸렸나 · 왜 멈췄나」로 바꾼다.
//  · 색과 표시의 뜻은 다른 화면과 같다: 초록 ◆ AI가 지금 하는 일, 호박 ▲ 고치면 이어 갈 수 있음, 빨강 ■ 사람이 풀 때까지 멈춤.
//    끝난 단계와 차례를 기다리는 단계에는 표시가 없다
//  · 빛길(RunStage)은 앞뒤를, 시간 줄(RunLanes)은 걸린 시간을 그린다. 전체 작업량을 모르므로 몇 % 라는 수는 만들지 않는다
import type { ExecEvent, Pipeline, RunInfo } from "../api/client";
import { agentLabel, agentWords, cleanStep, failText, stepText } from "./aiActivity";
import { say, type State } from "./bench";
import { tookText } from "./dates";

const quiet = (text: string): State => ({ tone: "muted", text });

// ── 말 ──────────────────────────────────────────────────────────────────────
/** 단계 하나의 상태. active = 이 실행이 아직 살아 있다(끝난 실행에 남은 「작업 중」은 중단된 것이다) */
export function stepState(status: string, { active = true, retry = false }: { active?: boolean; retry?: boolean } = {}): State {
  switch (status) {
    case "running": return active ? say.live(retry ? "보완 중" : "작업 중") : quiet("중단");
    case "reviewing": return active ? say.live("검토 중") : quiet("중단");
    case "rejected": return say.care("보완 필요");
    case "escalated": return say.stop("팀장 개입 필요");
    case "waiting": return active ? say.stop("승인 대기") : quiet("승인 요청");
    case "failed": return say.stop("실패");
    case "blocked": return say.stop("비용 한도");
    case "cancelled": return quiet("중단");
    case "passed": return quiet("통과");
    default: return quiet(active ? "대기" : "실행 안 함");
  }
}

/** 실행 하나의 결과. 이미 답했거나 승인한 지난 실행에는 「대기」라는 말과 빨간 표시를 남기지 않는다 */
export function runState(status: string, latest: boolean, busy: boolean): State {
  switch (status) {
    case "running": return !latest ? quiet("끊김") : busy ? say.live("진행 중") : say.care("실행 상태 확인 필요");
    case "gate": return latest ? say.stop("승인 대기") : quiet("승인 요청");
    case "clarify": return latest ? say.stop("답변 대기") : quiet("질문");
    case "error": case "failed": return say.stop("실패");
    case "blocked": return say.stop("비용 한도");
    case "interrupted": return quiet("끊김");
    case "cancelled": return quiet("중단");
    case "direct": return quiet("답변 완료");
    default: return quiet("완료");
  }
}

/** 실행이 스스로 끝나지 못했을 때 까닭 한 줄 */
export const runEnd = (status: string): string => ({
  cancelled: "사람이 멈춘 실행입니다", interrupted: "서버가 다시 켜지면서 실행이 끊겼습니다", blocked: "하루 비용 한도를 넘어 멈췄습니다",
} as Record<string, string>)[status] ?? "";
/** 단계로 나누지 않은 실행 */
export const runPlain = (status: string): string => (status === "clarify" ? "일을 나누기 전에 확인할 것을 물은 실행입니다. 답하면 다음 실행으로 이어집니다." : "단계를 나누지 않고 한 번에 처리한 실행입니다.");
/** 「재실행: HW Eng」 처럼 엔진이 붙인 제목 */
export const runTitle = (run: Pick<RunInfo, "intent">): string => agentWords(run.intent || "") || "AI 작업";

const SEVERITY: Record<string, string> = { critical: "심각", major: "중요", minor: "가벼움" };
const CATEGORY: Record<string, string> = { grounding: "근거", hypothesis_fit: "가설과의 맞음", safety_physics: "안전 · 물리", over_engineering: "과한 설계", schema: "형식" };
/** 기술 검토의 지적: 무엇에 대한 것이고 얼마나 무거운가 */
export const issueName = (i: { severity?: string; category?: string }): [about: string, weight: string] => [CATEGORY[i.category ?? ""] ?? "지적", SEVERITY[i.severity ?? ""] ?? ""];
/** 「openai:gpt-5.5」 → 「gpt-5.5」. 모델 없이 정해진 규칙으로만 본 검토는 그렇게 적는다 */
export const modelName = (raw = ""): string => (/^python/.test(raw) ? "규칙 검사" : raw.replace(/^(?:mock:)?(?:[a-z_]+:)?/i, ""));

// ── 단계 ────────────────────────────────────────────────────────────────────
export interface RunStep {
  id: string; kind: Pipeline["nodes"][number]["data"]["kind"]; agent: string; name: string; state: State; status: string;
  /** 놓일 자리: 왼쪽에서 몇 번째 칸 · 위에서 몇 번째 줄(반 줄도 있다) */ col: number; row: number;
  /** 빛이 닿았다(시작) · 지나갔다(통과) */ begun: boolean; done: boolean;
  /** 이번 실행에서 다시 하지 않고 지난 결과를 쓴 단계 */ reused: boolean;
  /** 지금 알아야 할 한 줄: 결과의 첫 문장이나 멈춘 까닭 */ note: string; /** 프로그램이 남긴 오류 원문(있을 때만) */ raw: string; instruction: string;
  /** 계획에 적힌 앞 단계 · 다음 단계 */ before: string[]; after: string[];
}
const REUSED = "이전 단계에서 완료";
const retried = (msg = "") => /\(수정 \d+회차\)/.test(msg);

/** 계획의 노드를 화면의 단계로. 승인이 필요 없는 실행에는 승인 칸을 두지 않는다 */
export function runSteps(p: Pipeline, latest: boolean): RunStep[] {
  const { run } = p;
  const tasks = p.nodes.filter((n) => n.data.kind === "agent");
  if (!run || !tasks.length) return [];
  const active = run.status === "running" || (run.status === "gate" && latest);
  const gate = p.nodes.find((n) => n.data.kind === "gate");
  const asks = gate?.data.status === "waiting" || (run.playbook_id === "pb_poc_proposal" && gate?.data.status !== "passed");
  const nodes = p.nodes.filter((n) => n.data.kind !== "gate" || asks);
  const cols = [...new Set(nodes.map((n) => n.position.x))].sort((a, b) => a - b);
  const passed = tasks.filter((n) => n.data.status === "passed").length;
  const same = new Map<string, number>();
  for (const n of tasks) same.set(n.data.agent_id ?? "", (same.get(n.data.agent_id ?? "") ?? 0) + 1);
  const nth = new Map<string, number>();
  const shown = new Set(nodes.map((n) => n.id));

  return [...nodes].sort((a, b) => a.position.x - b.position.x || a.position.y - b.position.y).map((n) => {
    const { data: d } = n, agent = d.agent_id ?? "";
    let name = { router: "작업 배분", agent: agentLabel(agent) || agentWords(d.label), reviewer: "기술 검토", gate: "팀장 승인" }[d.kind];
    if (d.kind === "agent" && (same.get(agent) ?? 0) > 1) { nth.set(agent, (nth.get(agent) ?? 0) + 1); name += ` ${nth.get(agent)}`; }
    const reused = d.kind === "agent" && d.status === "passed" && d.message === REUSED;
    const review = d.kind === "reviewer";
    const checking = active && tasks.some((t) => t.data.status === "reviewing");
    const [told, raw] = d.status === "failed" ? failText(d.message) : [stepText(d.message), ""];
    const why = raw && (p.health?.failed.find((f) => f.task_id === n.id)?.reason || told || "AI가 이 단계를 끝내지 못했습니다");
    return {
      id: n.id, kind: d.kind, agent: d.kind === "agent" ? agent : n.id, name, status: d.status,
      state: review ? { ...(checking ? say.live("") : quiet("")), text: passed === tasks.length ? "모두 통과" : `${passed} / ${tasks.length} 통과` }
        : reused ? quiet("지난 결과 사용") : d.kind === "router" && d.status === "passed" ? quiet(`${tasks.length}단계로 나눔`) : stepState(d.status, { active, retry: retried(d.message) }),
      col: cols.indexOf(n.position.x), row: n.position.y / 120,
      begun: review ? passed === tasks.length : !["idle", "queued"].includes(d.status), done: review ? passed === tasks.length : d.status === "passed", reused,
      note: d.kind === "router" ? routeNote(d.message) : ["running", "queued", "idle"].includes(d.status) || reused ? "" : why || told,
      raw,
      instruction: d.instruction ?? "",
      before: p.edges.filter((e) => e.target === n.id && shown.has(e.source)).map((e) => e.source), after: p.edges.filter((e) => e.source === n.id && shown.has(e.target)).map((e) => e.target),
    };
  });
}
/** 이 단계를 맡은 캐릭터. 팀장 승인은 사람이 하므로 없다 */
export const stepAgent = (s: Pick<RunStep, "kind" | "agent">): string => (s.kind === "gate" ? "" : s.kind === "agent" ? s.agent : s.kind);
/** 「tier2_playbook / pb_poc_proposal: 까닭」 에서 까닭만. 까닭이 없으면 비운다 */
const routeNote = (msg = ""): string => { const t = cleanStep(msg), at = t.indexOf(": "); return agentWords(at >= 0 ? t.slice(at + 2) : /^tier\d/.test(t) ? "" : t); };

/** 지금 볼 단계: 멈춘 단계 → 승인 → 가장 먼저 시작한 작업 → 마지막으로 통과한 단계 */
export const stepNow = (steps: RunStep[]): RunStep | undefined =>
  steps.find((s) => s.state.tone === "danger" && s.kind !== "gate") ?? steps.find((s) => s.state.tone === "danger")
  ?? steps.find((s) => s.kind === "agent" && s.state.tone !== "muted") ?? [...steps].reverse().find((s) => s.kind === "agent" && s.done);

// ── 걸린 시간 ───────────────────────────────────────────────────────────────
/** 작업(만드는 시간) · 검토(다른 모델이나 규칙이 보는 시간). open = 지금 이어지는 중 */
export interface Span { kind: "work" | "check"; from: number; to: number; open: boolean }
export interface Lane { id: string; spans: Span[]; /** 보완 요청을 받은 때 · 멈춘 때 */ marks: { at: number; kind: "fix" | "stop" }[]; work: number; check: number }
export interface Timing { /** 실행이 시작된 뒤 지난 시간(초) */ total: number; lanes: Map<string, Lane> }

const sec = (iso: string, start: number) => (Date.parse(iso) - start) / 1000;

/** 사건 기록에서 단계마다 일한 구간을 읽는다. 실행이 끝났으면 끝난 때까지, 살아 있으면 지금(now)까지 잇는다 */
export function runTiming(p: Pipeline, now: number): Timing {
  const lanes = new Map<string, Lane>();
  if (!p.run) return { total: 0, lanes };
  const start = Date.parse(p.run.started_at), alive = p.run.status === "running";
  const last = p.events.reduce((m, e) => Math.max(m, sec(e.created_at, start)), 0);
  const total = Math.max(alive ? (now - start) / 1000 : 0, p.run.finished_at && !alive ? sec(p.run.finished_at, start) : 0, last);
  for (const n of p.nodes) {
    if (n.data.kind !== "agent") continue;
    const lane: Lane = { id: n.id, spans: [], marks: [], work: 0, check: 0 };
    let open: { kind: Span["kind"]; from: number } | null = null;
    const close = (at: number, still = false) => {
      if (open && at > open.from) lane.spans.push({ ...open, to: at, open: still });
      open = null;
    };
    for (const e of p.events) {
      if (e.task_id !== n.id || e.agent_id === "reviewer") continue;
      const at = sec(e.created_at, start);
      if (e.status === "running") { if (!open) open = { kind: "work", from: at }; continue; }
      if (e.status === "queued") continue;
      const was = !!open;
      close(at);
      if (e.status === "reviewing") open = { kind: "check", from: at };
      else if (e.status === "rejected") lane.marks.push({ at, kind: "fix" });
      else if (e.status === "escalated" || (e.status === "failed" && was)) lane.marks.push({ at, kind: "stop" });
    }
    close(total, alive);
    for (const s of lane.spans) lane[s.kind] += s.to - s.from;
    lanes.set(n.id, lane);
  }
  return { total, lanes };
}
export const laneTime = (lane?: Lane): number => (lane ? lane.work + lane.check : 0);

const STEP = [5, 10, 15, 30, 60, 120, 180, 300, 600, 900, 1200, 1800, 3600, 7200, 10800, 21600, 43200];
/** 시간 눈금: 0 부터, 여섯 칸을 넘지 않게. 오른쪽 끝에 바짝 붙는 마지막 눈금은 뺀다 */
export function timeTicks(total: number, most = 6): { at: number; text: string }[] {
  if (total <= 0) return [];
  const step = STEP.find((s) => total / s <= most) ?? Math.ceil(total / most / 86400) * 86400;
  const out = [];
  for (let t = 0; t <= total * 0.96; t += step) out.push({ at: t, text: t === 0 ? "0" : t < 60 ? `${t}초` : t < 3600 ? (t % 60 ? `${Math.floor(t / 60)}분 ${t % 60}초` : `${t / 60}분`) : t % 3600 ? tookText(t) : `${t / 3600}시간` });
  return out;
}

export const runTokens = (events: ExecEvent[]): number => events.reduce((n, e) => n + (e.input_tokens || 0) + (e.output_tokens || 0), 0);

// ── 빛길: 단계 사이의 길 ─────────────────────────────────────────────────────
export interface Link { id: string; from: string; to: string }
/** 그릴 연결만 남긴다. 다른 단계를 거쳐 이미 이어진 길(리서치 → 기획 → 회로가 있을 때의 리서치 → 회로)은 앞뒤를 새로 알려 주지 않는다 */
export function runLinks(steps: Pick<RunStep, "id" | "after">[]): Link[] {
  const next = new Map(steps.map((s) => [s.id, s.after]));
  const reaches = (from: string, to: string, seen = new Set<string>()): boolean =>
    (next.get(from) ?? []).some((m) => m === to || (!seen.has(m) && (seen.add(m), reaches(m, to, seen))));
  return steps.flatMap((s) => s.after.filter((to) => !s.after.some((m) => m !== to && reaches(m, to))).map((to) => ({ id: `${s.id}->${to}`, from: s.id, to })));
}

/** 한 칸의 너비 · 한 줄의 높이 · 첫 줄 표의 가운데 높이 · 이름표가 끝나는 곳(표 가운데에서) */
export interface Geo { colW: number; rowH: number; y0: number; label: number; half: number }
type Pt = [number, number];
/** 가로 · 세로로만 꺾고 모서리는 둥글린다 */
export function roundPath(pts: Pt[], r: number): string {
  const p = pts.filter((q, i) => i === 0 || Math.hypot(q[0] - pts[i - 1][0], q[1] - pts[i - 1][1]) > 0.5); // 같은 자리(셈의 끝수만 다른 점)는 하나로
  const f = (n: number) => +n.toFixed(1);
  let d = `M${f(p[0][0])} ${f(p[0][1])}`;
  for (let i = 1; i < p.length; i++) {
    const [x, y] = p[i];
    if (i === p.length - 1) { d += `L${f(x)} ${f(y)}`; break; }
    const [px, py] = p[i - 1], [nx, ny] = p[i + 1];
    const a = Math.hypot(x - px, y - py), b = Math.hypot(nx - x, ny - y), k = Math.min(r, a / 2, b / 2);
    d += `L${f(x - ((x - px) / a) * k)} ${f(y - ((y - py) / a) * k)}Q${f(x)} ${f(y)} ${f(x + ((nx - x) / b) * k)} ${f(y + ((ny - y) / b) * k)}`;
  }
  return d;
}
/** 두 단계를 잇는 길. 사이에 다른 단계가 서 있으면 그 표와 이름표를 비켜 간다 */
export function linkPath(a: Pick<RunStep, "col" | "row">, b: Pick<RunStep, "col" | "row">, steps: Pick<RunStep, "col" | "row">[], g: Geo): string {
  const x = (c: number) => (c + 0.5) * g.colW, y = (r: number) => g.y0 + r * g.rowH;
  const y1 = y(a.row), y2 = y(b.row), out = x(a.col) + g.colW / 2, into = x(b.col) - g.colW / 2;
  const between = steps.filter((s) => s.col > a.col && s.col < b.col).map((s) => y(s.row));
  const pad = 6;
  const free = (at: number) => between.every((c) => at < c - g.half - pad || at > c + g.label + pad);
  let lane = y2;
  if (between.length) {
    const tries = [y1, y2, ...between.flatMap((c) => [c - g.half - pad * 2, c + g.label + pad * 1.5])].filter(free);
    lane = tries.sort((p, q) => Math.abs(p - y1) + Math.abs(p - y2) - Math.abs(q - y1) - Math.abs(q - y2))[0] ?? y1;
  }
  const edge = g.half + 4; // 길은 표의 가장자리에서 시작하고 끝난다
  return roundPath([[x(a.col) + edge, y1], [out, y1], [out, lane], [into, lane], [into, y2], [x(b.col) - edge, y2]], 12);
}

// ── 전체 기록 ───────────────────────────────────────────────────────────────
/** 사건 하나를 「한 일」과 「덧붙일 말」로. 전체 기록과 라이브 오피스가 같은 말을 쓴다.
 *  active = 그 실행이 아직 살아 있다, split = 일을 단계로 나눈 실행이다 */
export function eventWords(e: Pick<ExecEvent, "agent_id" | "status" | "message"> & { data?: ExecEvent["data"] },
  { active = true, split = /^tier\d/.test(cleanStep(e.message)) }: { active?: boolean; split?: boolean } = {}): { state: State; more: string } {
  const text = e.status === "failed" ? failText(e.message)[0] : stepText(e.message);
  if (e.agent_id === "router") return e.status === "failed" ? { state: say.stop("실패"), more: text } : { state: quiet(split ? "작업을 나눔" : "처리"), more: routeNote(e.message) };
  if (e.agent_id === "human_gate") return e.status === "waiting" ? { state: active ? say.stop("승인 요청") : quiet("승인 요청"), more: stepText(e.message.split("\n")[0]) } : { state: quiet("실행 완료"), more: "" };
  if (e.agent_id === "reviewer") {
    const issues = (e.data?.issues ?? []).length, whose = /^(.+?) 리뷰:/.exec(text)?.[1];
    return { state: e.status === "rejected" ? say.care(issues ? `보완 요청 ${issues}건` : "보완 요청") : e.status === "escalated" ? say.stop("팀장 개입 필요") : quiet("검토 통과"), more: whose ? `${whose} 결과` : "" };
  }
  if (e.message === REUSED) return { state: quiet("지난 결과 사용"), more: "" };
  if (e.status === "running") return { state: quiet(retried(e.message) ? "보완 시작" : "작업 시작"), more: /실행 중(?: \(수정 \d+회차\))?$/.test(text) ? "" : text };
  if (e.status === "reviewing") return { state: quiet("작업 끝, 검토로 넘김"), more: text };
  return { state: stepState(e.status, { active }), more: e.status === "cancelled" || e.status === "queued" ? "" : text };
}

export interface RunRow { id: number; at: string; step: string; name: string; state: State; more: string; model: string; tokens: number }
/** 사건 기록을 사람이 읽는 줄로. 차례를 기다린다는 기록과, 검토 결과를 한 번 더 적은 줄은 뺀다 */
export function runRows(p: Pipeline, steps: RunStep[], latest: boolean): RunRow[] {
  const name = new Map(steps.map((s) => [s.id, s.name]));
  const active = latest && !!p.run && ["running", "gate"].includes(p.run.status);
  return p.events.flatMap((e, i) => {
    if (e.status === "queued") return [];
    const own = ["router", "human_gate"].includes(e.agent_id), review = e.agent_id === "reviewer", step = own ? e.agent_id : e.task_id;
    if (!own && !review && ["passed", "rejected", "escalated"].includes(e.status)) {
      const told = p.events.slice(0, i).reverse().find((x) => x.task_id === e.task_id);
      if (told?.agent_id === "reviewer" && told.status === e.status) return [];
    }
    const { state, more } = eventWords(e, { active, split: steps.length > 0 });
    return [{
      id: e.id, at: e.created_at, step, name: name.get(step) ?? ({ router: "작업 배분", human_gate: "팀장 승인", reviewer: "기술 검토" }[e.agent_id] ?? (agentLabel(e.agent_id) || "AX")),
      state, more: review ? "" : more, model: review ? String(e.data?.reviewer_model ?? e.model ?? "") : e.model ?? "", tokens: (e.input_tokens || 0) + (e.output_tokens || 0),
    }];
  });
}
