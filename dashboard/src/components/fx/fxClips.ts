// Platform 4.59.0 AI 동작 이펙트 그림 목록 (ADR 061). Blender 로 미리 그린 동작 띠와 정지 그림의 주소 · 칸 수 · 빠르기를 한곳에 둔다.
//  순수 자료와 함수만 둔다(node --experimental-strip-types 로 바로 시험한다).
const ROOT = "/assets/ai-fx-v1";

interface Clip { w: number; h: number; n: number; fps: number; /** 실제로 도는 동안 되풀이하는 동작 */ loop?: boolean }
const sq = (n: number, fps: number, loop = false): Clip => ({ w: 192, h: 192, n, fps, loop });
const wide = (n: number, fps: number, loop = false): Clip => ({ w: 192, h: 128, n, fps, loop });

/** 동작 띠 */
export const FX_CLIPS = {
  ax_core_start: sq(16, 20), ax_core_run: sq(20, 20, true), ax_core_done: sq(16, 20), ax_core_fail: sq(12, 15),
  my_ai_run: wide(20, 20, true), my_ai_done: wide(16, 20),
  prism_run: wide(20, 15, true), prism_done: wide(16, 20),
  lens_hello: sq(16, 20), lens_think: sq(20, 20, true), lens_answer: sq(16, 20),
  gate_open: sq(16, 20),
  fx_start: { w: 128, h: 80, n: 12, fps: 20 }, fx_handoff: { w: 64, h: 64, n: 16, fps: 20, loop: true },
  fx_done: { w: 128, h: 160, n: 16, fps: 20 }, fx_error: { w: 64, h: 64, n: 8, fps: 12 },
  result_arrive: sq(16, 20),
} satisfies Record<string, Clip>;
export type FxClip = keyof typeof FX_CLIPS;

/** 정지 그림 */
export const FX_STILLS = {
  ax_core: [192, 192], ax_core_wait: [192, 192], my_ai: [192, 128], my_ai_wait: [192, 128], my_ai_fail: [192, 128], prism: [192, 128], lens: [192, 192], gate: [192, 192],
  fx_error_still: [64, 64], fx_wait: [64, 64],
  result_research: [256, 256], result_report: [256, 256], result_ppt: [256, 256], result_plan: [256, 256],
  result_circuit: [256, 256], result_firmware: [256, 256], result_housing: [256, 256],
  result_lab: [256, 256], result_bom: [256, 256], result_flash: [256, 256], result_image: [256, 256],
  result_other: [256, 256],
} as const satisfies Record<string, readonly [number, number]>;
export type FxStill = keyof typeof FX_STILLS;
export type FxName = FxClip | FxStill;

export const clipOf = (name: FxName): Clip | null => (FX_CLIPS as Record<string, Clip>)[name] ?? null;
export const sizeOf = (name: FxName): readonly [number, number] => { const c = clipOf(name); return c ? [c.w, c.h] : FX_STILLS[name as FxStill]; };
export const srcOf = (name: FxName): string => `${ROOT}/${name === "fx_error_still" ? "fx_error" : name}${clipOf(name) ? ".strip" : ""}.webp`;

/** 되풀이하던 동작에서 이것으로 넘어갈 때는 한 바퀴를 마저 돈다: 첫 칸이 되풀이의 첫 칸과 같아 이어진다 */
const FOLLOWS: Partial<Record<FxName, FxClip>> = { ax_core_done: "ax_core_run", ax_core_fail: "ax_core_run", my_ai_done: "my_ai_run", prism_done: "prism_run" };
export const waitsForLoop = (now: FxName, next: FxName): boolean => FOLLOWS[next] === now;

/** 되풀이가 도는 동안 미리 받아 둘 다음 동작. 끝나는 순간 그림을 기다리지 않는다 */
export const NEXT: Partial<Record<FxName, FxClip>> = { ax_core_run: "ax_core_done", my_ai_run: "my_ai_done", prism_run: "prism_done", lens_think: "lens_answer" };

/** 움직임 줄이기: 되풀이는 정지 그림으로 바꾸고, 한 번 하는 동작은 다음 모습이 있으면 그것을, 없으면 마지막 칸을 보인다 */
const REST: Partial<Record<FxClip, FxStill>> = { ax_core_run: "ax_core", my_ai_run: "my_ai", prism_run: "prism", lens_think: "lens", lens_hello: "lens", lens_answer: "lens" };
export const quietOf = (name: FxName, after?: FxName): FxName => after ?? REST[name as FxClip] ?? name;

