// Platform 4.58.0 라이브 오피스 Blender 캐릭터 10명의 그림 목록과 고르는 규칙 (그리는 일은 Sprite.tsx)
//  그림 한 칸은 128×160, 발끝은 (64, 150). 동작 띠(.strip)는 칸을 가로로 이어 붙인 한 장이다. 제작 규격은 docs/adr/060
import type { OfficeState } from "./agents";

const DIR = "/assets/office-characters-v2/";
export const CELL_W = 128, CELL_H = 160;
export type Clip = "idle" | "working" | "review" | "error" | "done" | "walkf" | "walkb"
  | "breath" | "look" | "stretch" | "sip" | "chat" | "workb" | "reviewb" | "runf" | "runb";

/** 동작마다 칸 수 · 초당 칸 수 · 멈춘 모습(어느 자세의 몇 번째 칸인지). 4.60.0 의 새 동작은 모두 멈춘 모습에서 시작해 그 모습으로 끝난다 */
export const CLIPS: Record<Clip, { frames: number; fps: number; still: [pose: Clip, frame: number] }> = {
  idle: { frames: 8, fps: 8, still: ["idle", 0] },
  working: { frames: 16, fps: 12, still: ["working", 0] },
  review: { frames: 16, fps: 10, still: ["review", 0] },
  error: { frames: 8, fps: 12, still: ["error", 7] },
  done: { frames: 12, fps: 12, still: ["done", 11] },
  walkf: { frames: 8, fps: 12, still: ["idle", 0] },
  walkb: { frames: 8, fps: 12, still: ["idle", 0] },
  runf: { frames: 8, fps: 22, still: ["idle", 0] },
  runb: { frames: 8, fps: 22, still: ["idle", 0] },
  breath: { frames: 12, fps: 5, still: ["idle", 0] },
  look: { frames: 16, fps: 8, still: ["idle", 0] },
  stretch: { frames: 18, fps: 9, still: ["idle", 0] },
  sip: { frames: 20, fps: 9, still: ["idle", 0] },
  chat: { frames: 16, fps: 8, still: ["idle", 0] },
  workb: { frames: 16, fps: 8, still: ["working", 0] },
  reviewb: { frames: 16, fps: 8, still: ["review", 0] },
};
/** 큰 정지 그림의 색 영역(poses@2x.tint)에 자세가 놓인 순서 */
const POSES: Clip[] = ["idle", "working", "review", "error", "done"];
/** 작업과 검토가 같은 모습인 역할은 사이 동작도 한 벌만 있다 */
const TWIN: Partial<Record<string, [asked: Clip, has: Clip]>> = { researcher: ["reviewb", "workb"], reviewer: ["workb", "reviewb"], ppt_builder: ["workb", "reviewb"], pmo_wbs: ["workb", "reviewb"] };

/** 상태 → 자세. 자료 조사는 작업 자세다(리서치 담당의 작업 자세가 돋보기로 읽는 모습이다) */
export const clipOf = (state: OfficeState): Clip => (state === "research" ? "working" : state);

export interface Picture { src: string; tint: string; sx: number }

/** 정지 그림. big = 256×320(꾸미기 창 미리보기) */
export function stillOf(id: string, clip: Clip, big = false): Picture {
  const [pose, frame] = CLIPS[clip].still;
  return big
    ? { src: `${DIR}${id}-${pose}@2x.webp`, tint: `${DIR}${id}-poses@2x.tint.webp`, sx: POSES.indexOf(pose) * CELL_W * 2 }
    : { src: `${DIR}${id}-${pose}.webp`, tint: `${DIR}${id}-${pose}.tint.webp`, sx: frame * CELL_W };
}

export function stripOf(id: string, clip: Clip): Picture {
  const twin = TWIN[id], name = twin?.[0] === clip ? twin[1] : clip;
  return { src: `${DIR}${id}-${name}.strip.webp`, tint: `${DIR}${id}-${name}.tint.webp`, sx: 0 };
}

export const faceOf = (id: string): Picture => ({ src: `${DIR}${id}-face.webp`, tint: `${DIR}${id}-face.tint.webp`, sx: 0 });

/** 고른 색. 역할의 기본색이면 빈 값이라 원본 그림이 그대로 나온다 */
export const tintOf = (color: string, base: string) => (color && color.toUpperCase() !== base.toUpperCase() ? color : "");
