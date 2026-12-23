// 4.29.0 이력 한 줄을 읽는 말로 바꾼다 (순수 함수, node 로 바로 시험)
import type { ChangeRow } from "../api/client";

/** 무엇을: 일정 「1차 목업」 수정 · 과제 썸네일 등록 */
export const whatText = (r: Pick<ChangeRow, "label" | "title" | "verb">): string =>
  [r.label, r.title && `「${r.title}」`, r.verb].filter(Boolean).join(" ");

/** 누가: AX 또는 사람 이름. 4.30.0: 우리 시스템이 한 일은 화면 어디서나 「AX」라고 부른다. 이름이 남지 않았으면 짐작하지 않고 어디서 온 일인지만 말한다 */
export const whoText = (r: Pick<ChangeRow, "actor" | "by_ai" | "via">): string =>
  r.by_ai ? "AX" : r.actor.name || (r.via === "slack" ? "Slack 사용자 (이름 미확인)" : "시스템");