// ---------------------------------------------------------------- 상태 → 그림
/** 작업이 끝난 모습. 빈 값은 아직 도는 중이거나 어떻게 끝났는지 모르는 것 */
export type FxEnd = "" | "done" | "fail";

/** AX 코어. 실행 신호를 받은 동안에만 돈다. 접수 직후에는 한 번 켜지고 기다린다 */
export function coreFx(s: { end?: FxEnd; running: boolean; /** 방금 지시를 보냈다 */ fresh?: boolean }): FxName {
  if (s.end) return s.end === "done" ? "ax_core_done" : "ax_core_fail";
  return s.running ? "ax_core_run" : s.fresh ? "ax_core_start" : "ax_core_wait";
}
/** 내 AI. state 는 lib/aiActivity 의 단계 */
export function mineFx(state: string | undefined, end: FxEnd = ""): FxName {
  if (end === "fail" || state === "failed") return "my_ai_fail";
  if (end === "done" || state === "done") return "my_ai_done";
  return state === "queued" || state === "approval" ? "my_ai_wait" : "my_ai_run";
}

/** 이 실행이 어떻게 끝났는지. 사람을 기다리며 멈춘 것(승인 · 답변)과 소식이 없는 것은 빈 값이다 */
export function endOfRun(events: readonly { type: string; project_id?: string; kind?: unknown; message?: string; created_at?: string }[], projectId: string, since: number,
  tone: (kind: string) => string, mine?: string): FxEnd {
  if (mine === "done" || mine === "failed") return mine === "done" ? "done" : "fail";
  const last = events.filter((e) => e.project_id === projectId && Date.parse(e.created_at || "") >= since - 1000
    && (e.type === "result" || (e.type === "project" && e.message === "개요서 갱신"))).pop();
  if (!last) return "";
  const t = last.type === "project" ? "ok" : tone(String(last.kind ?? ""));
  return t === "ok" ? "done" : t === "err" ? "fail" : "";
}

/** 결과물 그림. 모르는 종류는 공용 상자다 */
const KIND_ART: Record<string, FxStill> = {
  research: "result_research",
  report: "result_report",
  ppt: "result_ppt",
  plan: "result_plan",
  circuit: "result_circuit",
  hw: "result_circuit",
  pcb: "result_circuit",
  firmware: "result_firmware",
  fw: "result_firmware",
  fw_make: "result_firmware",
  flash: "result_flash",
  board_flash: "result_flash",
  housing: "result_housing",
  cad: "result_housing",
  design: "result_housing",
  lab: "result_lab",
  sim: "result_lab",
  test: "result_lab",
  bom: "result_bom",
  parts: "result_bom",
  part: "result_bom",
  procure: "result_bom",
  purchase: "result_bom",
  image: "result_image",
  thumb: "result_image",
  photo: "result_image",
};
export const artOfKind = (kind?: string | null): FxStill => KIND_ART[kind ?? ""] ?? "result_other";
/** 결과에 딸린 파일로 종류를 안다. 파일이 없으면 그림을 붙이지 않는다(글로 온 답은 결과물이 아니다) */
const EXT_ART: [RegExp, FxStill][] = [
  [/\.pptx?$/i, "result_ppt"],
  [/\.(kicad_sch|kicad_pcb|sch|brd|net)$/i, "result_circuit"],
  [/\.(hex|bin|elf)$/i, "result_flash"],
  [/\.(c|h|cpp|hpp|ino)$/i, "result_firmware"],
  [/\.(stl|step|stp|3mf|dxf|glb)$/i, "result_housing"],
  [/_lab_setup\.xlsx$|\.(csv|tsv)$/i, "result_lab"],
  [/bom.*\.(xlsx?|csv)$/i, "result_bom"],
  [/\.(png|webp|jpe?g|svg)$/i, "result_image"],
  [/\.(docx?|hwpx?|pdf|md|xlsx?)$/i, "result_report"],
];
export function artOfFiles(files: readonly string[]): FxStill | null {
  if (!files.length) return null;
  for (const [re, art] of EXT_ART) if (files.some((f) => re.test(f.split(/[?#]/)[0]))) return art;
  return "result_other";
}
