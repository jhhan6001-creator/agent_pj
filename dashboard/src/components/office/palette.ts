// Platform 4.15.0 · 라이브 오피스 색(계획안 9.15 · 결정 4 A): 그림 구조 · 캐릭터 · 움직임은 그대로 두고 색만 두 벌로 모은다.
//   dark = 밤 사무실(1.7.0 ~ 4.14.0 값 · 4.64.1 부터 불을 끈 장면), light = 낮 사무실.
//   그림 자료 hex 는 설계 검사 L03 허용 목록(components/office/**)이다. LiveOffice.tsx 에는 hex 를 두지 않는다.
import { createContext, useContext } from "react";

export interface OfficePalette {
  boxTop: string; boxSide: string; boxFront: string; boxLine: string;
  zone: Record<"plan" | "research" | "lab" | "review" | "lounge", { floor: string; wall: string; line: string }>;
  leftWallPlan: string; leftWallReview: string; floorBase: string; floorLine: string;
  books: string[];
  boardFrame: string; boardFrameLine: string; boardFace: string; boardTray: string; chartLine: string;
  notes: [string, string, string, string]; // 노랑 · 분홍 · 초록 · 파랑 포스트잇
  potTop: string; potSide: string; potFront: string; leafDark: string; leafLight: string;
  shelf: string; shelfLine: string;
  monitorTop: string; monitorSide: string; monitorFront: string;
  labBoard: string; labBoardLine: string; scopeTrace: string; scopeAlert: string; scopeWarn: string;
  benchTop: string; benchSide: string; benchFront: string;
  instTop: string; instSide: string; instFront: string; instTrace: string;
  rackTop: string; rackSide: string; rackFront: string;
  rackLightTop: string; rackLightSide: string; rackLightFront: string; rackLightLine: string;
  cableDash: string;
  screen: string; screenInner: string; screenBar: string; screenBarOn: string; screenGlow: string;
  table: string; tableLine: string; tableTop: string;
  cupTop: string; cupSide: string; cupFront: string; cupLine: string;
  lampGlow: string; rug: string; rugLine: string; rugInner: string;
  machineTop: string; machineSide: string; machineFront: string; machineLight: string;
  sofaTop: string; sofaSide: string; sofaFront: string;
  zoneLabel: string;
  stateGlow: { working: string; review: string; research: string };
  selectRing: string; nameIdle: string; nameActive: string;
}

const dark: OfficePalette = {
  boxTop: "#1F1F25", boxSide: "#16161A", boxFront: "#1A1A1F", boxLine: "#2A2A30",
  zone: {
    plan: { floor: "#1B1814", wall: "#211D18", line: "#25201A" },
    research: { floor: "#121823", wall: "#161C27", line: "#18202C" },
    lab: { floor: "#131918", wall: "#18201F", line: "#1D2625" },
    review: { floor: "#17151C", wall: "#1B1922", line: "#1D1B24" },
    lounge: { floor: "#191613", wall: "#1E1A16", line: "#211C17" },
  },
  leftWallPlan: "#1A1713", leftWallReview: "#17151D", floorBase: "#111114", floorLine: "#242429",
  books: ["#1E3A8A", "#334155", "#0E7490", "#4B5563", "#1D4ED8", "#475569", "#155E75"],
  boardFrame: "#2C2C33", boardFrameLine: "#52525B", boardFace: "#3A3A42", boardTray: "#52525B", chartLine: "#A1A1AA",
  notes: ["#FCD34D", "#F9A8D4", "#73B956", "#60A5FA"],
  potTop: "#3F3A33", potSide: "#2B2722", potFront: "#332E28", leafDark: "#2F5233", leafLight: "#3B6B40",
  shelf: "#1E2430", shelfLine: "#2F3746",
  monitorTop: "#27272A", monitorSide: "#0E2A3D", monitorFront: "#12415E",
  labBoard: "#20302E", labBoardLine: "#34433F", scopeTrace: "#94A3B8", scopeAlert: "#E94F45", scopeWarn: "#FCD34D",
  benchTop: "#2A3533", benchSide: "#1A2321", benchFront: "#1F2A28",
  instTop: "#3F3F46", instSide: "#27272A", instFront: "#2E2E33", instTrace: "#73B956",
  rackTop: "#27272A", rackSide: "#1C1C21", rackFront: "#232328",
  rackLightTop: "#01B2BA", rackLightSide: "#0E3B3D", rackLightFront: "#0E4F52", rackLightLine: "#0E3B3D",
  cableDash: "#B45309",
  screen: "#202027", screenInner: "#15222A", screenBar: "#3F6E73", screenBarOn: "#01B2BA", screenGlow: "#01B2BA",
  table: "#24222B", tableLine: "#3F3F46", tableTop: "#2A2832",
  cupTop: "#E4E4E7", cupSide: "#A1A1AA", cupFront: "#D4D4D8", cupLine: "#71717A",
  lampGlow: "#FCD34D", rug: "#2A211B", rugLine: "#3B2F26", rugInner: "#4A3A2E",
  machineTop: "#3F3F46", machineSide: "#232328", machineFront: "#2B2B31", machineLight: "#73B956",
  sofaTop: "#3A4A5A", sofaSide: "#24303B", sofaFront: "#2C3A47",
  zoneLabel: "#8A8A93",
  stateGlow: { working: "#FDE68A", review: "#01B2BA", research: "#60A5FA" },
  selectRing: "#01B2BA", nameIdle: "#A1A1AA", nameActive: "#D4D4D8",
};

