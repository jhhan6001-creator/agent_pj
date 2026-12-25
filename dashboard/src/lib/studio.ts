// Platform 4.30.0 · 산출물 탭의 색인 (순수 함수, ADR 050): 문서 한 줄 아래에 그 문서에 딸린 회로도 · 시뮬레이터 · 실험 시트 · 3D 모델을 묶는다.
import type { Artifact, ArtifactBundle, FileInfo } from "../api/client";

export type PartKind = "schematic" | "sim" | "lab" | "model";
export const PART_NAME: Record<PartKind, string> = { schematic: "회로도", sim: "시뮬레이터", lab: "실험 시트", model: "3D 모델" };

/** 실험 셋팅 시트는 일정(WBS) 엑셀과 확장자가 같다: 이름으로 가른다 */
export const isLabSheet = (f: FileInfo) => f.kind === "xlsx" && /_lab_setup\.xlsx$/i.test(f.name);
export function partKind(f: FileInfo): PartKind | null {
  if (f.kind === "svg") return "schematic";
  if (f.kind === "html") return "sim";
  if (isLabSheet(f)) return "lab";
  return f.kind === "glb" && f.url.includes("/mcad/") ? "model" : null;
}

export interface Part { id: string; kind: PartKind; /** 새 판 먼저 */ files: FileInfo[] }
export interface StudioRow { art: Artifact; parts: Part[] }

/** 파일 이름은 「산출물 id + _…」 로 시작한다. 이전 판의 파일도 같은 종류의 줄에 모이고, 주인을 모르는 파일만 따로 남는다 */
export function studioRows({ artifacts, files }: Pick<ArtifactBundle, "artifacts" | "files">): { rows: StudioRow[]; rest: Part[] } {
  const latest = artifacts.filter((a) => a.is_latest);
  const shown = new Set(latest.map((a) => a.artifact_type));
  const owner = (f: FileInfo) => {
    const type = artifacts.find((a) => f.name.startsWith(a.artifact_id) && /^[_.]/.test(f.name.slice(a.artifact_id.length)))?.artifact_type ?? "";
    return shown.has(type) ? type : "";
  };
  const parts = new Map<string, Part>();
  for (const f of [...files].sort((a, b) => fileVersion(b) - fileVersion(a) || b.modified - a.modified)) {
    const kind = partKind(f);
    if (!kind) continue;
    const id = `${owner(f)}:${kind}`;
    const part = parts.get(id);
    if (part) part.files.push(f); else parts.set(id, { id, kind, files: [f] });
  }
  const order = Object.keys(PART_NAME) as PartKind[];
  const of = (type: string) => order.flatMap((k) => parts.get(`${type}:${k}`) ?? []);
  return { rows: latest.map((art) => ({ art, parts: of(art.artifact_type) })), rest: of("") };
}

/** art_…_hw_v3_schematic.svg → 3 (판 번호가 없으면 0) */
export const fileVersion = (f: FileInfo) => Number(/_v(\d+)(?=[_.])/i.exec(f.name)?.[1] ?? 0);
/** 같은 종류의 파일이 여럿일 때 고르는 이름: 판 번호가 서로 다르면 판 번호로, 아니면 파일 이름으로 */
export function fileLabel(f: FileInfo, all: FileInfo[]): string {
  const v = fileVersion(f);
  return v > 0 && all.filter((x) => fileVersion(x) === v).length === 1 ? `v${v}` : f.name;
}

/** 승인 자리에 적는 한 줄. PC 아래 바와 휴대폰 엄지 영역 바가 같은 말을 쓴다 */
const GATE: Record<string, string> = {
  ppt_approval: "기술 검토가 끝났습니다. 승인하면 결과 PPT를 만듭니다", escalation: "기술 검토에서 두 번 보완했지만 지적이 남았습니다", stage_input: "AX가 다음 단계에 필요한 답을 기다립니다",
};
export const gateText = (kind: string) => GATE[kind] ?? "승인을 기다리는 작업이 있습니다";

/** 산출물 판본의 상태. 회로 탭의 판본 띠와 변경점 검토가 같은 말을 쓴다 */
const STATUS_NAME: Record<string, string> = { draft: "초안", verified: "검증됨", approved: "승인됨", rejected: "보완 필요" };
export const statusName = (s: string) => STATUS_NAME[s] ?? s;
