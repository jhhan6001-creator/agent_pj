// Platform 4.58.0 라이브 오피스 Blender 캐릭터 10명의 그림 목록과 고르는 규칙 (그리는 일은 Sprite.tsx)
//  그림 한 칸은 128×160, 발끝은 (64, 150). 동작 띠(.strip)는 칸을 가로로 이어 붙인 한 장이다. 제작 규격은 docs/adr/060
import type { OfficeState } from "./agents";

const DIR = "/assets/office-characters-v2/";
export const CELL_W = 128, CELL_H = 160;
export type Clip = "idle" | "working" | "review" | "error" | "done" | "walkf" | "walkb";

/** 동작마다 칸 수 · 초당 칸 수 · 멈춘 그림이 몇 번째 칸인지(-1 = 걷기는 멈춘 그림이 없어 대기 자세를 쓴다) */
export const CLIPS: Record<Clip, { frames: number; fps: number; still: number }> = {
  idle: { frames: 8, fps: 8, still: 0 },
  working: { frames: 16, fps: 12, still: 0 },
  review: { frames: 16, fps: 10, still: 0 },
  error: { frames: 8, fps: 12, still: 7 },
  done: { frames: 12, fps: 12, still: 11 },
  walkf: { frames: 8, fps: 12, still: -1 },
  walkb: { frames: 8, fps: 12, still: -1 },
};
/** 큰 정지 그림의 색 영역(poses@2x.tint)에 자세가 놓인 순서 */
const POSES: Clip[] = ["idle", "working", "review", "error", "done"];
const SPRITE_AGENTS = new Set(["router", "planner", "strategist", "researcher", "hw_eng", "fw_eng", "me_eng", "reviewer", "ppt_builder", "pmo_wbs"]);

export const hasSprite = (id: string) => SPRITE_AGENTS.has(id);

/** 상태 → 자세. 자료 조사는 작업 자세다(리서치 담당의 작업 자세가 돋보기로 읽는 모습이다) */
export const clipOf = (state: OfficeState): Clip => (state === "research" ? "working" : state);

export interface Picture { src: string; tint: string; sx: number }

/** 정지 그림. big = 256×320(꾸미기 창 미리보기) */
export function stillOf(id: string, clip: Clip, big = false): Picture {
  const pose = CLIPS[clip].still < 0 ? "idle" : clip;
  return big
    ? { src: `${DIR}${id}-${pose}@2x.webp`, tint: `${DIR}${id}-poses@2x.tint.webp`, sx: POSES.indexOf(pose) * CELL_W * 2 }
    : { src: `${DIR}${id}-${pose}.webp`, tint: `${DIR}${id}-${pose}.tint.webp`, sx: CLIPS[pose].still * CELL_W };
}

export const stripOf = (id: string, clip: Clip): Picture => ({ src: `${DIR}${id}-${clip}.strip.webp`, tint: `${DIR}${id}-${clip}.tint.webp`, sx: 0 });

export const faceOf = (id: string): Picture => ({ src: `${DIR}${id}-face.webp`, tint: `${DIR}${id}-face.tint.webp`, sx: 0 });

/** 걷는 방향 → 띠와 좌우 뒤집기. walkf 는 화면 왼쪽 아래, walkb 는 오른쪽 위로 걷는 모습이다 */
export function walkOf(dx: number, dy: number): { clip: Clip; flip: boolean } {
  return dy < 0 ? { clip: "walkb", flip: dx < 0 } : { clip: "walkf", flip: dx > 0 };
}

/** 고른 색. 역할의 기본색이면 빈 값이라 원본 그림이 그대로 나온다 */
export const tintOf = (color: string, base: string) => (color && color.toUpperCase() !== base.toUpperCase() ? color : "");
