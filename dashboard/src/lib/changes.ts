// 4.29.0 이력 한 줄을 읽는 말로 바꾼다 (순수 함수, node 로 바로 시험)
import type { ChangeRow } from "../api/client";

/** 무엇을: 일정 「1차 목업」 수정 · 과제 썸네일 등록 */
export const whatText = (r: Pick<ChangeRow, "label" | "title" | "verb">): string =>
  [r.label, r.title && `「${r.title}」`, r.verb].filter(Boolean).join(" ");
