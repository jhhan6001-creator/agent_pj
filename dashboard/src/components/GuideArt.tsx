// Platform 1.6.1 · 처음 쓰는 사람용 안내 그림
// 4.30.0 (ADR 050): 빈 화면 그림(EmptyArt)과 같은 붓으로 다시 그렸다 — 구조는 선, 지금 이을 자리에 광점 하나.
//   가입 · 승인 화면은 그림 대신 차례(Steps)를 보여 주므로 쓰지 않는 그림 5종은 지웠다
import { Art, DIM, Light, P, R, type ArtProps } from "./EmptyArt";

/** 내 PC 연결 — PC 와 AX 사이의 아직 잇지 않은 길 */
export const GuideConnect = (a: ArtProps) => (
  <Art label="내 PC와 AX를 잇는 연결" {...a}>
    <R x="8" y="34" width="52" height="36" rx="5" />
    <P d="M34 70v9M23 79h22" />
    <R x="106" y="26" width="46" height="26" rx="5" /><R x="106" y="58" width="46" height="26" rx="5" />
    <P d="M115 39h.01M115 71h.01" strokeWidth={3} />
    <P d="M125 39h18M125 71h18M17 45h18M17 54h10" stroke={DIM} />
    <P d="M67 55h5M94 55h5" />
    <Light x={83} y={55} />
  </Art>
);