// 9.15 낮 사무실: 바닥 #E7ECF0 · 벽 #DDE4EA · 가구 #C9D2DB(윗면 #D7DEE5) · 꺼진 화면 #AEB8C2 · 켜진 화면 accent-100 면 + accent-500 선
const light: OfficePalette = {
  boxTop: "#D7DEE5", boxSide: "#BCC6D0", boxFront: "#C9D2DB", boxLine: "#B3BEC9",
  zone: {
    plan: { floor: "#EDE7DF", wall: "#E3DDD4", line: "#D9D1C6" },
    research: { floor: "#E7ECF0", wall: "#DDE4EA", line: "#D2DAE2" },
    lab: { floor: "#E5ECEA", wall: "#DCE5E3", line: "#D0DAD8" },
    review: { floor: "#EAE8EF", wall: "#E0DEE8", line: "#D6D3DF" },
    lounge: { floor: "#ECE8E2", wall: "#E3DED7", line: "#D8D1C8" },
  },
  leftWallPlan: "#DDD6CC", leftWallReview: "#DAD7E2", floorBase: "#E7ECF0", floorLine: "#CDD5DD",
  books: ["#6B8BD6", "#94A3B8", "#5DB3C6", "#A3ADB7", "#7C9EEA", "#9AA7B6", "#62AFC0"],
  boardFrame: "#C9D2DB", boardFrameLine: "#A3ADB7", boardFace: "#FFFFFF", boardTray: "#A3ADB7", chartLine: "#7D8B9C",
  notes: ["#FCD34D", "#F9A8D4", "#9CD07F", "#93C5FD"],
  potTop: "#CDBEAA", potSide: "#B4A38D", potFront: "#C1B09A", leafDark: "#7FB07A", leafLight: "#9CC596",
  shelf: "#D3DBE4", shelfLine: "#B8C3CF",
  monitorTop: "#AEB8C2", monitorSide: "#9AA6B2", monitorFront: "#AEB8C2",
  labBoard: "#DCE5E3", labBoardLine: "#B5C4C0", scopeTrace: "#7D8B9C", scopeAlert: "#D03D35", scopeWarn: "#BB7704",
  benchTop: "#D2DCDA", benchSide: "#B9C6C3", benchFront: "#C6D1CE",
  instTop: "#BCC6D0", instSide: "#A3ADB7", instFront: "#AEB8C2", instTrace: "#559338",
  rackTop: "#C9D2DB", rackSide: "#AEB8C2", rackFront: "#BCC6D0",
  rackLightTop: "#CDF2F4", rackLightSide: "#A3E9EE", rackLightFront: "#CDF2F4", rackLightLine: "#01B2BA",
  cableDash: "#BB7704",
  screen: "#FFFFFF", screenInner: "#CDF2F4", screenBar: "#A3E9EE", screenBarOn: "#01B2BA", screenGlow: "#01B2BA",
  table: "#D7DEE5", tableLine: "#AEB8C2", tableTop: "#E4E9EE",
  cupTop: "#FFFFFF", cupSide: "#C9D2DB", cupFront: "#E7ECF0", cupLine: "#A3ADB7",
  lampGlow: "#FFFFFF", rug: "#E8DCCB", rugLine: "#D2C1A8", rugInner: "#C4AF92",
  machineTop: "#BCC6D0", machineSide: "#A3ADB7", machineFront: "#AEB8C2", machineLight: "#559338",
  sofaTop: "#B7C6D6", sofaSide: "#9FB1C4", sofaFront: "#AABACC",
  zoneLabel: "#5F6B78",
  stateGlow: { working: "#FFFFFF", review: "#CDF2F4", research: "#DCE8FB" },
  selectRing: "#0C959C", nameIdle: "#5F6B78", nameActive: "#1E2A35",
};

export const OFFICE_PALETTE: { light: OfficePalette; dark: OfficePalette } = { light, dark };

/** 4.64.1: 장면의 불을 껐는지(밤 사무실). 화면 테마는 밝은 판 하나라 장면 안에서만 바뀐다. 글자 · 말풍선 색은 design-tokens.css 의 .office-stage[data-night] */
export const OfficeNight = createContext(false);
/** 지금 장면의 오피스 색 */
export function useOfficePalette(): OfficePalette {
  return OFFICE_PALETTE[useContext(OfficeNight) ? "dark" : "light"];
}
