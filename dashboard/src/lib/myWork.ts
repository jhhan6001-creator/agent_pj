// Platform 4.80.0 · 오른쪽 「내 작업」 (RD-AX 5.0 설계안 v1.2 8장 · 작업 단위 11, ADR 080) — 순수 함수와 작업함 다시 읽기
//  · 홈 작업함 · 오른쪽 패널 · 코파일럿 대화의 작업 줄이 같은 저장소(lib/bgJobs)와 같은 말(jobWord)을 쓴다(19.4 「같은 목록을 두 번」 줄이기)
//  · 「내 답 필요」 = 내 결정이나 추가 입력을 기다리는 일(검토 필요 · 기준 변경). 진행 중과 읽지 않은 결과는 따로 센다(8.1)
//  · 목록은 앱이 켜질 때 · 다시 이어질 때 서버에서 다시 읽는다. 화면을 옮기거나 패널을 닫아도 작업과 목록은 그대로다
import { api, type BackgroundJob } from "../api/client";
import type { MarkShape } from "../components/Glyphs";
import type { WordTone } from "../components/ui";
import { setBgJobs } from "./bgJobs";
import { jobCheck } from "./jobsSeen";

export type WorkRange = "all" | "project";
export interface MyWork {
  needMe: BackgroundJob[]; running: BackgroundJob[]; recent: BackgroundJob[];
  counts: { needMe: number; running: number; unread: number; total: number };
}

const newest = (a: BackgroundJob, b: BackgroundJob) => (b.finished_at || b.started_at || "").localeCompare(a.finished_at || a.started_at || "");

/** 범위(전체 · 이 과제)로 거른 뒤 세 묶음으로 나눈다. recentMax 를 넘는 끝난 작업은 숨기되 건수에는 센다 */
export function groupMyWork(jobs: BackgroundJob[], range: WorkRange = "all", projectId = "", recentMax = 5): MyWork {
  const list = range === "project" && projectId ? jobs.filter((j) => j.project_id === projectId) : jobs;
  const needMe: BackgroundJob[] = [], running: BackgroundJob[] = [], rest: BackgroundJob[] = [];
  let unread = 0;
  for (const j of list) {
    const c = jobCheck(j);
    if (c === "running") running.push(j);
    else if (c === "needs_review" || c === "basis_changed") needMe.push(j);
    else {
      rest.push(j);
      if (c === "to_check" || (c === "failed" && !j.seen_at)) unread += 1;
    }
  }
  needMe.sort(newest);
  rest.sort(newest);
  return { needMe, running, recent: rest.slice(0, recentMax), counts: { needMe: needMe.length, running: running.length, unread, total: list.length } };
}

/** 머리 · 접힌 단추에 붙는 한 마디. 내 답이 필요한 일이 먼저, 그다음 진행 중, 그다음 읽지 않은 결과. 없으면 빈 값 */
export function workBadge(c: MyWork["counts"]): string {
  if (c.needMe) return `내 답 필요 ${c.needMe}`;
  if (c.running) return `진행 중 ${c.running}`;
  if (c.unread) return `새 결과 ${c.unread}`;
  return "";
}

/** 홈의 한 줄: 내 답 필요 → 진행 중 → 읽지 않은 결과 → 가장 최근 */
export function firstJob(jobs: BackgroundJob[]): BackgroundJob | undefined {
  const g = groupMyWork(jobs, "all", "", jobs.length);
  return g.needMe[0] ?? g.running[0] ?? g.recent.find((j) => { const c = jobCheck(j); return c === "to_check" || (c === "failed" && !j.seen_at); }) ?? g.recent[0];
}

/** 오른쪽 글자 하나(작업함 · 패널 · 코파일럿 대화 공통). 8.2 표의 사람에게 보이는 상태 */
export function jobWord(j: BackgroundJob): { text: string; tone?: WordTone; shape?: MarkShape } {
  const c = jobCheck(j);
  if (c === "running") return { text: "진행 중", tone: "run", shape: "run" };
  if (c === "failed") return { text: j.result_kind === "cancelled" ? "중단" : j.interrupted ? "멈춤" : "실패", tone: "danger", shape: "stop" };
  if (c === "basis_changed") return { text: "기준 변경", tone: "warn", shape: "warn" };
  if (c === "needs_review") return { text: j.result_kind === "clarify" ? "답변 필요" : "검토 필요", tone: "accent", shape: "ok" };
  return c === "seen" ? { text: "확인함" } : { text: "확인 필요", tone: "accent", shape: "ok" };
}

/** 범위 카드의 칸 이름(v1.2 27.4). 요청한 사람은 늘 나라서 적지 않는다 */
export const SCOPE_LABEL: Record<string, string> = {
  origin: "맡긴 자리", target: "대상", target_rev: "대상 판", allowed: "쓸 수 있는 자료 · AI", output: "만들 결과",
  check: "검사 기준", limits: "시간 · 호출 한도", stop_when: "멈추는 조건",
};
export const SCOPE_ORDER = ["origin", "target", "target_rev", "output", "allowed", "check", "limits", "stop_when"] as const;

/** 범위 카드 줄: 채운 칸은 값, 빈 칸은 「정하지 않음」. 자율 작업(C)이 아니면 빈 칸은 과제 기본 실행을 따른다 */
export function scopeRows(j: BackgroundJob): { key: string; label: string; value: string; missing: boolean }[] {
  const s = j.scope ?? {};
  return SCOPE_ORDER.map((k) => {
    const v = s[k];
    const value = Array.isArray(v) ? v.join(", ") : (v ?? "");
    return { key: k, label: SCOPE_LABEL[k], value: value || (s.role === "C" ? "정하지 않음" : "과제 기본 실행을 따름"), missing: !value };
  });
}

let inflight: Promise<void> | null = null;
/** 서버 작업함으로 갈아 끼운다(앱 시작 · 다시 연결 · 계정 바뀜). 실패하면 보던 목록을 그대로 둔다 */
export function reloadMyJobs(): Promise<void> {
  inflight ??= api.myJobs(30).then((r) => setBgJobs(r.jobs), () => undefined).finally(() => { inflight = null; });
  return inflight;
}
